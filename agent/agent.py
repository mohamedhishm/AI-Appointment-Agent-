from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Union

from . import prompts
from .intent_classifier import ExtractedRequest, Intent, IntentExtractor, build_default_extractor
from .memory import ConversationMemory, CustomerPreferences, Slots
from .reasoning import Observation, ReasoningContext, Step, StepType, next_step
from .tools import BookingBackend, BusinessConfig, ToolRegistry

SIDE_INTENTS = {Intent.GET_SERVICES, Intent.GET_HISTORY}
MAX_STEPS = 8


@dataclass
class ToolCallRecord:
    name: str
    args: dict[str, Any]
    success: bool
    error_code: Optional[str] = None


@dataclass
class AgentReply:
    text: str
    intent: Intent
    kind: str
    extracted: ExtractedRequest
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    needs_input: bool = False

    @property
    def tools_used(self) -> list[str]:
        return [c.name for c in self.tool_calls]


class BookingAgent:
    def __init__(
        self,
        backend: Union[ToolRegistry, BookingBackend],
        extractor: Optional[IntentExtractor] = None,
        config: Optional[BusinessConfig] = None,
        clock: Optional[Callable[[], dt.datetime]] = None,
        customer_id: str = "cust_001",
        preferences: Optional[CustomerPreferences] = None,
    ):
        self.config = config or BusinessConfig()
        self.tools = backend if isinstance(backend, ToolRegistry) else ToolRegistry(backend)
        self.extractor = extractor or build_default_extractor(self.config.timezone)
        self.clock = clock or (lambda: dt.datetime.now(self.config.tz))
        self.memory = ConversationMemory(customer_id=customer_id, preferences=preferences)


    def reset(self) -> None:
        mem = self.memory
        self.memory = ConversationMemory(customer_id=mem.customer_id, preferences=mem.preferences)

    def handle_message(self, text: str) -> AgentReply:
        now = self.clock()
        mem = self.memory
        mem.add_turn("user", text)

        extracted = self.extractor.extract(text, now, mem.summary())
        run_intent, side_slots, direct = self._route(extracted)

        calls: list[ToolCallRecord] = []
        if direct is not None:
            step = direct
        else:
            step = self._run_reasoning(run_intent, side_slots, now, calls)

        text_out = prompts.render(step.kind, step.data)
        text_out = self._update_memory(step, text_out, side=side_slots is not None)
        mem.add_turn("assistant", text_out)
        return AgentReply(text=text_out, intent=run_intent, kind=step.kind, extracted=extracted,
                          tool_calls=calls, needs_input=step.type is StepType.ASK or step.pending is not None)


    def _route(self, ex: ExtractedRequest) -> tuple[Intent, Optional[Slots], Optional[Step]]:
        mem = self.memory

        if ex.intent in SIDE_INTENTS:
            return ex.intent, Slots(service=ex.service), None

        explicit = ex.intent is not Intent.UNKNOWN
        same_as_open = explicit and ex.intent == mem.pending_intent

        if explicit and not (same_as_open and ex.dialog_act == "confirm" and not ex.has_slot_info):
            if not same_as_open:
                carried = mem.slots.model_copy() if (mem.pending_intent is Intent.CHECK_AVAILABILITY and ex.intent is Intent.BOOK) else None
                mem.start_request(ex.intent)
                if carried:
                    mem.slots = carried
            mem.pending = None
            return self._merge(ex, ex.intent)

        return self._followup(ex)

    def _merge(self, ex: ExtractedRequest, intent: Intent) -> tuple[Intent, Optional[Slots], Optional[Step]]:
        mem = self.memory
        mem.pending = None
        mem.slots.merge(service=ex.service, date=ex.date, time=ex.time, booking_id=ex.booking_id)
        if ex.date_error:
            return intent, None, Step(StepType.ASK, "invalid_date")
        if ex.time_error:
            return intent, None, Step(StepType.ASK, "invalid_time")
        return intent, None, None

    def _followup(self, ex: ExtractedRequest) -> tuple[Intent, Optional[Slots], Optional[Step]]:
        mem = self.memory
        pending, open_intent = mem.pending, mem.pending_intent


        if ex.has_slot_info and open_intent:
            return self._merge(ex, open_intent)

        if pending:
            kind, payload = pending.kind, pending.payload
            if kind == "alternatives":
                alternatives = payload["alternatives"]
                pick = None
                if ex.choice_index:
                    i = ex.choice_index
                    pick = alternatives[-1] if i == -1 else (alternatives[i - 1] if 1 <= i <= len(alternatives) else None)
                elif ex.dialog_act == "confirm":
                    if len(alternatives) == 1:
                        pick = alternatives[0]
                    else:
                        return Intent.UNKNOWN, None, Step(StepType.ASK, "pick_alternative", data={"alternatives": alternatives}, pending=pending)
                elif ex.dialog_act == "deny":
                    mem.slots.date = mem.slots.time = None
                    mem.pending = None
                    return Intent.UNKNOWN, None, Step(StepType.ASK, "declined_alternatives")
                if pick:
                    if open_intent not in (Intent.BOOK, Intent.RESCHEDULE):
                        mem.start_request(Intent.BOOK)
                        mem.slots.service = payload.get("service")
                        open_intent = Intent.BOOK
                    mem.slots.date = dt.date.fromisoformat(pick["date"])
                    mem.slots.time = dt.time.fromisoformat(pick["time"])
                    mem.pending = None
                    return open_intent, None, None
            elif kind == "confirm_cancel":
                if ex.dialog_act == "confirm":
                    mem.slots.confirmed = True
                    mem.pending = None
                    return Intent.CANCEL, None, None
                if ex.dialog_act == "deny":
                    mem.clear_request()
                    return Intent.UNKNOWN, None, Step(StepType.FINAL, "cancel_aborted")
            elif kind == "suggest_slot":
                slot, value = payload["slot"], payload["value"]
                if ex.dialog_act == "confirm":
                    setattr(mem.slots, slot, dt.time.fromisoformat(value) if slot == "time" else value)
                    mem.pending = None
                    return open_intent or Intent.BOOK, None, None
                if ex.dialog_act == "deny":
                    mem.declined_suggestions.add(slot)
                    mem.pending = None
                    return open_intent or Intent.BOOK, None, None
            elif kind == "choose_booking":
                options = payload["options"]
                if ex.choice_index and (ex.choice_index == -1 or 1 <= ex.choice_index <= len(options)):
                    mem.slots.booking_id = options[-1 if ex.choice_index == -1 else ex.choice_index - 1]
                    mem.pending = None
                    return open_intent or Intent.UNKNOWN, None, None
            elif kind == "offer_book":
                if ex.dialog_act == "confirm":
                    mem.start_request(Intent.BOOK)
                    mem.slots.merge(service=payload["service"], date=dt.date.fromisoformat(payload["date"]),
                                    time=dt.time.fromisoformat(payload["time"]))
                    return Intent.BOOK, None, None
                if ex.dialog_act == "deny":
                    mem.clear_request()
                    return Intent.UNKNOWN, None, Step(StepType.FINAL, "offer_declined")


        if ex.dialog_act == "confirm" and open_intent and not pending:
            return open_intent, None, None
        if ex.dialog_act == "deny" and not pending:
            mem.clear_request()
            return Intent.UNKNOWN, None, Step(StepType.FINAL, "offer_declined")


        if open_intent and mem.last_question:
            return open_intent, None, Step(StepType.ASK, "reask", data={"question": mem.last_question}, pending=pending)
        return Intent.UNKNOWN, None, Step(StepType.FINAL, "unknown")


    def _run_reasoning(self, intent: Intent, side_slots: Optional[Slots], now: dt.datetime,
                       calls: list[ToolCallRecord]) -> Step:
        mem = self.memory
        ctx = ReasoningContext(
            intent=intent, slots=side_slots if side_slots is not None else mem.slots,
            customer_id=mem.customer_id, now=now, config=self.config,
            preferences=mem.preferences, declined=mem.declined_suggestions)
        for _ in range(MAX_STEPS):
            step = next_step(ctx)
            if step.type is not StepType.CALL_TOOL:
                return step
            result = self.tools.execute(step.tool, step.args)
            calls.append(ToolCallRecord(step.tool, step.args, result.success, result.error.code if result.error else None))
            ctx.observations.append(Observation(step.tool, step.args, result))
        return Step(StepType.FINAL, "tool_failed", data={"code": "STEP_LIMIT"})


    def _update_memory(self, step: Step, text: str, side: bool) -> str:
        mem = self.memory
        if side:
            if mem.pending_intent and mem.last_question:
                text += f"\n\nBack to your request: {mem.last_question}"
            return text

        if step.finish:
            if step.kind in ("booked", "rescheduled"):
                mem.last_booking = step.data["booking"]
            mem.clear_request()
        if step.pending is not None or step.finish:
            mem.pending = step.pending
        if step.type is StepType.ASK and step.kind != "reask":
            mem.last_question = text
        return text

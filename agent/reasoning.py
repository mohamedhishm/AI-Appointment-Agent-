from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from .intent_classifier import Intent
from .memory import CustomerPreferences, PendingPrompt, Slots
from .tools import BusinessConfig, ToolResult


class StepType(str, Enum):
    CALL_TOOL = "call_tool"
    ASK = "ask"
    FINAL = "final"


@dataclass
class Step:
    type: StepType
    kind: str = ""
    tool: str = ""
    args: dict[str, Any] = field(default_factory=dict)
    data: dict[str, Any] = field(default_factory=dict)
    pending: Optional[PendingPrompt] = None
    finish: bool = False


@dataclass
class Observation:
    tool: str
    args: dict[str, Any]
    result: ToolResult


@dataclass
class ReasoningContext:
    intent: Intent
    slots: Slots
    customer_id: str
    now: dt.datetime
    config: BusinessConfig
    preferences: CustomerPreferences = field(default_factory=CustomerPreferences)
    declined: set[str] = field(default_factory=set)
    observations: list[Observation] = field(default_factory=list)

    def last(self, tool: str) -> Optional[Observation]:
        for obs in reversed(self.observations):
            if obs.tool == tool:
                return obs
        return None


def _call(tool: str, **args: Any) -> Step:
    return Step(StepType.CALL_TOOL, tool=tool, args=args)


def _final(kind: str, finish: bool = False, pending: Optional[PendingPrompt] = None, **data: Any) -> Step:
    return Step(StepType.FINAL, kind=kind, data=data, finish=finish, pending=pending)


def _ask(kind: str, pending: Optional[PendingPrompt] = None, **data: Any) -> Step:
    return Step(StepType.ASK, kind=kind, data=data, pending=pending)


def _hhmm(t: dt.time) -> str:
    return t.strftime("%H:%M")


def _missing(ctx: ReasoningContext, required: list[str]) -> list[str]:
    return [name for name in required if getattr(ctx.slots, name) is None]


def _ask_missing(ctx: ReasoningContext, missing: list[str], booking: Optional[dict] = None) -> Step:
    prefs, s = ctx.preferences, ctx.slots
    if "service" in missing and prefs.preferred_service and "service" not in ctx.declined:
        return _ask("suggest_preference", PendingPrompt("suggest_slot", {"slot": "service", "value": prefs.preferred_service}),
                    slot="service", value=prefs.preferred_service)
    if missing == ["time"] and prefs.preferred_time and "time" not in ctx.declined:
        return _ask("suggest_preference", PendingPrompt("suggest_slot", {"slot": "time", "value": prefs.preferred_time}),
                    slot="time", value=prefs.preferred_time)
    return _ask("ask_missing", missing=missing, intent=ctx.intent.value, service=s.service, booking=booking)


def _validate_slot(ctx: ReasoningContext, d: dt.date, t: Optional[dt.time]) -> Optional[Step]:
    cfg, today = ctx.config, ctx.now.date()
    if d < today:
        ctx.slots.date = None
        return _ask("date_in_past", date=d.isoformat())
    if d.weekday() in cfg.closed_weekdays:
        ctx.slots.date = None
        return _ask("closed_day", date=d.isoformat())
    if (d - today).days > cfg.max_days_ahead:
        ctx.slots.date = None
        return _ask("too_far", max_days=cfg.max_days_ahead)
    if t is not None:
        grid = cfg.slot_grid()
        if not (grid[0] <= _hhmm(t) <= grid[-1]):
            ctx.slots.time = None
            return _ask("outside_hours", time=_hhmm(t), open=cfg.open_time, close=cfg.close_time)
        if d == today and t <= ctx.now.time().replace(tzinfo=None):
            ctx.slots.time = None
            return _ask("time_in_past", time=_hhmm(t))
    return None


def _handle_error(ctx: ReasoningContext, result: ToolResult) -> Step:
    err = result.error
    assert err is not None
    if err.code == "SERVICE_NOT_FOUND":
        ctx.slots.service = None
        return _ask("service_not_found")
    if err.code == "BOOKING_NOT_FOUND":
        bid, ctx.slots.booking_id = ctx.slots.booking_id or "", None
        return _final("booking_not_found", booking_id=bid)
    if err.retryable or err.code in ("TOOL_EXCEPTION", "UNKNOWN_TOOL"):
        return _final("tool_failed", code=err.code)
    return _final("tool_error", message=err.message, code=err.code)


def _unavailable(ctx: ReasoningContext, d: dt.date, t: dt.time, alternatives: list[dict[str, str]]) -> Step:
    if not alternatives:
        ctx.slots.date = ctx.slots.time = None
        return _ask("no_alternatives", service=ctx.slots.service, date=d.isoformat())
    return _ask("unavailable", PendingPrompt("alternatives", {"alternatives": alternatives, "service": ctx.slots.service}),
                service=ctx.slots.service, date=d.isoformat(), time=_hhmm(t), alternatives=alternatives)


def _find_booking(ctx: ReasoningContext) -> tuple[Optional[Step], Optional[dict[str, Any]]]:
    obs = ctx.last("get_customer_bookings")
    if obs is None:
        return _call("get_customer_bookings", customer_id=ctx.customer_id, status="upcoming"), None
    if not obs.result.success:
        return _handle_error(ctx, obs.result), None
    bookings = obs.result.data["bookings"]
    s = ctx.slots
    if s.booking_id:
        match = [b for b in bookings if b["booking_id"] == s.booking_id]
        if not match:
            return _handle_error(ctx, ToolResult.fail("BOOKING_NOT_FOUND", s.booking_id)), None
        return None, match[0]
    candidates = [b for b in bookings if not s.service or b["service"] == s.service]
    if not candidates:
        return _final("no_upcoming", finish=True), None
    if len(candidates) == 1:
        s.booking_id = candidates[0]["booking_id"]
        return None, candidates[0]
    return _ask("choose_booking", PendingPrompt("choose_booking", {"options": [b["booking_id"] for b in candidates]}),
                options=candidates), None


def _book(ctx: ReasoningContext) -> Step:
    s = ctx.slots
    if missing := _missing(ctx, ["service", "date", "time"]):
        return _ask_missing(ctx, missing)
    assert s.service and s.date and s.time
    if bad := _validate_slot(ctx, s.date, s.time):
        return bad

    check = ctx.last("check_availability")
    if check is None:
        return _call("check_availability", service=s.service, date=s.date.isoformat(), time=_hhmm(s.time))
    if not check.result.success:
        return _handle_error(ctx, check.result)
    if not check.result.data["available"]:
        return _unavailable(ctx, s.date, s.time, check.result.data.get("alternatives", []))

    booking = ctx.last("book_appointment")
    if booking is None:
        return _call("book_appointment", customer_id=ctx.customer_id, service=s.service,
                     date=s.date.isoformat(), time=_hhmm(s.time))
    if booking.result.success:
        return _final("booked", finish=True, booking=booking.result.data["booking"])
    if booking.result.error and booking.result.error.code == "SLOT_UNAVAILABLE":
        return _unavailable(ctx, s.date, s.time, booking.result.error.details.get("alternatives", []))
    return _handle_error(ctx, booking.result)


def _check_availability(ctx: ReasoningContext) -> Step:
    s = ctx.slots
    if missing := _missing(ctx, ["service", "date"]):
        return _ask_missing(ctx, missing)
    assert s.service and s.date
    if bad := _validate_slot(ctx, s.date, s.time):
        return bad
    check = ctx.last("check_availability")
    if check is None:
        return _call("check_availability", service=s.service, date=s.date.isoformat(),
                     time=_hhmm(s.time) if s.time else None)
    if not check.result.success:
        return _handle_error(ctx, check.result)
    data = check.result.data
    time_str = _hhmm(s.time) if s.time else None
    payload = {"service": s.service, "date": s.date.isoformat(), "time": time_str}
    if time_str and data["available"]:
        pending = PendingPrompt("offer_book", payload)
    elif data.get("alternatives"):
        pending = PendingPrompt("alternatives", {"alternatives": data["alternatives"], "service": s.service})
    else:
        pending = None

    return _final("availability", finish=bool(time_str), pending=pending, available=data["available"],
                  slots=data.get("slots", []), alternatives=data.get("alternatives", []), **payload)


def _reschedule(ctx: ReasoningContext) -> Step:
    s = ctx.slots
    step, booking = _find_booking(ctx)
    if step:
        return step
    assert booking is not None
    if missing := _missing(ctx, ["date", "time"]):
        return _ask_missing(ctx, missing, booking=booking)
    assert s.date and s.time
    if bad := _validate_slot(ctx, s.date, s.time):
        return bad
    if (booking["date"], booking["time"]) == (s.date.isoformat(), _hhmm(s.time)):
        s.date = s.time = None
        return _ask("same_slot")

    check = ctx.last("check_availability")
    if check is None:
        return _call("check_availability", service=booking["service"], date=s.date.isoformat(), time=_hhmm(s.time))
    if not check.result.success:
        return _handle_error(ctx, check.result)
    if not check.result.data["available"]:
        return _unavailable(ctx, s.date, s.time, check.result.data.get("alternatives", []))

    done = ctx.last("reschedule_appointment")
    if done is None:
        return _call("reschedule_appointment", customer_id=ctx.customer_id, booking_id=booking["booking_id"],
                     new_date=s.date.isoformat(), new_time=_hhmm(s.time))
    if done.result.success:
        return _final("rescheduled", finish=True, booking=done.result.data["booking"], previous=done.result.data["previous"])
    if done.result.error and done.result.error.code == "SLOT_UNAVAILABLE":
        return _unavailable(ctx, s.date, s.time, done.result.error.details.get("alternatives", []))
    return _handle_error(ctx, done.result)


def _cancel(ctx: ReasoningContext) -> Step:
    s = ctx.slots
    step, booking = _find_booking(ctx)
    if step:
        return step
    assert booking is not None
    if not s.confirmed:
        return _ask("confirm_cancel", PendingPrompt("confirm_cancel", {"booking_id": booking["booking_id"]}), booking=booking)
    done = ctx.last("cancel_appointment")
    if done is None:
        return _call("cancel_appointment", customer_id=ctx.customer_id, booking_id=booking["booking_id"])
    if done.result.success:
        return _final("cancelled", finish=True, booking=done.result.data["booking"])
    return _handle_error(ctx, done.result)


def _services(ctx: ReasoningContext) -> Step:
    obs = ctx.last("get_services")
    if obs is None:
        return _call("get_services", service=ctx.slots.service)
    if not obs.result.success:
        return _handle_error(ctx, obs.result)
    return _final("services", finish=True, services=obs.result.data["services"])


def _history(ctx: ReasoningContext) -> Step:
    obs = ctx.last("get_customer_bookings")
    if obs is None:
        return _call("get_customer_bookings", customer_id=ctx.customer_id, status="all")
    if not obs.result.success:
        return _handle_error(ctx, obs.result)
    bookings = obs.result.data["bookings"]
    return _final("history", finish=True, bookings=bookings) if bookings else _final("no_history", finish=True)


_HANDLERS = {
    Intent.BOOK: _book,
    Intent.CHECK_AVAILABILITY: _check_availability,
    Intent.RESCHEDULE: _reschedule,
    Intent.CANCEL: _cancel,
    Intent.GET_SERVICES: _services,
    Intent.GET_HISTORY: _history,
}


def next_step(ctx: ReasoningContext) -> Step:
    handler = _HANDLERS.get(ctx.intent)
    if handler is None:
        return _final("unknown")
    return handler(ctx)

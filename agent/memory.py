from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any, Literal, Optional

from pydantic import BaseModel

from .intent_classifier import Intent


class Slots(BaseModel):
    service: Optional[str] = None
    date: Optional[dt.date] = None
    time: Optional[dt.time] = None
    booking_id: Optional[str] = None
    confirmed: bool = False

    def merge(self, **updates: Any) -> None:
        for key, value in updates.items():
            if value is not None:
                setattr(self, key, value)


class CustomerPreferences(BaseModel):
    preferred_service: Optional[str] = None
    preferred_time: Optional[str] = None


PromptKind = Literal["alternatives", "confirm_cancel", "suggest_slot", "choose_booking", "offer_book"]


@dataclass
class PendingPrompt:
    kind: PromptKind
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class Turn:
    role: Literal["user", "assistant"]
    content: str


class ConversationMemory:
    def __init__(self, customer_id: str = "cust_001", preferences: Optional[CustomerPreferences] = None, max_turns: int = 40):
        self.customer_id = customer_id
        self.preferences = preferences or CustomerPreferences()
        self.max_turns = max_turns
        self.history: list[Turn] = []
        self.pending_intent: Optional[Intent] = None
        self.slots = Slots()
        self.pending: Optional[PendingPrompt] = None
        self.declined_suggestions: set[str] = set()
        self.last_question: Optional[str] = None
        self.last_booking: Optional[dict[str, Any]] = None


    def add_turn(self, role: Literal["user", "assistant"], content: str) -> None:
        self.history.append(Turn(role, content))
        self.history = self.history[-self.max_turns:]


    def start_request(self, intent: Intent) -> None:
        self.pending_intent = intent
        self.slots = Slots()
        self.pending = None
        self.declined_suggestions = set()

    def clear_request(self) -> None:
        self.pending_intent = None
        self.slots = Slots()
        self.pending = None
        self.declined_suggestions = set()
        self.last_question = None

    def summary(self) -> dict[str, Any]:
        return {
            "open_intent": self.pending_intent.value if self.pending_intent else None,
            "slots": self.slots.model_dump(mode="json", exclude_none=True),
            "waiting_for": self.pending.kind if self.pending else None,
            "last_question": self.last_question,
        }

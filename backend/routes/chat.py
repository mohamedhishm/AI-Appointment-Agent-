from __future__ import annotations

import re
import time
from collections import OrderedDict
from dataclasses import dataclass
from threading import RLock

from agent import BookingAgent, RuleBasedExtractor
from agent.tools import BusinessConfig
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from backend.chat import DatabaseChatBackend
from backend.config import Clock, SalonConfig
from backend.deps import get_clock, get_repository, get_salon
from backend.repository import BookingRepository

router = APIRouter(tags=["chat"])

SESSION_TTL_SECONDS = 4 * 60 * 60
MAX_CHAT_SESSIONS = 256
_CONVERSATION_ID = re.compile(r"^[0-9a-f]{32}$")


class ChatProfile(BaseModel):
    name: str = ""
    email: str = ""
    phone: str = ""


class ChatRequest(BaseModel):
    conversation_id: str = Field(min_length=32, max_length=32)
    message: str
    profile: ChatProfile = Field(default_factory=ChatProfile)


@dataclass
class ChatSession:
    agent: BookingAgent
    backend: DatabaseChatBackend
    phone: str
    last_used: float


def _new_session(
    payload: ChatRequest,
    store: BookingRepository,
    salon: SalonConfig,
    clock: Clock,
) -> ChatSession:
    backend = DatabaseChatBackend(
        store,
        customer_name=payload.profile.name,
        phone=payload.profile.phone,
        email=payload.profile.email,
        salon=salon,
        clock=clock,
    )
    agent_config = BusinessConfig(
        timezone=salon.timezone,
        open_time=salon.open_time,
        close_time=salon.close_time,
        slot_minutes=salon.slot_minutes,
        closed_weekdays=salon.closed_weekdays,
        max_days_ahead=salon.max_days_ahead,
    )
    agent = BookingAgent(
        backend,
        extractor=RuleBasedExtractor(),
        config=agent_config,
        clock=lambda: salon.now(clock),
    )
    return ChatSession(agent, backend, backend.phone, time.monotonic())


@router.post("/chat")
def chat(
    payload: ChatRequest,
    request: Request,
    store: BookingRepository = Depends(get_repository),
    salon: SalonConfig = Depends(get_salon),
    clock: Clock = Depends(get_clock),
) -> dict:
    if not _CONVERSATION_ID.fullmatch(payload.conversation_id):
        raise HTTPException(status_code=400, detail="Invalid conversation id.")

    message = payload.message.strip()
    if not message:
        return {"reply": "Please type a message and I will help you.", "intent": "empty"}

    sessions: OrderedDict = request.app.state.chat_sessions
    lock: RLock = request.app.state.chat_lock
    now = time.monotonic()
    with lock:
        expired = [
            session_id
            for session_id, session in sessions.items()
            if now - session.last_used > SESSION_TTL_SECONDS
        ]
        for session_id in expired:
            sessions.pop(session_id, None)

        session = sessions.get(payload.conversation_id)
        profile_phone = re.sub(r"[\s\-().]", "", payload.profile.phone or "")
        if session is None or session.phone != profile_phone:
            session = _new_session(payload, store, salon, clock)
        else:
            session.backend.update_profile(
                customer_name=payload.profile.name,
                phone=payload.profile.phone,
                email=payload.profile.email,
            )

        result = session.agent.handle_message(message)
        session.last_used = now
        sessions[payload.conversation_id] = session
        sessions.move_to_end(payload.conversation_id)
        while len(sessions) > MAX_CHAT_SESSIONS:
            sessions.popitem(last=False)

    return {"reply": result.text, "intent": result.intent.value}

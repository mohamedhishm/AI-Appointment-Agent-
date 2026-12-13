"""Session state shared by every page.

The appointment list and the chat history live here, so all pages show the same
data during a session.
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

import streamlit as st

from api_client import get_appointments
from services.mock_data import DEFAULT_CUSTOMER, build_sample_appointments

DEFAULT_SECTION = "Chat Assistant"

WELCOME_MESSAGE = (
    "Hello, welcome to the booking desk.\n\n"
    "I can book, reschedule or cancel an appointment, and I can show you the open times. "
    "For example: *I want to book a haircut tomorrow at 3 PM.*"
)


def _stamp() -> str:
    return datetime.now().strftime("%H:%M")


def init_session_state() -> None:
    """Create the shared state once per browser session."""
    if "nav_section" not in st.session_state:
        st.session_state["nav_section"] = DEFAULT_SECTION

    if "chat_messages" not in st.session_state:
        st.session_state["chat_messages"] = [
            {"role": "assistant", "content": WELCOME_MESSAGE, "timestamp": _stamp()}
        ]

    if "chat_conversation_id" not in st.session_state:
        st.session_state["chat_conversation_id"] = uuid4().hex

    if "profile" not in st.session_state:
        st.session_state["profile"] = dict(DEFAULT_CUSTOMER)

    # Ask the API client to seed the sample data when the session is new.
    if "appointments" not in st.session_state:
        get_appointments()


def get_messages() -> list[dict]:
    return st.session_state.get("chat_messages", [])


def add_message(role: str, content: str) -> None:
    st.session_state.setdefault("chat_messages", [])
    st.session_state["chat_messages"].append(
        {"role": role, "content": content, "timestamp": _stamp()}
    )


def clear_chat() -> None:
    st.session_state["chat_messages"] = [
        {"role": "assistant", "content": WELCOME_MESSAGE, "timestamp": _stamp()}
    ]
    st.session_state["chat_conversation_id"] = uuid4().hex


def get_chat_conversation_id() -> str:
    if "chat_conversation_id" not in st.session_state:
        st.session_state["chat_conversation_id"] = uuid4().hex
    return st.session_state["chat_conversation_id"]


def get_profile() -> dict:
    if "profile" not in st.session_state:
        st.session_state["profile"] = dict(DEFAULT_CUSTOMER)
    return st.session_state["profile"]


def update_profile(name: str, email: str, phone: str) -> None:
    st.session_state["profile"] = {
        "name": name.strip(),
        "email": email.strip(),
        "phone": phone.strip(),
    }


def reset_demo_data() -> None:
    """Restore the sample appointments and restart the conversation."""
    st.session_state["appointments"] = build_sample_appointments()
    clear_chat()
    st.session_state["flash"] = {
        "kind": "success",
        "message": "Demo data and the conversation were reset.",
    }

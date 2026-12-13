"""Chat Assistant screen: natural-language booking with session history."""

from __future__ import annotations

import re

import streamlit as st

import api_client
from utils import session_state as ss
from utils.helpers import friendly_error, goto, page_header, render_flash

QUICK_REQUESTS: list[tuple[str, str]] = [
    ("Book a haircut", "I want to book a haircut tomorrow at 3 PM."),
    ("Check availability", "Which slots are available tomorrow?"),
    ("My appointments", "Show my appointments."),
]


def _clear_conversation() -> None:
    ss.clear_chat()
    st.session_state["flash"] = {"kind": "info", "message": "Conversation cleared."}


def _render_message(message: dict) -> None:
    role = message.get("role", "assistant")
    avatar = ":material/person:" if role == "user" else ":material/calendar_month:"
    with st.chat_message(role, avatar=avatar):
        st.markdown(message.get("content", ""))
        st.caption(message.get("timestamp", ""))


def _send_message(text: str) -> None:
    """Add the customer message, ask the agent, then show the answer."""
    text = text.strip()
    if not text:
        return

    ss.add_message("user", text)
    history = [
        {"role": item["role"], "content": item["content"]}
        for item in ss.get_messages()[-10:]
    ]
    with st.spinner("Checking the booking system…"):
        try:
            response = api_client.send_chat_message(
                text,
                history,
                conversation_id=ss.get_chat_conversation_id(),
                profile=ss.get_profile(),
            )
            reply = response.get("reply") or "I did not get a result. Please try again."
        except Exception as exc:  # no raw exception text reaches the customer
            reply = friendly_error(exc)
    ss.add_message("assistant", reply)
    st.rerun()


def _profile_panel() -> None:
    profile = ss.get_profile()
    with st.container(border=True):
        st.markdown('<div class="panel-title">Your details</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="panel-note">The assistant uses these details to book and to find your appointments.</div>',
            unsafe_allow_html=True,
        )
        name = st.text_input("Full name", value=profile.get("name", ""), key="profile_name")
        email = st.text_input("Email", value=profile.get("email", ""), key="profile_email")
        phone = st.text_input("Phone", value=profile.get("phone", ""), key="profile_phone")
        if st.button("Save details", key="save_profile", use_container_width=True):
            errors = []
            if len(name.strip()) < 2:
                errors.append("Enter your name.")
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email.strip()):
                errors.append("Enter a valid email.")
            if len(re.sub(r"\D", "", phone)) < 7:
                errors.append("Enter a valid phone number.")
            if errors:
                st.error(" ".join(errors))
            else:
                ss.update_profile(name, email, phone)
                st.session_state["flash"] = {
                    "kind": "success",
                    "message": "Your details are saved.",
                }
                st.rerun()

    with st.container(border=True):
        st.markdown('<div class="panel-title">Prefer a form?</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="panel-note">Use the booking form when you want to pick a slot from a list.</div>',
            unsafe_allow_html=True,
        )
        if st.button("Open booking form", key="chat_to_booking", use_container_width=True):
            goto("Book an Appointment")


def render() -> None:
    """Draw the chat assistant page."""
    render_flash()

    header_col, action_col = st.columns([3, 1], vertical_alignment="bottom")
    with header_col:
        page_header(
            "Chat Assistant",
            "Book, reschedule or cancel an appointment in a normal conversation.",
            "Assistant",
        )
    with action_col:
        st.button(
            "Clear conversation",
            key="clear_chat",
            use_container_width=True,
            on_click=_clear_conversation,
        )

    chat_col, side_col = st.columns([2.6, 1], gap="large")

    with chat_col:
        with st.container(height=460, border=False, autoscroll=True):
            for message in ss.get_messages():
                _render_message(message)

        st.caption("Quick requests")
        quick_cols = st.columns(len(QUICK_REQUESTS))
        for column, (label, prompt) in zip(quick_cols, QUICK_REQUESTS):
            with column:
                if st.button(label, key=f"quick_{label}", type="tertiary", use_container_width=True):
                    _send_message(prompt)

        typed = st.chat_input("Write your request, for example: book a massage on Friday at 2 PM")
        if typed:
            _send_message(typed)

    with side_col:
        _profile_panel()

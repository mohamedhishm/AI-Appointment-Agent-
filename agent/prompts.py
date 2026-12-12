from __future__ import annotations

from datetime import date, datetime
from typing import Any


EXTRACTION_SYSTEM_PROMPT = """You are the language-understanding module of an appointment booking assistant.
Your ONLY job is to call the `extract_request` function with what the customer's latest message means.
Do not answer the customer. Do not book anything.

Business context
- Current date/time: {now} (timezone: {timezone})
- Known services: {services}
- Conversation state: {context}

Rules
- intent must be one of: book_appointment, check_availability, reschedule_appointment,
  cancel_appointment, get_services, get_booking_history, unknown.
- Use `unknown` when the message only supplies missing details (e.g. "tomorrow at 3 PM") or
  is a plain yes/no/choice answer - the dialog manager will attach it to the open request.
- Copy the customer's date and time words VERBATIM into date_text / time_text (e.g. "tomorrow",
  "next Monday", "3 PM", "15:30"). Never compute or convert dates yourself; code does that.
- For reschedule requests, date_text/time_text are the NEW date/time the customer wants.
- service must be one of the known services, or null.
- dialog_act is "confirm" for yes/ok/sure, "deny" for no/never mind, else null.
- choice_index is 1-based when the customer picks among options ("the second one" -> 2; "last" -> -1).
- Customers may write in English or Arabic (including Egyptian dialect)."""

EXTRACT_TOOL = {
    "name": "extract_request",
    "description": "Report the structured meaning of the customer's latest message.",
    "input_schema": {
        "type": "object",
        "properties": {
            "intent": {
                "type": "string",
                "enum": ["book_appointment", "check_availability", "reschedule_appointment",
                         "cancel_appointment", "get_services", "get_booking_history", "unknown"],
            },
            "service": {"type": ["string", "null"]},
            "date_text": {"type": ["string", "null"], "description": "Customer's words for the date, verbatim"},
            "time_text": {"type": ["string", "null"], "description": "Customer's words for the time, verbatim"},
            "booking_id": {"type": ["string", "null"]},
            "dialog_act": {"type": ["string", "null"], "enum": ["confirm", "deny", None]},
            "choice_index": {"type": ["integer", "null"]},
        },
        "required": ["intent"],
    },
}


def pretty_service(s: str | None) -> str:
    return (s or "appointment").replace("_", " ")


def pretty_date(d: str | date) -> str:
    dd = date.fromisoformat(d) if isinstance(d, str) else d
    return f"{dd.strftime('%A')}, {dd.day} {dd.strftime('%B %Y')}"


def pretty_time(t: str) -> str:
    h, m = int(t[:2]), int(t[3:])
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {suffix}"


def pretty_when(d: str, t: str | None = None) -> str:
    return f"{pretty_date(d)} at {pretty_time(t)}" if t else pretty_date(d)


def _alts(alternatives: list[dict[str, str]]) -> str:
    return "\n".join(f"  {i}. {pretty_when(a['date'], a['time'])}" for i, a in enumerate(alternatives, 1))


SLOT_QUESTIONS = {
    ("service",): "Which service would you like? (for example: haircut, beard trim, massage, facial, consultation)",
    ("date",): "Which day would you like?",
    ("time",): "What time do you prefer?",
    ("date", "time"): "What day and time would you prefer?",
    ("service", "date"): "Which service and which day would you like?",
    ("service", "time"): "Which service and what time would you like?",
    ("service", "date", "time"): "Which service would you like, and what day and time?",
}


def render(kind: str, d: dict[str, Any]) -> str:
    svc = pretty_service(d.get("service"))
    if kind == "ask_missing":
        question = SLOT_QUESTIONS[tuple(d["missing"])]
        if d.get("intent") == "reschedule_appointment" and d.get("booking"):
            b = d["booking"]
            return (f"I found your {pretty_service(b['service'])} on {pretty_when(b['date'], b['time'])}. "
                    f"What new day and time would you like?")
        if d.get("intent") == "check_availability" and d["missing"] == ["date"]:
            return f"Sure, which day would you like me to check for {svc}?"
        return question
    if kind == "suggest_preference":
        label = {"service": "service", "time": "time"}[d["slot"]]
        value = pretty_service(d["value"]) if d["slot"] == "service" else pretty_time(d["value"])
        return f"Would you like your usual {label} ({value})? Reply yes, or tell me another one."
    if kind == "invalid_date":
        return "That date doesn't look valid. Could you give me the day again (for example 'tomorrow' or '20 December')?"
    if kind == "invalid_time":
        return "That time doesn't look valid. What time would you like (for example '3 PM' or '15:30')?"
    if kind == "date_in_past":
        return f"{pretty_date(d['date'])} has already passed. Which upcoming day would you like?"
    if kind == "time_in_past":
        return f"{pretty_time(d['time'])} today has already passed. Would you like a later time, or another day?"
    if kind == "closed_day":
        return f"We're closed on {pretty_date(d['date']).split(',')[0]}s. Which other day works for you?"
    if kind == "too_far":
        return f"We can only book up to {d['max_days']} days ahead. Could you pick an earlier date?"
    if kind == "outside_hours":
        return (f"{pretty_time(d['time'])} is outside our working hours "
                f"({pretty_time(d['open'])} - {pretty_time(d['close'])}). What time within those hours suits you?")
    if kind == "unavailable":
        return (f"Sorry, {svc} isn't available on {pretty_when(d['date'], d['time'])}. "
                f"These times are free:\n{_alts(d['alternatives'])}\nWhich one would you like?")
    if kind == "no_alternatives":
        return f"Sorry, I couldn't find any free {svc} slots around {pretty_date(d['date'])}. Would another week work?"
    if kind == "booked":
        b = d["booking"]
        return f"Done! Your {pretty_service(b['service'])} is booked for {pretty_when(b['date'], b['time'])}. Booking ID: {b['booking_id']}."
    if kind == "rescheduled":
        b, p = d["booking"], d["previous"]
        return (f"Your {pretty_service(b['service'])} was moved from {pretty_when(p['date'], p['time'])} "
                f"to {pretty_when(b['date'], b['time'])}. Booking ID: {b['booking_id']}.")
    if kind == "confirm_cancel":
        b = d["booking"]
        return (f"I found your {pretty_service(b['service'])} on {pretty_when(b['date'], b['time'])} "
                f"({b['booking_id']}). Do you want me to cancel it? (yes/no)")
    if kind == "cancelled":
        b = d["booking"]
        return f"Your {pretty_service(b['service'])} on {pretty_when(b['date'], b['time'])} ({b['booking_id']}) has been cancelled."
    if kind == "cancel_aborted":
        return "No problem, I've kept your booking as is."
    if kind == "availability":
        if d.get("time"):
            if d["available"]:
                return f"Yes, {svc} is available on {pretty_when(d['date'], d['time'])}. Want me to book it?"
            return (f"{svc.capitalize()} isn't available on {pretty_when(d['date'], d['time'])}. "
                    f"These times are free:\n{_alts(d['alternatives'])}\nWould you like one of them?")
        if d["available"]:
            slots = ", ".join(pretty_time(s) for s in d["slots"][:8])
            more = " ..." if len(d["slots"]) > 8 else ""
            return f"Free {svc} times on {pretty_date(d['date'])}: {slots}{more}. Which one would you like?"
        return (f"No free {svc} slots on {pretty_date(d['date'])}. "
                f"Closest options:\n{_alts(d['alternatives'])}\nWould you like one of them?"
                if d["alternatives"] else f"No free {svc} slots on {pretty_date(d['date'])}.")
    if kind == "services":
        lines = [f"  - {pretty_service(s['name'])}: {s['duration_minutes']} min, {s['price']} {s['currency']}" for s in d["services"]]
        return "Here are our services:\n" + "\n".join(lines)
    if kind == "history":
        lines = [f"  - {b['booking_id']}: {pretty_service(b['service'])} on {pretty_when(b['date'], b['time'])} ({b['status']})"
                 for b in d["bookings"]]
        return "Here are your bookings:\n" + "\n".join(lines)
    if kind == "no_history":
        return "You don't have any bookings yet."
    if kind == "no_upcoming":
        return "I couldn't find any upcoming bookings for you."
    if kind == "booking_not_found":
        return f"I couldn't find booking {d['booking_id']} under your account. Could you double-check the booking ID?"
    if kind == "choose_booking":
        lines = [f"  {i}. {pretty_service(b['service'])} on {pretty_when(b['date'], b['time'])} ({b['booking_id']})"
                 for i, b in enumerate(d["options"], 1)]
        return f"You have several bookings. Which one do you mean?\n" + "\n".join(lines)
    if kind == "same_slot":
        return "That's the same time your booking already has. Which new day/time would you like instead?"
    if kind == "pick_alternative":
        return f"Which one would you like?\n{_alts(d['alternatives'])}"
    if kind == "declined_alternatives":
        return "No problem. What other day or time would work for you?"
    if kind == "offer_declined":
        return "Alright. Let me know if you need anything else."
    if kind == "tool_failed":
        return "Sorry, I'm having a technical problem reaching the booking system right now. Please try again in a moment - nothing was changed."
    if kind == "service_not_found":
        return "We don't offer that service. Ask me for our services list to see what's available."
    if kind == "tool_error":
        return f"Sorry, I couldn't complete that: {d.get('message', 'unexpected error')}."
    if kind == "unknown":
        return ("I can help you book, check, reschedule or cancel appointments, see our services, "
                "or review your booking history. What would you like to do?")
    if kind == "reask":
        return "Sorry, I didn't catch that. " + d["question"]
    return "Sorry, something went wrong on my side."


def now_str(now: datetime) -> str:
    return now.strftime("%A %Y-%m-%d %H:%M")

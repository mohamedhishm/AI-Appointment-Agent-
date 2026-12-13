"""The single place where the frontend reads and writes appointment data.

Two operating modes are supported:

* Mock Mode (default, ``MOCK_MODE=true``) keeps everything in memory and makes
  the frontend fully usable without a backend.
* API Mode (``MOCK_MODE=false``) sends HTTP requests to ``API_BASE_URL``.

The UI only calls the functions in this module. No component sends HTTP
requests directly, so the mode can change without a UI change. API paths are
implemented by the FastAPI backend and documented in the README.
"""

from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import requests
from dotenv import load_dotenv

from services.mock_data import (
    BLOCKING_STATUSES,
    CLOSING_TIME,
    DEFAULT_CUSTOMER,
    SERVICES,
    SERVICE_NAMES,
    SLOT_MINUTES,
    STATUSES,
    build_sample_appointments,
    get_service_duration,
    get_service_price,
    get_slots,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_BASE_URL = "http://localhost:8000"
DEFAULT_TIMEOUT = 10.0

# Proposed endpoint paths. Agree the final version with the backend developer.
ENDPOINTS: dict[str, str] = {
    "appointments": "/appointments",
    "appointment": "/appointments/{appointment_id}",
    "cancel": "/appointments/{appointment_id}/cancel",
    "slots": "/availability",
    "chat": "/chat",
    "statistics": "/dashboard/statistics",
}

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ApiError(Exception):
    """A problem the UI can show to the customer as a clear message."""


class ValidationError(ApiError):
    """The submitted data is not valid. ``fields`` holds per-field messages."""

    def __init__(self, message: str, fields: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.fields = fields or {}


class SlotUnavailableError(ApiError):
    """The requested time is taken. ``alternatives`` holds other open times."""

    def __init__(self, message: str, alternatives: list[str] | None = None) -> None:
        super().__init__(message)
        self.alternatives = list(alternatives or [])


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def api_config() -> dict:
    """Read the current configuration from environment variables."""
    base_url = (os.getenv("API_BASE_URL") or DEFAULT_BASE_URL).strip() or DEFAULT_BASE_URL
    try:
        timeout = float(os.getenv("API_TIMEOUT", DEFAULT_TIMEOUT))
    except (TypeError, ValueError):
        timeout = DEFAULT_TIMEOUT
    return {
        "base_url": base_url.rstrip("/"),
        "mock_mode": _env_bool("MOCK_MODE", True),
        "timeout": timeout,
    }


def is_mock_mode() -> bool:
    """True when the app runs without a backend."""
    return bool(api_config()["mock_mode"])


# ---------------------------------------------------------------------------
# Mock store
# ---------------------------------------------------------------------------

_FALLBACK_STORE: dict = {}


def _store() -> dict:
    """Return the data store for the current session.

    Inside a Streamlit run the data lives in ``st.session_state`` so every page
    shares it. Outside Streamlit (unit tests) a small module dict is used.
    """
    try:
        import streamlit as st
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        if get_script_run_ctx(suppress_warning=True) is not None:
            return st.session_state
    except Exception:  # pragma: no cover - Streamlit is optional outside the app
        pass
    return _FALLBACK_STORE


def reset_mock_store() -> None:
    """Drop the module-level mock store (used by tests)."""
    _FALLBACK_STORE.clear()


def _appointments() -> list[dict]:
    store = _store()
    if "appointments" not in store:
        store["appointments"] = build_sample_appointments()
    return store["appointments"]


def _replace_appointments(items: list[dict]) -> None:
    _store()["appointments"] = items


def _copy(item: dict) -> dict:
    return dict(item)


def _sort_key(item: dict) -> tuple[str, str]:
    return (str(item.get("date", "")), str(item.get("time", "")))


def _normalise_date(value) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value or "").strip()[:10]


def _normalise_time(value) -> str:
    return str(value or "").strip()[:5]


def _minutes(slot: str) -> int:
    try:
        hour, minute = slot.split(":")[:2]
        return int(hour) * 60 + int(minute)
    except (ValueError, AttributeError):
        return -1


def _day_end_minutes() -> int:
    return CLOSING_TIME.hour * 60 + CLOSING_TIME.minute


def _blocks_slot(item: dict) -> bool:
    return item.get("status") in BLOCKING_STATUSES


def _available_times(
    appointments: list[dict],
    date_value: str,
    duration: int,
    exclude_id: str | None = None,
) -> list[str]:
    """Open start times for a date, taking durations into account."""
    booked: list[tuple[int, int]] = []
    for item in appointments:
        if item.get("id") == exclude_id:
            continue
        if str(item.get("date")) != date_value or not _blocks_slot(item):
            continue
        start = _minutes(str(item.get("time")))
        if start < 0:
            continue
        booked.append((start, start + int(item.get("duration") or SLOT_MINUTES)))

    open_slots: list[str] = []
    for slot in get_slots():
        start = _minutes(slot)
        end = start + duration
        if end > _day_end_minutes():
            continue
        overlaps = any(start < busy_end and busy_start < end for busy_start, busy_end in booked)
        if not overlaps:
            open_slots.append(slot)
    return open_slots


def _next_id(appointments: list[dict]) -> str:
    numbers = []
    for item in appointments:
        match = re.match(r"^APT-(\d+)$", str(item.get("id", "")))
        if match:
            numbers.append(int(match.group(1)))
    return f"APT-{max(numbers, default=1000) + 1}"


def _validate_payload(payload: dict, partial: bool = False) -> dict:
    """Validate booking data and return a clean copy. Raises ValidationError."""
    errors: dict[str, str] = {}
    cleaned: dict[str, str] = {}

    if not partial or "customer_name" in payload:
        name = str(payload.get("customer_name") or "").strip()
        if len(name) < 2:
            errors["customer_name"] = "Enter the customer name (at least 2 characters)."
        cleaned["customer_name"] = name

    if not partial or "email" in payload:
        email = str(payload.get("email") or "").strip()
        if not EMAIL_PATTERN.match(email):
            errors["email"] = "Enter a valid email, for example name@example.com."
        cleaned["email"] = email

    if not partial or "phone" in payload:
        phone = str(payload.get("phone") or "").strip()
        if len(re.sub(r"\D", "", phone)) < 7:
            errors["phone"] = "Enter a phone number with at least 7 digits."
        cleaned["phone"] = phone

    if not partial or "service" in payload:
        service = str(payload.get("service") or "").strip()
        if service not in SERVICES:
            errors["service"] = "Choose one of the listed services."
        cleaned["service"] = service

    if not partial or "date" in payload:
        raw_date = _normalise_date(payload.get("date"))
        try:
            parsed_date = date.fromisoformat(raw_date)
        except ValueError:
            parsed_date = None
            errors["date"] = "Choose a valid appointment date."
        if parsed_date and parsed_date < date.today():
            errors["date"] = "Choose today or a later date."
        cleaned["date"] = raw_date

    if not partial or "time" in payload:
        time_value = _normalise_time(payload.get("time"))
        if time_value not in get_slots():
            errors["time"] = "Choose an available time slot."
        cleaned["time"] = time_value

    if "notes" in payload:
        cleaned["notes"] = str(payload.get("notes") or "").strip()

    if errors:
        raise ValidationError("Please correct the marked fields and try again.", errors)
    return cleaned


def _time_is_free(
    appointments: list[dict],
    date_value: str,
    time_value: str,
    duration: int,
    exclude_id: str | None = None,
) -> bool:
    return time_value in _available_times(appointments, date_value, duration, exclude_id)


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------


def get_appointments(
    status: str | None = None,
    service: str | None = None,
    date_value: str | None = None,
) -> list[dict]:
    """Return appointments, newest appointment date first, with filters."""
    if is_mock_mode():
        items = [_copy(item) for item in _appointments()]
        if status and status != "All":
            items = [item for item in items if item.get("status") == status]
        if service and service != "All":
            items = [item for item in items if item.get("service") == service]
        if date_value:
            wanted = _normalise_date(date_value)
            items = [item for item in items if str(item.get("date")) == wanted]
        return sorted(items, key=_sort_key)

    params = {}
    if status and status != "All":
        params["status"] = status
    if service and service != "All":
        params["service"] = service
    if date_value:
        params["date"] = _normalise_date(date_value)
    data = _request("GET", ENDPOINTS["appointments"], params=params or None)
    return _as_appointment_list(data)


def get_appointment(appointment_id: str) -> dict | None:
    """Return one appointment, or None when it does not exist."""
    if is_mock_mode():
        for item in _appointments():
            if item.get("id") == appointment_id:
                return _copy(item)
        return None

    path = ENDPOINTS["appointment"].format(appointment_id=appointment_id)
    try:
        data = _request("GET", path)
    except ApiError as exc:
        if isinstance(exc, NotFoundError):
            return None
        raise
    return _as_appointment(data)


def get_available_slots(
    date_value,
    service: str | None = None,
    exclude_id: str | None = None,
) -> list[str]:
    """Return open start times ("HH:MM") for a date.

    ``service`` sets the required duration. ``exclude_id`` lets a reschedule
    keep the appointment's current slot.
    """
    day = _normalise_date(date_value)
    try:
        parsed = date.fromisoformat(day)
    except ValueError:
        return []
    if parsed < date.today():
        return []

    if is_mock_mode():
        duration = get_service_duration(service or "") if service else SLOT_MINUTES
        return _available_times(_appointments(), day, duration, exclude_id)

    params = {"date": day}
    if service:
        params["service"] = service
    if exclude_id:
        params["exclude_id"] = exclude_id
    data = _request("GET", ENDPOINTS["slots"], params=params)
    if isinstance(data, dict):
        data = data.get("slots", [])
    if not isinstance(data, list):
        raise ApiError("The booking service returned an unexpected answer.")
    return [_normalise_time(item if isinstance(item, str) else item.get("time", "")) for item in data]


def create_appointment(payload: dict) -> dict:
    """Create an appointment. Raises SlotUnavailableError when the time is taken."""
    if is_mock_mode():
        data = _validate_payload(payload)
        appointments = _appointments()
        duration = get_service_duration(data["service"])
        if not _time_is_free(appointments, data["date"], data["time"], duration):
            alternatives = _available_times(appointments, data["date"], duration)
            raise SlotUnavailableError(
                f"The {_human_time(data['time'])} slot on {_human_date(data['date'])} "
                "is not available.",
                alternatives,
            )
        new_item = {
            "id": _next_id(appointments),
            "customer_name": data["customer_name"],
            "email": data["email"],
            "phone": data["phone"],
            "service": data["service"],
            "date": data["date"],
            "time": data["time"],
            "duration": duration,
            "price": get_service_price(data["service"]),
            "status": "Confirmed",
            "notes": data.get("notes", ""),
            "created_at": datetime.now().isoformat(timespec="minutes"),
        }
        appointments.append(new_item)
        return _copy(new_item)

    data = _request("POST", ENDPOINTS["appointments"], json=payload)
    return _as_appointment(data)


def update_appointment(appointment_id: str, changes: dict) -> dict:
    """Update one appointment. Raises ApiError when it does not exist."""
    if is_mock_mode():
        appointments = _appointments()
        current = next((item for item in appointments if item.get("id") == appointment_id), None)
        if current is None:
            raise ApiError("That appointment no longer exists.")
        if current.get("status") == "Cancelled":
            raise ApiError("A cancelled appointment cannot be changed.")

        merged = {**current, **{key: value for key, value in changes.items() if value is not None}}
        data = _validate_payload(merged)
        duration = get_service_duration(data["service"])
        if not _time_is_free(
            appointments, data["date"], data["time"], duration, exclude_id=appointment_id
        ):
            alternatives = _available_times(
                appointments, data["date"], duration, exclude_id=appointment_id
            )
            raise SlotUnavailableError(
                f"The {_human_time(data['time'])} slot on {_human_date(data['date'])} "
                "is not available.",
                alternatives,
            )

        current.update(
            {
                "customer_name": data["customer_name"],
                "email": data["email"],
                "phone": data["phone"],
                "service": data["service"],
                "date": data["date"],
                "time": data["time"],
                "duration": duration,
                "price": get_service_price(data["service"]),
                "notes": data.get("notes", ""),
                "updated_at": datetime.now().isoformat(timespec="minutes"),
            }
        )
        return _copy(current)

    path = ENDPOINTS["appointment"].format(appointment_id=appointment_id)
    data = _request("PATCH", path, json=changes)
    return _as_appointment(data)


def cancel_appointment(appointment_id: str, reason: str = "") -> dict:
    """Cancel an appointment and return the updated record."""
    if is_mock_mode():
        appointments = _appointments()
        current = next((item for item in appointments if item.get("id") == appointment_id), None)
        if current is None:
            raise ApiError("That appointment no longer exists.")
        if current.get("status") == "Cancelled":
            return _copy(current)
        current["status"] = "Cancelled"
        current["updated_at"] = datetime.now().isoformat(timespec="minutes")
        if reason.strip():
            current["cancel_reason"] = reason.strip()
        return _copy(current)

    path = ENDPOINTS["cancel"].format(appointment_id=appointment_id)
    data = _request("POST", path, json={"reason": reason})
    return _as_appointment(data)


def get_dashboard_statistics() -> dict:
    """Return every number the dashboard shows, calculated from the data."""
    if is_mock_mode():
        return _mock_statistics()

    data = _request("GET", ENDPOINTS["statistics"])
    if not isinstance(data, dict):
        raise ApiError("The booking service returned an unexpected answer.")
    return data


def send_chat_message(
    message: str,
    history: list[dict] | None = None,
    *,
    conversation_id: str | None = None,
    profile: dict | None = None,
) -> dict:
    """Send a customer message to the assistant.

    Returns a dict with ``reply`` (markdown text) and ``intent`` (a short label).
    """
    text = (message or "").strip()
    if not text:
        return {"reply": "Please type a message and I will help you.", "intent": "empty"}

    if is_mock_mode():
        return _mock_agent_reply(text, history)

    if conversation_id is None:
        conversation_id = uuid4().hex
    data = _request(
        "POST",
        ENDPOINTS["chat"],
        json={
            "conversation_id": conversation_id,
            "message": text,
            "history": history or [],
            "profile": profile or {},
        },
    )
    if not isinstance(data, dict) or not str(data.get("reply", "")).strip():
        raise ApiError("The booking service returned an unexpected answer.")
    return {"reply": str(data["reply"]), "intent": str(data.get("intent", "unknown"))}


# ---------------------------------------------------------------------------
# Dashboard statistics (Mock Mode)
# ---------------------------------------------------------------------------


def _is_upcoming(item: dict, now: datetime) -> bool:
    if item.get("status") not in BLOCKING_STATUSES:
        return False
    try:
        start = datetime.fromisoformat(f"{item['date']}T{item['time']}")
    except (KeyError, ValueError):
        return False
    return start >= now


def _mock_statistics() -> dict:
    appointments = [_copy(item) for item in _appointments()]
    now = datetime.now()
    today = date.today().isoformat()

    status_counts = {status: 0 for status in STATUSES}
    for item in appointments:
        if item.get("status") in status_counts:
            status_counts[item["status"]] += 1

    upcoming_items = sorted(
        [item for item in appointments if _is_upcoming(item, now)],
        key=_sort_key,
    )
    recent_items = sorted(
        appointments,
        key=lambda item: str(item.get("created_at", "")),
        reverse=True,
    )[:6]
    open_today = _available_times(appointments, today, SLOT_MINUTES)

    return {
        "total": len(appointments),
        "upcoming": len(upcoming_items),
        "confirmed": status_counts["Confirmed"],
        "cancelled": status_counts["Cancelled"],
        "pending": status_counts["Pending"],
        "completed": status_counts["Completed"],
        "today": len([item for item in appointments if item.get("date") == today]),
        "status_counts": status_counts,
        "recent": recent_items,
        "upcoming_list": upcoming_items[:6],
        "available_slots_today": open_today,
        "available_slot_count": len(open_today),
    }


# ---------------------------------------------------------------------------
# HTTP helpers (API Mode)
# ---------------------------------------------------------------------------


class NotFoundError(ApiError):
    """The requested record does not exist."""


def _json_or_empty(response: requests.Response) -> dict | list | None:
    try:
        return response.json()
    except ValueError:
        return None


def _request(method: str, path: str, **kwargs):
    cfg = api_config()
    url = f"{cfg['base_url']}{path}"
    try:
        response = requests.request(method, url, timeout=cfg["timeout"], **kwargs)
    except requests.exceptions.Timeout as exc:
        raise ApiError(
            "The booking service did not answer in time. Check API_BASE_URL, or set MOCK_MODE=true."
        ) from exc
    except requests.exceptions.RequestException as exc:
        raise ApiError(
            "The booking service cannot be reached. Check API_BASE_URL, or set MOCK_MODE=true."
        ) from exc

    if response.status_code == 404:
        raise NotFoundError("The booking service could not find that record.")

    if 400 <= response.status_code < 500:
        payload = _json_or_empty(response)
        detail = ""
        alternatives: list[str] = []
        if isinstance(payload, dict):
            detail = str(payload.get("detail") or payload.get("message") or "")
            raw_alternatives = payload.get("alternatives") or []
            if isinstance(raw_alternatives, list):
                alternatives = [str(item) for item in raw_alternatives]
        detail = detail or "The booking service rejected the request."
        if response.status_code == 409:
            raise SlotUnavailableError(detail, alternatives)
        raise ValidationError(detail)

    if response.status_code >= 500:
        raise ApiError("The booking service had a problem. Try again in a moment.")

    data = _json_or_empty(response)
    if data is None and response.content:
        raise ApiError("The booking service returned an unexpected answer.")
    return data


def _as_appointment_list(data) -> list[dict]:
    if isinstance(data, dict):
        data = data.get("appointments", data.get("items"))
    if not isinstance(data, list):
        raise ApiError("The booking service returned an unexpected answer.")
    return [item for item in data if isinstance(item, dict)]


def _as_appointment(data) -> dict:
    if isinstance(data, dict) and isinstance(data.get("appointment"), dict):
        data = data["appointment"]
    if not isinstance(data, dict):
        raise ApiError("The booking service returned an unexpected answer.")
    return data


# ---------------------------------------------------------------------------
# Mock assistant
# ---------------------------------------------------------------------------

_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}

_SERVICE_ALIASES = {
    "haircut": "Haircut",
    "hair cut": "Haircut",
    "styling": "Hair Styling",
    "hair styling": "Hair Styling",
    "blow dry": "Hair Styling",
    "beard": "Beard Trim",
    "beard trim": "Beard Trim",
    "facial": "Facial Treatment",
    "facial treatment": "Facial Treatment",
    "massage": "Massage",
    "consultation": "Consultation",
    "consult": "Consultation",
}

_BOOK_WORDS = ("book", "booking", "reserve", "schedule", "make an appointment")
_CANCEL_WORDS = ("cancel", "call off")
_RESCHEDULE_WORDS = ("reschedule", "move my", "move the", "change my appointment", "postpone", "shift my")
_VIEW_WORDS = ("my appointment", "my booking", "show my", "list my", "view my", "booking history", "upcoming appointment")
_AVAILABILITY_WORDS = ("available", "availability", "free slot", "open slot", "slots", "free time", "openings")
_SERVICE_WORDS = ("service", "services", "price", "prices", "cost", "how much", "offer", "menu")


def _human_date(value: str) -> str:
    try:
        parsed = date.fromisoformat(str(value)[:10])
    except ValueError:
        return str(value)
    return parsed.strftime("%a, %d %b %Y")


def _human_time(value: str) -> str:
    minutes = _minutes(str(value)[:5])
    if minutes < 0:
        return str(value)
    hour, minute = divmod(minutes, 60)
    suffix = "AM" if hour < 12 else "PM"
    display_hour = hour % 12 or 12
    return f"{display_hour}:{minute:02d} {suffix}"


def _human_range(start: str, duration: int) -> str:
    minutes = _minutes(start)
    if minutes < 0:
        return _human_time(start)
    end_minutes = minutes + duration
    return f"{_human_time(start)} – {_human_time(f'{end_minutes // 60:02d}:{end_minutes % 60:02d}')}"


def _extract_service(text: str) -> str | None:
    for alias in sorted(_SERVICE_ALIASES, key=len, reverse=True):
        if alias in text:
            return _SERVICE_ALIASES[alias]
    return None


def _extract_date(text: str, today: date | None = None) -> date | None:
    today = today or date.today()
    if "day after tomorrow" in text:
        return today + timedelta(days=2)
    if "tomorrow" in text:
        return today + timedelta(days=1)
    if "today" in text or "tonight" in text:
        return today

    for index, name in enumerate(_WEEKDAYS):
        if re.search(rf"\b{name}\b", text):
            delta = (index - today.weekday()) % 7
            return today + timedelta(days=delta or 7)

    match = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", text)
    if match:
        day, month = int(match.group(1)), int(match.group(2))
        year_part = match.group(3)
        year = today.year if not year_part else int(year_part)
        if year < 100:
            year += 2000
        try:
            parsed = date(year, month, day)
        except ValueError:
            parsed = None
        if parsed:
            if not year_part and parsed < today:
                try:
                    parsed = date(year + 1, month, day)
                except ValueError:
                    pass
            return parsed

    for name, month in _MONTHS.items():
        match = re.search(rf"\b(\d{{1,2}})\s+{name}\b|\b{name}\s+(\d{{1,2}})\b", text)
        if match:
            day = int(match.group(1) or match.group(2))
            try:
                parsed = date(today.year, month, day)
            except ValueError:
                return None
            if parsed < today:
                parsed = date(today.year + 1, month, day)
            return parsed

    return None


def _extract_time(text: str) -> str | None:
    match = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)\b", text)
    meridiem = ""
    if match:
        meridiem = match.group(3).replace(".", "")[:2]
    else:
        match = re.search(r"\bat\s+(\d{1,2})(?::(\d{2}))?\b", text)
        if not match:
            match = re.search(r"\b(\d{1,2}):(\d{2})\b", text)
    if not match:
        return None

    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    if minute not in (0, 30):
        minute = 0
    if meridiem == "pm" and hour < 12:
        hour += 12
    elif meridiem == "am" and hour == 12:
        hour = 0
    elif not meridiem and 1 <= hour <= 7:
        hour += 12  # "at 3" means 3 PM in a daytime business
    if not 0 <= hour <= 23:
        return None
    return f"{hour:02d}:{minute:02d}"


def _profile() -> dict:
    profile = dict(DEFAULT_CUSTOMER)
    try:
        import streamlit as st

        stored = st.session_state.get("profile")
        if isinstance(stored, dict):
            profile.update({key: value for key, value in stored.items() if value})
    except Exception:
        pass
    return profile


def _customer_appointments(appointments: list[dict], profile: dict) -> list[dict]:
    email = profile.get("email", "").strip().lower()
    name = profile.get("name", "").strip().lower()
    return [
        item
        for item in appointments
        if str(item.get("email", "")).lower() == email
        or str(item.get("customer_name", "")).lower() == name
    ]


def _format_alternatives(alternatives: list[str], limit: int = 5) -> str:
    if not alternatives:
        return "That day has no open time left."
    shown = alternatives[:limit]
    lines = "\n".join(f"- {_human_time(item)}" for item in shown)
    extra = "" if len(alternatives) <= limit else f"\n\n{len(alternatives) - limit} more times are open."
    return lines + extra


def _find_target_appointment(text: str, profile: dict, appointments: list[dict]) -> dict | None:
    match = re.search(r"\bapt-\d+\b", text, re.IGNORECASE)
    if match:
        wanted = match.group(0).upper()
        return next((item for item in appointments if item["id"] == wanted), None)

    mine = [
        item
        for item in _customer_appointments(appointments, profile)
        if _is_upcoming(item, datetime.now())
    ]
    if not mine:
        mine = [
            item
            for item in _customer_appointments(appointments, profile)
            if item.get("status") != "Cancelled"
        ]
    mine.sort(key=_sort_key)
    return mine[0] if mine else None


def _mock_agent_reply(text: str, history=None) -> dict:
    """Simple keyword agent. Realistic replies, no external services."""
    lower = text.lower().strip()
    appointments = _appointments()
    profile = _profile()

    if lower in {"hi", "hello", "hey", "good morning", "good evening"} or lower.startswith("hello "):
        return {
            "intent": "greeting",
            "reply": (
                f"Hello {profile['name'].split()[0]}, welcome back. How can I help you today?\n\n"
                "I can book, reschedule or cancel an appointment, and I can show you the open times."
            ),
        }

    if any(word in lower for word in _CANCEL_WORDS):
        target = _find_target_appointment(text, profile, appointments)
        if target is None:
            return {
                "intent": "cancel",
                "reply": "I could not find an appointment to cancel for your profile. "
                "If you have the reference, send it (it looks like APT-1008).",
            }
        if target.get("status") == "Cancelled":
            return {
                "intent": "cancel",
                "reply": f"Appointment {target['id']} is already cancelled.",
            }
        try:
            cancel_appointment(target["id"], "Cancelled by the customer in chat.")
        except ApiError as exc:
            return {"intent": "cancel", "reply": str(exc)}
        return {
            "intent": "cancel",
            "reply": (
                f"Appointment {target['id']} is cancelled.\n\n"
                f"- Service: {target['service']}\n"
                f"- Date: {_human_date(target['date'])}\n"
                f"- Time: {_human_time(target['time'])}\n\n"
                "You can book a new time at any moment."
            ),
        }

    if any(word in lower for word in _RESCHEDULE_WORDS):
        target = _find_target_appointment(text, profile, appointments)
        if target is None:
            return {
                "intent": "reschedule",
                "reply": "I could not find an appointment for your profile. "
                "Send the reference (for example APT-1008) and the new time.",
            }
        new_date = _extract_date(lower) or date.fromisoformat(str(target["date"])[:10])
        new_time = _extract_time(lower)
        if new_time is None:
            return {
                "intent": "reschedule",
                "reply": (
                    f"Appointment {target['id']} is a {target['service']} on "
                    f"{_human_date(target['date'])} at {_human_time(target['time'])}.\n\n"
                    "Which new date and time would you like?"
                ),
            }
        try:
            updated = update_appointment(
                target["id"],
                {"date": new_date.isoformat(), "time": new_time, "service": target["service"]},
            )
        except SlotUnavailableError as exc:
            return {
                "intent": "reschedule",
                "reply": (
                    f"I can move appointment {target['id']} to {_human_date(new_date.isoformat())}, "
                    f"but {_human_time(new_time)} is taken. These times are open:\n\n"
                    f"{_format_alternatives(exc.alternatives)}\n\n"
                    "Send one of these times and I will move the appointment."
                ),
            }
        except ApiError as exc:
            return {"intent": "reschedule", "reply": str(exc)}
        return {
            "intent": "reschedule",
            "reply": (
                f"Appointment {updated['id']} is moved.\n\n"
                f"- Service: {updated['service']}\n"
                f"- New date: {_human_date(updated['date'])}\n"
                f"- New time: {_human_time(updated['time'])}"
            ),
        }

    if any(word in lower for word in _AVAILABILITY_WORDS) and not any(
        word in lower for word in _BOOK_WORDS
    ):
        day = _extract_date(lower) or date.today()
        service = _extract_service(lower) or "Haircut"
        duration = get_service_duration(service)
        open_times = _available_times(appointments, day.isoformat(), duration)
        if not open_times:
            return {
                "intent": "availability",
                "reply": f"Sorry, {_human_date(day.isoformat())} is fully booked for a {service}.",
            }
        return {
            "intent": "availability",
            "reply": (
                f"Availability for {_human_date(day.isoformat())} ({service}, {duration} minutes):\n\n"
                f"Open: {', '.join(_human_time(item) for item in open_times[:8])}"
                f"{' …' if len(open_times) > 8 else ''}\n\n"
                "Send a booking request with one of these times and I will book it."
            ),
        }

    if any(word in lower for word in _BOOK_WORDS):
        service = _extract_service(lower)
        if service is None:
            return {
                "intent": "booking",
                "reply": "I can help you with that. Which service do you need?\n\n"
                + ", ".join(SERVICE_NAMES)
                + ".",
            }
        day = _extract_date(lower) or date.today() + timedelta(days=1)
        start = _extract_time(lower) or "15:00"
        duration = get_service_duration(service)
        open_times = _available_times(appointments, day.isoformat(), duration)

        if start not in open_times:
            return {
                "intent": "booking",
                "reply": (
                    f"I can help you with that. I checked the availability first.\n\n"
                    f"The {_human_time(start)} slot on {_human_date(day.isoformat())} is already booked. "
                    "These times are still open:\n\n"
                    f"{_format_alternatives(open_times)}\n\n"
                    "Send one of these times and I will book it for you."
                ),
            }

        try:
            booked = create_appointment(
                {
                    "customer_name": profile.get("name", ""),
                    "email": profile.get("email", ""),
                    "phone": profile.get("phone", ""),
                    "service": service,
                    "date": day.isoformat(),
                    "time": start,
                    "notes": "Booked through the chat assistant.",
                }
            )
        except SlotUnavailableError as exc:
            return {
                "intent": "booking",
                "reply": (
                    "That time was taken just now. These times are still open:\n\n"
                    f"{_format_alternatives(exc.alternatives)}\n\n"
                    "Send one of these times and I will book it."
                ),
            }
        except ApiError as exc:
            return {"intent": "booking", "reply": str(exc)}

        return {
            "intent": "booking",
            "reply": (
                "Your appointment is booked.\n\n"
                f"- Reference: {booked['id']}\n"
                f"- Service: {booked['service']}\n"
                f"- Date: {_human_date(booked['date'])}\n"
                f"- Time: {_human_range(booked['time'], booked['duration'])}\n"
                f"- Status: {booked['status']}\n\n"
                f"A confirmation email is sent to {booked['email']}."
            ),
        }

    if any(word in lower for word in _VIEW_WORDS) or (
        "appointment" in lower and any(word in lower for word in ("show", "view", "list", "what are"))
    ):
        mine = sorted(_customer_appointments(appointments, profile), key=_sort_key)
        upcoming = [item for item in mine if _is_upcoming(item, datetime.now())]
        if not upcoming:
            return {
                "intent": "view",
                "reply": "You have no upcoming appointments.\n\n"
                "Tell me the service, date and time, and I will book one for you.",
            }
        lines = "\n".join(
            f"- {item['id']} — {item['service']} — {_human_date(item['date'])}, "
            f"{_human_time(item['time'])} — {item['status']}"
            for item in upcoming
        )
        return {
            "intent": "view",
            "reply": f"Here are your upcoming appointments, {profile['name'].split()[0]}:\n\n{lines}",
        }

    if any(word in lower for word in _SERVICE_WORDS):
        lines = "\n".join(
            f"- {name} — {info['duration']} min — ${info['price']:.0f}"
            for name, info in SERVICES.items()
        )
        return {
            "intent": "services",
            "reply": f"We offer these services:\n\n{lines}\n\n"
            "Send the service, date and time to start a booking.",
        }

    return {
        "intent": "unknown",
        "reply": (
            "I can help with bookings, availability, rescheduling and cancellations.\n\n"
            "For example: *I want to book a haircut tomorrow at 3 PM.*"
        ),
    }

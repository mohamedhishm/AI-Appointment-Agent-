"""Tests for the Streamlit frontend and the mock service layer.

The tests use Streamlit's AppTest for the UI and direct calls for the mock
service, so a real browser or backend is not needed.
"""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = PROJECT_ROOT / "frontend"
for _path in (str(PROJECT_ROOT), str(FRONTEND_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import api_client  # noqa: E402
from services.mock_data import DEFAULT_CUSTOMER, STATUSES  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

APP_PATH = str(FRONTEND_DIR / "app.py")
SECTIONS = ["Chat Assistant", "Dashboard", "Appointments", "Book an Appointment"]


@pytest.fixture(autouse=True)
def isolated_store(monkeypatch):
    """Every test starts with fresh sample data in Mock Mode."""
    api_client.reset_mock_store()
    monkeypatch.setenv("MOCK_MODE", "true")
    yield
    api_client.reset_mock_store()


def _start_app() -> AppTest:
    app = AppTest.from_file(APP_PATH)
    app.run(timeout=60)
    return app


def _button(app: AppTest, key: str):
    for button in app.button:
        if button.key == key:
            return button
    raise AssertionError(f"Button with key {key!r} was not found")


def _text_input(app: AppTest, label: str):
    for element in app.text_input:
        if element.label == label:
            return element
    raise AssertionError(f"Text input with label {label!r} was not found")


def _free_slot(days_ahead: int, service: str = "Haircut") -> tuple[str, str]:
    day = (date.today() + timedelta(days=days_ahead)).isoformat()
    slots = api_client.get_available_slots(day, service)
    assert slots, "Sample data should leave open slots on this date"
    return day, slots[0]


def _booking(day: str, time: str, service: str = "Haircut", name: str = "Test Customer") -> dict:
    return {
        "customer_name": name,
        "email": "test.customer@example.com",
        "phone": "+20 100 111 2222",
        "service": service,
        "date": day,
        "time": time,
        "notes": "Created by a test.",
    }


# ---------------------------------------------------------------------------
# 1. Application initialisation
# ---------------------------------------------------------------------------


def test_application_initialises_with_shared_data():
    app = _start_app()

    assert not app.exception
    assert app.sidebar.radio[0].options == SECTIONS
    assert app.chat_input
    assert len(app.session_state["appointments"]) >= 15
    assert app.session_state["profile"]["name"] == DEFAULT_CUSTOMER["name"]
    assert app.session_state["chat_messages"][0]["role"] == "assistant"


def test_every_section_renders_without_errors():
    app = _start_app()
    for section in SECTIONS:
        app.sidebar.radio[0].set_value(section).run(timeout=60)
        assert not app.exception, f"Section {section} raised an exception"


# ---------------------------------------------------------------------------
# 2 and 3. Chat submission and mock agent responses
# ---------------------------------------------------------------------------


def test_chat_message_submission_adds_customer_and_assistant_messages():
    app = _start_app()
    app.chat_input[0].set_value("What services do you offer?").run(timeout=60)

    assert not app.exception
    messages = app.session_state["chat_messages"]
    assert messages[-2]["role"] == "user"
    assert messages[-1]["role"] == "assistant"
    assert "Haircut" in messages[-1]["content"]
    assert messages[-1]["timestamp"]


def test_mock_agent_handles_each_intent():
    booking_reply = api_client.send_chat_message("I want to book a haircut tomorrow at 3 PM.")
    assert booking_reply["intent"] == "booking"
    assert "is booked" in booking_reply["reply"]

    availability_reply = api_client.send_chat_message("Which slots are available on Friday?")
    assert availability_reply["intent"] == "availability"
    assert "Open:" in availability_reply["reply"]

    view_reply = api_client.send_chat_message("Show my appointments.")
    assert view_reply["intent"] == "view"
    assert "APT-" in view_reply["reply"]

    services_reply = api_client.send_chat_message("What services and prices do you offer?")
    assert services_reply["intent"] == "services"
    assert "Massage" in services_reply["reply"]

    reschedule_reply = api_client.send_chat_message("Reschedule my appointment to next Monday at 1 PM.")
    assert reschedule_reply["intent"] == "reschedule"
    assert reschedule_reply["reply"]

    cancel_reply = api_client.send_chat_message("Cancel my appointment.")
    assert cancel_reply["intent"] == "cancel"
    assert "cancel" in cancel_reply["reply"].lower()

    unknown_reply = api_client.send_chat_message("Tell me a joke.")
    assert unknown_reply["intent"] == "unknown"
    assert "book" in unknown_reply["reply"].lower()


def test_chat_booking_is_saved_and_dashboard_statistics_change():
    before = api_client.get_dashboard_statistics()["total"]
    reply = api_client.send_chat_message("I want to book a haircut tomorrow at 9 AM.")
    after = api_client.get_dashboard_statistics()["total"]

    assert reply["intent"] == "booking"
    assert "is booked" in reply["reply"]
    assert after == before + 1

    stored = [item for item in api_client.get_appointments() if item["date"] == (
        date.today() + timedelta(days=1)
    ).isoformat()]
    assert stored, "The chat booking should exist in the shared data"


# ---------------------------------------------------------------------------
# 4. Successful appointment creation
# ---------------------------------------------------------------------------


def test_create_appointment_success():
    day, slot = _free_slot(20)
    created = api_client.create_appointment(_booking(day, slot))

    assert created["id"].startswith("APT-")
    assert created["status"] == "Confirmed"
    assert created["duration"] > 0
    assert created["date"] == day
    assert created["time"] == slot

    stored = api_client.get_appointment(created["id"])
    assert stored is not None
    assert stored["customer_name"] == "Test Customer"


# ---------------------------------------------------------------------------
# 5 and 6. Unavailable slot and alternatives
# ---------------------------------------------------------------------------


def test_unavailable_slot_returns_alternatives():
    day, slot = _free_slot(21)
    api_client.create_appointment(_booking(day, slot))

    with pytest.raises(api_client.SlotUnavailableError) as error:
        api_client.create_appointment(_booking(day, slot, name="Second Customer"))

    assert "not available" in str(error.value)
    assert error.value.alternatives, "The error should list other open times"
    assert slot not in error.value.alternatives


def test_alternatives_do_not_overlap_the_booked_time():
    day, slot = _free_slot(22)
    api_client.create_appointment(_booking(day, slot))  # 45 minute haircut

    remaining = api_client.get_available_slots(day, "Haircut")
    assert slot not in remaining
    assert "09:30" not in remaining  # overlaps the 45 minute appointment
    assert "10:00" in remaining


def test_cancelling_frees_the_slot():
    day, slot = _free_slot(23)
    created = api_client.create_appointment(_booking(day, slot))
    api_client.cancel_appointment(created["id"], "Test cancel")

    assert slot in api_client.get_available_slots(day, "Haircut")


# ---------------------------------------------------------------------------
# 7 and 8. Cancellation and update
# ---------------------------------------------------------------------------


def test_cancel_appointment_updates_record_and_statistics():
    before = api_client.get_dashboard_statistics()
    appointment = next(
        item for item in api_client.get_appointments() if item["status"] == "Confirmed"
    )

    cancelled = api_client.cancel_appointment(appointment["id"], "Customer request")

    assert cancelled["status"] == "Cancelled"
    after = api_client.get_dashboard_statistics()
    assert after["cancelled"] == before["cancelled"] + 1
    assert after["confirmed"] == before["confirmed"] - 1


def test_update_appointment_changes_date_and_service():
    day, slot = _free_slot(24)
    created = api_client.create_appointment(_booking(day, slot))
    new_day = (date.today() + timedelta(days=25)).isoformat()
    new_slot = api_client.get_available_slots(new_day, "Massage")[0]

    updated = api_client.update_appointment(
        created["id"], {"date": new_day, "time": new_slot, "service": "Massage"}
    )

    assert updated["date"] == new_day
    assert updated["time"] == new_slot
    assert updated["service"] == "Massage"
    assert updated["duration"] == 90
    assert api_client.get_appointment(created["id"])["service"] == "Massage"


def test_update_appointment_rejects_a_taken_slot():
    day = (date.today() + timedelta(days=26)).isoformat()
    first = api_client.create_appointment(_booking(day, "10:00", name="First Customer"))
    second = api_client.create_appointment(_booking(day, "11:00", name="Second Customer"))

    with pytest.raises(api_client.SlotUnavailableError):
        api_client.update_appointment(second["id"], {"time": first["time"]})


def test_cancelled_appointment_cannot_be_updated():
    appointment = next(
        item for item in api_client.get_appointments() if item["status"] == "Cancelled"
    )
    with pytest.raises(api_client.ApiError):
        api_client.update_appointment(appointment["id"], {"notes": "Changed"})


# ---------------------------------------------------------------------------
# 9. Empty appointment data
# ---------------------------------------------------------------------------


def test_empty_appointments_show_empty_state():
    app = AppTest.from_file(APP_PATH)
    app.session_state["appointments"] = []
    app.run(timeout=60)
    app.sidebar.radio[0].set_value("Dashboard").run(timeout=60)

    assert not app.exception
    assert any("No appointments yet" in item.value for item in app.markdown)


def test_empty_statistics_are_zero():
    api_client._store()["appointments"] = []
    stats = api_client.get_dashboard_statistics()

    assert stats["total"] == 0
    assert stats["upcoming"] == 0
    assert stats["confirmed"] == 0
    assert stats["cancelled"] == 0
    assert stats["available_slot_count"] > 0
    assert api_client.get_appointments() == []


# ---------------------------------------------------------------------------
# 10. API connection failure handling
# ---------------------------------------------------------------------------


def test_api_connection_failure_gives_a_clear_message(monkeypatch):
    monkeypatch.setenv("MOCK_MODE", "false")
    monkeypatch.setenv("API_BASE_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("API_TIMEOUT", "1")

    with pytest.raises(api_client.ApiError) as error:
        api_client.get_appointments()

    message = str(error.value)
    assert "cannot be reached" in message or "did not answer in time" in message
    assert "MOCK_MODE=true" in message
    assert "Traceback" not in message


# ---------------------------------------------------------------------------
# UI feedback states
# ---------------------------------------------------------------------------


def test_booking_form_shows_validation_errors():
    app = _start_app()
    app.sidebar.radio[0].set_value("Book an Appointment").run(timeout=60)
    _button(app, "book_submit").click().run(timeout=60)

    assert not app.exception
    assert app.session_state["booking_errors"]
    assert any("Enter the customer name." in item.value for item in app.markdown)


def test_booking_form_creates_an_appointment():
    app = _start_app()
    before = len(app.session_state["appointments"])
    app.sidebar.radio[0].set_value("Book an Appointment").run(timeout=60)

    _text_input(app, "Customer name").set_value("Nadia Salem")
    _text_input(app, "Email").set_value("nadia.salem@example.com")
    _text_input(app, "Phone number").set_value("+20 100 987 6543")
    _button(app, "book_submit").click().run(timeout=60)

    assert not app.exception
    assert len(app.session_state["appointments"]) == before + 1
    newest = app.session_state["appointments"][-1]
    assert newest["customer_name"] == "Nadia Salem"
    assert newest["status"] == "Confirmed"
    # The form starts empty again after a confirmed booking.
    assert _text_input(app, "Customer name").value == ""


def test_filters_and_feedback_on_appointments_page():
    app = _start_app()
    app.sidebar.radio[0].set_value("Appointments").run(timeout=60)

    assert not app.exception
    assert app.selectbox(key="apt_filter_status").options[0] == "All"
    assert app.session_state["appointments"]

    # Filtering by a service returns matching rows only.
    app.selectbox(key="apt_filter_service").set_value("Massage").run(timeout=60)
    assert not app.exception
    visible = api_client.get_appointments(service="Massage")
    assert all(item["service"] == "Massage" for item in visible)

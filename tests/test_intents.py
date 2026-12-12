import datetime as dt
from types import SimpleNamespace

import pytest

from agent import Intent, LLMExtractor, RuleBasedExtractor, TOOL_DEFINITIONS
from agent.intent_classifier import parse_date, parse_time

NOW = dt.datetime(2026, 12, 12, 12, 52, tzinfo=dt.timezone(dt.timedelta(hours=2)))
ex = RuleBasedExtractor()


def run(text):
    return ex.extract(text, NOW)


def test_brief_example_exact_output():
    r = run("Can I book a haircut tomorrow at 3 PM?")
    assert r.to_public_dict() == {"intent": "book_appointment", "service": "haircut", "date": "2026-12-13", "time": "15:00"}


@pytest.mark.parametrize("text,intent", [
    ("Can I book a haircut tomorrow at 3 PM?", Intent.BOOK),
    ("I want a massage on Monday at 11 AM", Intent.BOOK),
    ("Is 3 PM available tomorrow for a haircut?", Intent.CHECK_AVAILABILITY),
    ("Do you have any free slots on Sunday?", Intent.CHECK_AVAILABILITY),
    ("Please reschedule my appointment to Tuesday at 4 PM", Intent.RESCHEDULE),
    ("Can you move my booking to tomorrow?", Intent.RESCHEDULE),
    ("I need to cancel my appointment", Intent.CANCEL),
    ("cancel booking BK-1001", Intent.CANCEL),
    ("What services do you offer?", Intent.GET_SERVICES),
    ("How much is a facial?", Intent.GET_SERVICES),
    ("Show me my booking history", Intent.GET_HISTORY),
    ("What appointments do I have?", Intent.GET_HISTORY),
    ("tell me a joke", Intent.UNKNOWN),
])
def test_six_intents_and_unknown(text, intent):
    assert run(text).intent is intent


@pytest.mark.parametrize("text,date,time", [
    ("book a haircut tomorrow at 3 PM", "2026-12-13", "15:00"),
    ("book a haircut today at 4:30 pm", "2026-12-12", "16:30"),
    ("book a haircut day after tomorrow at 10 AM", "2026-12-14", "10:00"),
    ("book a haircut on 2026-12-20 at 15:30", "2026-12-20", "15:30"),
    ("book a haircut on December 20 at noon", "2026-12-20", "12:00"),
    ("book a haircut on 20th of December at 9am", "2026-12-20", "09:00"),
    ("book a haircut on 20/12 at 2 pm", "2026-12-20", "14:00"),
    ("book a haircut next Monday at 11 am", "2026-12-14", "11:00"),
    ("book a haircut in 3 days at 1 pm", "2026-12-15", "13:00"),
    ("book a haircut January 5 at 10 am", "2027-01-05", "10:00"),
    ("book a haircut tomorrow at 3", "2026-12-13", "15:00"),
    ("book a haircut tomorrow at 10", "2026-12-13", "10:00"),
    ("book a haircut tomorrow at 3 in the afternoon", "2026-12-13", "15:00"),
])
def test_date_time_resolution_uses_current_date(text, date, time):
    r = run(text)
    assert (r.date.isoformat(), r.time.strftime("%H:%M")) == (date, time)


def test_relative_dates_follow_the_given_now_not_the_server_clock():
    later = NOW + dt.timedelta(days=30)
    assert ex.extract("book a haircut tomorrow at 3 PM", later).date.isoformat() == "2027-01-12"


@pytest.mark.parametrize("text", ["book a haircut on February 30 at 3 pm", "book a haircut on 2026-13-45", "book a haircut on 31/11"])
def test_invalid_dates_flagged(text):
    r = run(text)
    assert r.date is None and r.date_error == "invalid_date"


@pytest.mark.parametrize("text", ["book a haircut tomorrow at 25:00", "book a haircut tomorrow at 15 PM", "book a haircut tomorrow at 10:75"])
def test_invalid_times_flagged(text):
    r = run(text)
    assert r.time is None and r.time_error == "invalid_time"


def test_service_synonyms_and_missing_service():
    assert run("I want a hair cut tomorrow").service == "haircut"
    assert run("book a beard trim").service == "beard_trim"
    assert run("book an appointment tomorrow at 3 PM").service is None


def test_reschedule_takes_new_slot_after_to():
    r = run("Move my haircut from Sunday at 10 AM to Monday at 4 PM")
    assert (r.intent, r.date.isoformat(), r.time.strftime("%H:%M")) == (Intent.RESCHEDULE, "2026-12-14", "16:00")


def test_booking_id_and_dialog_acts():
    assert run("cancel booking bk-1001").booking_id == "BK-1001"
    assert run("yes please").dialog_act == "confirm"
    assert run("no thanks").dialog_act == "deny"
    assert run("the second one").choice_index == 2
    assert run("3").choice_index == 3


def test_follow_up_message_alone_has_no_intent_but_has_slots():
    r = run("Tomorrow at 3 PM")
    assert r.intent is Intent.UNKNOWN and r.date and r.time


def test_arabic_input():
    r = run("عايز احجز حلاقة بكرة الساعة 3")
    assert r.to_public_dict() == {"intent": "book_appointment", "service": "haircut", "date": "2026-12-13", "time": "15:00"}
    assert run("عايز الغي الحجز").intent is Intent.CANCEL
    assert run("ايه الخدمات اللي عندكم؟").intent is Intent.GET_SERVICES


def test_parsers_direct():
    assert parse_date("nothing here", NOW.date()) == (None, None)
    assert parse_time("nothing here") == (None, None)


class FakeClient:
    def __init__(self, tool_input=None, error=None):
        self.calls, self._input, self._error = [], tool_input, error
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", input=self._input)])


def test_llm_extractor_uses_forced_function_call_and_resolves_dates_in_code():
    client = FakeClient({"intent": "book_appointment", "service": "haircut", "date_text": "tomorrow", "time_text": "3 PM"})
    r = LLMExtractor(client=client).extract("hey can u fit me in for a cut tmrw 3?", NOW)
    assert r.to_public_dict() == {"intent": "book_appointment", "service": "haircut", "date": "2026-12-13", "time": "15:00"}
    call = client.calls[0]
    assert call["tool_choice"] == {"type": "tool", "name": "extract_request"}
    assert "2026-12-12" in call["system"]


def test_llm_extractor_falls_back_to_rules_when_api_fails():
    extractor = LLMExtractor(client=FakeClient(error=RuntimeError("API down")))
    r = extractor.extract("Can I book a haircut tomorrow at 3 PM?", NOW)
    assert r.intent is Intent.BOOK and r.time.strftime("%H:%M") == "15:00"
    assert extractor.last_used_fallback


def test_tool_definitions_cover_the_six_required_tools():
    names = {t["name"] for t in TOOL_DEFINITIONS}
    assert names == {"check_availability", "book_appointment", "reschedule_appointment",
                     "cancel_appointment", "get_services", "get_customer_bookings"}
    assert all(t["input_schema"]["type"] == "object" and t["description"] for t in TOOL_DEFINITIONS)

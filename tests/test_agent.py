from agent import CustomerPreferences, MockBackend, ToolRegistry
from agent.tools import ToolResult

TOMORROW_3PM_BUSY = {("2026-12-13", "15:00")}


def test_01_book_available_slot_checks_then_books(make_agent):
    agent, backend = make_agent()
    r = agent.handle_message("Can I book a haircut tomorrow at 3 PM?")
    assert r.tools_used == ["check_availability", "book_appointment"]
    assert r.kind == "booked" and "3:00 PM" in r.text
    assert any(b["service"] == "haircut" and b["date"] == "2026-12-13" and b["time"] == "15:00" for b in backend.bookings.values())


def test_02_book_unavailable_offers_alternatives_and_does_not_book(make_agent):
    agent, backend = make_agent(busy_slots=TOMORROW_3PM_BUSY)
    r = agent.handle_message("Can I book a haircut tomorrow at 3 PM?")
    assert r.tools_used == ["check_availability"]
    assert r.kind == "unavailable" and r.needs_input
    assert "2:30 PM" in r.text or "3:30 PM" in r.text
    assert not any(b["time"] == "15:00" and b["date"] == "2026-12-13" for b in backend.bookings.values())


def test_03_customer_picks_an_alternative(make_agent):
    agent, backend = make_agent(busy_slots=TOMORROW_3PM_BUSY)
    agent.handle_message("book a haircut tomorrow at 3 PM")
    r = agent.handle_message("the second one")
    assert r.kind == "booked"
    booked = [b for b in backend.bookings.values() if b["date"] == "2026-12-13" and b["service"] == "haircut"]
    assert booked and booked[0]["time"] != "15:00"


def test_04_conversation_memory_followup_completes_booking(make_agent):
    agent, backend = make_agent()
    r1 = agent.handle_message("I want to book a haircut.")
    assert r1.kind == "ask_missing" and r1.tools_used == [] and "day and time" in r1.text
    r2 = agent.handle_message("Tomorrow at 3 PM")
    assert r2.intent.value == "book_appointment" and r2.kind == "booked"
    assert r2.tools_used == ["check_availability", "book_appointment"]


def test_05_asks_for_each_missing_detail_without_calling_tools(make_agent):
    agent, _ = make_agent()
    r = agent.handle_message("I want to book an appointment")
    assert r.kind == "ask_missing" and r.tools_used == [] and "service" in r.text.lower()
    r = agent.handle_message("haircut")
    assert r.tools_used == [] and "day and time" in r.text
    r = agent.handle_message("Sunday")
    assert r.tools_used == [] and "time" in r.text.lower()
    r = agent.handle_message("at 11 am")
    assert r.kind == "booked"


def test_06_service_missing_only(make_agent):
    agent, _ = make_agent()
    r = agent.handle_message("book tomorrow at 3 PM")
    assert r.kind == "ask_missing" and "service" in r.text.lower() and r.tools_used == []
    assert agent.handle_message("a massage").kind == "booked"


def test_07_preferences_are_offered_and_used(make_agent):
    agent, backend = make_agent(preferences=CustomerPreferences(preferred_service="haircut"))
    r = agent.handle_message("I want to book an appointment")
    assert r.kind == "suggest_preference" and "haircut" in r.text
    agent.handle_message("yes")
    r = agent.handle_message("tomorrow at 2 PM")
    assert r.kind == "booked" and any(b["service"] == "haircut" and b["time"] == "14:00" for b in backend.bookings.values())


def test_08_customer_can_decline_a_suggested_preference(make_agent):
    agent, _ = make_agent(preferences=CustomerPreferences(preferred_service="haircut"))
    agent.handle_message("I want to book an appointment")
    r = agent.handle_message("no")
    assert r.kind == "ask_missing" and "service" in r.text.lower()
    assert agent.handle_message("massage tomorrow at 1 PM").kind == "booked"


def test_09_check_availability_available_then_book_on_yes(make_agent):
    agent, backend = make_agent()
    r = agent.handle_message("Is 3 PM available tomorrow for a haircut?")
    assert r.tools_used == ["check_availability"] and "available" in r.text and "book it" in r.text
    r = agent.handle_message("yes")
    assert r.kind == "booked" and r.tools_used == ["check_availability", "book_appointment"]


def test_10_check_availability_unavailable_with_alternatives(make_agent):
    agent, _ = make_agent(busy_slots=TOMORROW_3PM_BUSY)
    r = agent.handle_message("Is 3 PM available tomorrow for a haircut?")
    assert r.tools_used == ["check_availability"] and "isn't available" in r.text


def test_11_check_availability_for_a_whole_day_lists_slots(make_agent):
    agent, _ = make_agent()
    r = agent.handle_message("Do you have any free slots for a massage on Sunday?")
    assert r.tools_used == ["check_availability"] and "9:00 AM" in r.text


def test_12_no_slots_and_no_alternatives(make_agent):
    agent, _ = make_agent(force_availability=False)
    r = agent.handle_message("book a haircut tomorrow at 3 PM")
    assert r.kind == "no_alternatives" and r.tools_used == ["check_availability"]


def test_13_reschedule_verifies_booking_checks_slot_then_moves(make_agent):
    agent, backend = make_agent()
    r = agent.handle_message("Please reschedule my haircut to Tuesday at 4 PM")
    assert r.tools_used == ["get_customer_bookings", "check_availability", "reschedule_appointment"]
    assert r.kind == "rescheduled"
    assert backend.bookings["BK-1001"]["date"] == "2026-12-15" and backend.bookings["BK-1001"]["time"] == "16:00"


def test_14_reschedule_asks_for_new_slot_then_uses_memory(make_agent):
    agent, backend = make_agent()
    r = agent.handle_message("I need to reschedule my appointment")
    assert r.kind == "ask_missing" and r.tools_used == ["get_customer_bookings"] and "new day and time" in r.text
    r = agent.handle_message("Tuesday at 11 AM")
    assert r.kind == "rescheduled" and backend.bookings["BK-1001"]["time"] == "11:00"


def test_15_reschedule_to_taken_slot_offers_alternatives(make_agent):
    agent, backend = make_agent(busy_slots={("2026-12-15", "16:00")})
    r = agent.handle_message("reschedule my haircut to Tuesday at 4 PM")
    assert r.kind == "unavailable" and "reschedule_appointment" not in r.tools_used
    assert backend.bookings["BK-1001"]["date"] == "2026-12-14"


def test_16_cancel_verifies_then_requires_confirmation_then_cancels(make_agent):
    agent, backend = make_agent()
    r = agent.handle_message("I want to cancel my appointment")
    assert r.tools_used == ["get_customer_bookings"] and r.kind == "confirm_cancel"
    assert backend.bookings["BK-1001"]["status"] == "confirmed"
    r = agent.handle_message("yes")
    assert r.kind == "cancelled" and "cancel_appointment" in r.tools_used
    assert backend.bookings["BK-1001"]["status"] == "cancelled"


def test_17_cancel_declined_keeps_booking(make_agent):
    agent, backend = make_agent()
    agent.handle_message("cancel my appointment")
    r = agent.handle_message("no")
    assert r.kind == "cancel_aborted" and "cancel_appointment" not in r.tools_used
    assert backend.bookings["BK-1001"]["status"] == "confirmed"


def test_18_cancel_with_no_bookings_never_calls_cancel(make_agent):
    agent, _ = make_agent(seed=False)
    r = agent.handle_message("cancel my appointment")
    assert r.kind == "no_upcoming" and r.tools_used == ["get_customer_bookings"]


def test_19_cancel_unknown_booking_id(make_agent):
    agent, _ = make_agent()
    r = agent.handle_message("cancel booking BK-9999")
    assert r.kind == "booking_not_found" and "cancel_appointment" not in r.tools_used


def test_20_several_bookings_ask_which_one(make_agent):
    agent, backend = make_agent()
    agent.handle_message("book a facial tomorrow at 1 PM")
    r = agent.handle_message("cancel my appointment")
    assert r.kind == "choose_booking" and r.needs_input
    r = agent.handle_message("the second one")
    assert r.kind == "confirm_cancel"
    assert agent.handle_message("yes").kind == "cancelled"
    assert sum(b["status"] == "cancelled" for b in backend.bookings.values()) == 1


def test_21_get_services_and_price_question(make_agent):
    agent, backend = make_agent()
    r = agent.handle_message("What services do you offer?")
    assert r.tools_used == ["get_services"] and "massage" in r.text
    r = agent.handle_message("How much is a massage?")
    assert backend.calls[-1] == ("get_services", {"service": "massage"}) and "400" in r.text and "haircut" not in r.text


def test_22_booking_history(make_agent):
    agent, backend = make_agent()
    r = agent.handle_message("Show me my booking history")
    assert r.tools_used == ["get_customer_bookings"] and backend.calls[-1][1]["status"] == "all"
    assert "BK-1001" in r.text and "BK-1002" in r.text


def test_23_info_question_in_the_middle_of_booking_keeps_context(make_agent):
    agent, _ = make_agent()
    agent.handle_message("I want to book a haircut")
    r = agent.handle_message("what services do you have?")
    assert r.tools_used == ["get_services"] and "Back to your request" in r.text
    assert agent.handle_message("tomorrow at 3 PM").kind == "booked"


def test_24_invalid_date_asks_again_without_tools(make_agent):
    agent, _ = make_agent()
    r = agent.handle_message("book a haircut on February 30 at 3 PM")
    assert r.kind == "invalid_date" and r.tools_used == []
    assert agent.handle_message("then 20 December").kind == "booked"


def test_25_past_closed_and_out_of_hours_are_rejected_before_any_tool_call(make_agent):
    agent, _ = make_agent()
    for text, kind in [("book a haircut on 2026-12-01 at 3 PM", "date_in_past"),
                       ("book a haircut today at 10 AM", "time_in_past"),
                       ("book a haircut on Friday at 3 PM", "closed_day"),
                       ("book a haircut tomorrow at 11 PM", "outside_hours"),
                       ("book a haircut tomorrow at 25:00", "invalid_time"),
                       ("book a haircut on 2027-06-01 at 3 PM", "too_far")]:
        agent.reset()
        r = agent.handle_message(text)
        assert (r.kind, r.tools_used) == (kind, []), text


def test_26_transient_tool_failure_is_retried(make_agent):
    agent, _ = make_agent(fail_next={"check_availability": 1})
    r = agent.handle_message("book a haircut tomorrow at 3 PM")
    assert r.kind == "booked"
    assert r.tools_used.count("check_availability") == 1


def test_27_persistent_tool_failure_apologises_never_books_and_can_retry(make_agent):
    agent, backend = make_agent(fail_always={"check_availability"})
    r = agent.handle_message("book a haircut tomorrow at 3 PM")
    assert r.kind == "tool_failed" and "book_appointment" not in r.tools_used and "technical problem" in r.text
    backend.fail_always.clear()
    r = agent.handle_message("try again")
    assert r.kind == "booked"


def test_28_slot_taken_between_check_and_book(make_agent):
    class Racy(MockBackend):
        def book_appointment(self, **kw):
            return ToolResult.fail("SLOT_UNAVAILABLE", "taken", alternatives=[{"date": "2026-12-13", "time": "16:00"}])
    agent, _ = make_agent(backend=Racy(clock=lambda: __import__("conftest").NOW))
    r = agent.handle_message("book a haircut tomorrow at 3 PM")
    assert r.kind == "unavailable" and "4:00 PM" in r.text


def test_29_unknown_request_and_gibberish_followup(make_agent):
    agent, _ = make_agent()
    r = agent.handle_message("What's the weather like?")
    assert r.kind == "unknown" and r.tools_used == [] and "book" in r.text
    agent.handle_message("I want to book a haircut")
    r = agent.handle_message("banana")
    assert r.kind == "reask" and "day and time" in r.text


def test_30_bad_tool_arguments_are_rejected_by_the_registry():
    registry = ToolRegistry(MockBackend())
    assert registry.execute("book_appointment", {"customer_id": "c", "service": "haircut", "date": "tomorrow", "time": "3pm"}).error.code == "INVALID_ARGUMENTS"
    assert registry.execute("fly_to_moon", {}).error.code == "UNKNOWN_TOOL"


def test_31_arabic_conversation_end_to_end(make_agent):
    agent, backend = make_agent()
    r = agent.handle_message("عايز احجز حلاقة بكرة الساعة 3")
    assert r.kind == "booked" and r.tools_used == ["check_availability", "book_appointment"]

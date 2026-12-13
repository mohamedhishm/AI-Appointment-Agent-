"""Availability rules: overlap, working hours, cancelled slots, alternatives."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from backend.config import SalonConfig
from backend.repository import InMemoryBookingRepository
from backend.services.availability import check_availability, list_open_slots, suggest_alternatives
from backend.services.booking import book_appointment
from backend.time_utils import ranges_overlap

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=ZoneInfo("Africa/Cairo"))
SALON = SalonConfig()
DAY = "2026-12-20"


@pytest.fixture
def store():
    repo = InMemoryBookingRepository()
    repo.seed_service("Haircut", 60, 25.0)
    repo.seed_staff("Nadine Farouk", "09:00-17:00")
    repo.seed_customer("Ahmed Hassan", "+201001234501", "ahmed@example.com")
    return repo


def _ids(store):
    return {
        "service_id": store.get_services()[0]["service_id"],
        "staff_id": store.get_staff()[0]["staff_id"],
        "customer_id": next(iter(store.customers)),
    }


def test_partial_overlap_is_a_conflict():
    assert ranges_overlap("15:00", "16:00", "15:30", "16:30")
    assert not ranges_overlap("15:00", "16:00", "16:00", "17:00")


def test_open_slot_is_available(store):
    ids = _ids(store)
    result = check_availability(
        store, ids["service_id"], ids["staff_id"], DAY, "15:00", salon=SALON, clock=lambda: NOW
    )
    assert result.available is True
    assert result.end_time == "16:00"


def test_overlapping_booking_is_not_available(store):
    ids = _ids(store)
    book_appointment(
        store,
        service_id=ids["service_id"],
        staff_id=ids["staff_id"],
        customer_id=ids["customer_id"],
        appointment_date=DAY,
        start_time="15:00",
        salon=SALON,
        clock=lambda: NOW,
    )
    result = check_availability(
        store, ids["service_id"], ids["staff_id"], DAY, "15:30", salon=SALON, clock=lambda: NOW
    )
    assert result.available is False
    assert "14:00" in result.alternatives or "16:00" in result.alternatives


def test_cancelled_booking_does_not_block(store):
    ids = _ids(store)
    booked = book_appointment(
        store,
        service_id=ids["service_id"],
        staff_id=ids["staff_id"],
        customer_id=ids["customer_id"],
        appointment_date=DAY,
        start_time="15:00",
        salon=SALON,
        clock=lambda: NOW,
    )
    store.cancel_appointment(booked["appointment_id"])
    result = check_availability(
        store, ids["service_id"], ids["staff_id"], DAY, "15:00", salon=SALON, clock=lambda: NOW
    )
    assert result.available is True


def test_outside_staff_hours(store):
    ids = _ids(store)
    result = check_availability(
        store, ids["service_id"], ids["staff_id"], DAY, "16:30", salon=SALON, clock=lambda: NOW
    )
    assert result.available is False
    assert "not working" in result.reason.lower() or "hours" in result.reason.lower()


def test_outside_salon_hours(store):
    ids = _ids(store)
    result = check_availability(
        store, ids["service_id"], ids["staff_id"], DAY, "18:00", salon=SALON, clock=lambda: NOW
    )
    assert result.available is False


def test_past_datetime_is_rejected(store):
    ids = _ids(store)
    result = check_availability(
        store, ids["service_id"], ids["staff_id"], "2026-12-12", "15:00", salon=SALON, clock=lambda: NOW
    )
    assert result.available is False
    assert "past" in result.reason.lower()


def test_service_duration_must_fit_before_close(store):
    ids = _ids(store)
    # 60-minute haircut starting at 17:00 would end at 18:00 — staff closes 17:00.
    result = check_availability(
        store, ids["service_id"], ids["staff_id"], DAY, "17:00", salon=SALON, clock=lambda: NOW
    )
    assert result.available is False


def test_unknown_service(store):
    from backend.errors import NotFound

    with pytest.raises(NotFound):
        check_availability(store, 99, 1, DAY, "10:00", salon=SALON, clock=lambda: NOW)


def test_alternatives_are_open_slots_near_the_request(store):
    ids = _ids(store)
    book_appointment(
        store,
        service_id=ids["service_id"],
        staff_id=ids["staff_id"],
        customer_id=ids["customer_id"],
        appointment_date=DAY,
        start_time="15:00",
        salon=SALON,
        clock=lambda: NOW,
    )
    alternatives = suggest_alternatives(
        store, ids["service_id"], DAY, "15:00", ids["staff_id"], salon=SALON, clock=lambda: NOW
    )
    assert alternatives
    assert "15:00" not in alternatives
    open_slots = list_open_slots(
        store, ids["service_id"], DAY, ids["staff_id"], salon=SALON, clock=lambda: NOW
    )
    assert all(slot in open_slots for slot in alternatives)

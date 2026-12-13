"""Availability checks and alternative slot suggestions."""

from __future__ import annotations

from dataclasses import dataclass, field

from backend.config import Clock, SalonConfig, DEFAULT_SALON
from backend.errors import SlotUnavailable, ValidationFailed
from backend.repository import BookingRepository
from backend.services.validation import (
    parse_appointment_date,
    parse_appointment_time,
    require_service,
    require_staff,
    validate_booking_window,
    validate_not_in_past,
    validate_service_fits,
)
from backend.time_utils import end_time_for, minutes, ranges_overlap

BLOCKING_STATUSES = {"Confirmed", "Pending"}


@dataclass
class AvailabilityResult:
    available: bool
    alternatives: list[str] = field(default_factory=list)
    slots: list[str] = field(default_factory=list)
    reason: str = ""
    end_time: str | None = None
    staff_id: int | None = None
    service_id: int | None = None

    def to_dict(self) -> dict:
        payload = {
            "available": self.available,
            "alternatives": self.alternatives,
            "slots": self.slots,
        }
        if self.reason:
            payload["reason"] = self.reason
        if self.end_time:
            payload["end_time"] = self.end_time
        return payload


def _blocking_bookings(
    store: BookingRepository,
    staff_id: int,
    appointment_date: str,
    ignore_appointment_id: int | None = None,
) -> list[dict]:
    busy: list[dict] = []
    for item in store.get_appointments(staff_id=staff_id, appointment_date=appointment_date):
        if item["status"] not in BLOCKING_STATUSES:
            continue
        if ignore_appointment_id is not None and item["appointment_id"] == ignore_appointment_id:
            continue
        busy.append(item)
    return busy


def _conflicts(
    busy: list[dict],
    start_time: str,
    end_time: str,
) -> list[dict]:
    return [
        item
        for item in busy
        if ranges_overlap(start_time, end_time, item["start_time"], item["end_time"])
    ]


def _slot_ok_for_staff(
    store: BookingRepository,
    staff: dict,
    service: dict,
    appointment_date: str,
    start_time: str,
    *,
    salon: SalonConfig,
    clock: Clock | None,
    ignore_appointment_id: int | None,
    enforce_past: bool,
) -> tuple[bool, str]:
    duration = int(service["duration"])
    try:
        if enforce_past:
            validate_not_in_past(appointment_date, start_time, salon=salon, clock=clock)
        validate_booking_window(appointment_date, salon=salon, clock=clock)
        end_time = validate_service_fits(start_time, duration, salon=salon, staff=staff)
    except (ValidationFailed, ValueError) as exc:
        return False, str(exc)

    busy = _blocking_bookings(store, staff["staff_id"], appointment_date, ignore_appointment_id)
    clashes = _conflicts(busy, start_time, end_time)
    if clashes:
        other = clashes[0]
        return False, (
            f"That time overlaps an existing booking "
            f"({other['start_time']}–{other['end_time']})."
        )
    return True, end_time


def list_open_slots(
    store: BookingRepository,
    service_id: int,
    appointment_date: str,
    staff_id: int | None = None,
    *,
    salon: SalonConfig = DEFAULT_SALON,
    clock: Clock | None = None,
    ignore_appointment_id: int | None = None,
) -> list[str]:
    """Start times on ``appointment_date`` where the service can be booked."""
    service = require_service(store, service_id)
    day = parse_appointment_date(appointment_date)
    members = [require_staff(store, staff_id)] if staff_id is not None else store.get_staff()
    if not members:
        return []

    open_slots: list[str] = []
    for start in salon.slot_grid():
        for staff in members:
            ok, _ = _slot_ok_for_staff(
                store,
                staff,
                service,
                day,
                start,
                salon=salon,
                clock=clock,
                ignore_appointment_id=ignore_appointment_id,
                enforce_past=True,
            )
            if ok:
                open_slots.append(start)
                break
    return open_slots


def suggest_alternatives(
    store: BookingRepository,
    service_id: int,
    appointment_date: str,
    start_time: str,
    staff_id: int | None = None,
    *,
    salon: SalonConfig = DEFAULT_SALON,
    clock: Clock | None = None,
    ignore_appointment_id: int | None = None,
    limit: int | None = None,
) -> list[str]:
    """Nearby open times on the same day, closest to the requested start first."""
    limit = salon.alternative_limit if limit is None else limit
    requested = minutes(start_time)
    slots = [
        slot
        for slot in list_open_slots(
            store,
            service_id,
            appointment_date,
            staff_id,
            salon=salon,
            clock=clock,
            ignore_appointment_id=ignore_appointment_id,
        )
        if slot != start_time
    ]
    slots.sort(key=lambda slot: (abs(minutes(slot) - requested), minutes(slot)))
    return slots[:limit]


def check_availability(
    store: BookingRepository,
    service_id: int,
    staff_id: int | None,
    appointment_date: str,
    start_time: str | None,
    *,
    salon: SalonConfig = DEFAULT_SALON,
    clock: Clock | None = None,
    ignore_appointment_id: int | None = None,
) -> AvailabilityResult:
    """Check whether a slot can be booked.

    When ``start_time`` is omitted, ``available`` is true if the day has any
    open slot. When it is set, interval overlap is used (not start-time
    equality), cancelled bookings are ignored, and alternatives are filled
    if the slot is taken.
    """
    service = require_service(store, service_id)
    day = parse_appointment_date(appointment_date)
    staff = require_staff(store, staff_id) if staff_id is not None else None

    slots = list_open_slots(
        store,
        service_id,
        day,
        staff_id,
        salon=salon,
        clock=clock,
        ignore_appointment_id=ignore_appointment_id,
    )

    if not start_time:
        return AvailabilityResult(
            available=bool(slots),
            alternatives=[],
            slots=slots,
            reason="" if slots else "No open slots on that date.",
            service_id=service_id,
            staff_id=staff_id,
        )

    start = parse_appointment_time(start_time)
    if staff is None:
        available = start in slots
        reason = "" if available else "No staff member is free at that time."
        end = end_time_for(start, int(service["duration"])) if available else None
        alternatives = [] if available else suggest_alternatives(
            store, service_id, day, start, None, salon=salon, clock=clock,
            ignore_appointment_id=ignore_appointment_id,
        )
        return AvailabilityResult(
            available=available,
            alternatives=alternatives,
            slots=slots,
            reason=reason,
            end_time=end,
            service_id=service_id,
            staff_id=None,
        )

    ok, detail = _slot_ok_for_staff(
        store,
        staff,
        service,
        day,
        start,
        salon=salon,
        clock=clock,
        ignore_appointment_id=ignore_appointment_id,
        enforce_past=True,
    )
    if ok:
        return AvailabilityResult(
            available=True,
            alternatives=[],
            slots=slots,
            end_time=detail,
            service_id=service_id,
            staff_id=staff_id,
        )

    alternatives = suggest_alternatives(
        store,
        service_id,
        day,
        start,
        staff_id,
        salon=salon,
        clock=clock,
        ignore_appointment_id=ignore_appointment_id,
    )
    return AvailabilityResult(
        available=False,
        alternatives=alternatives,
        slots=slots,
        reason=detail,
        service_id=service_id,
        staff_id=staff_id,
    )


def require_available(
    store: BookingRepository,
    service_id: int,
    staff_id: int | None,
    appointment_date: str,
    start_time: str,
    *,
    salon: SalonConfig = DEFAULT_SALON,
    clock: Clock | None = None,
    ignore_appointment_id: int | None = None,
) -> AvailabilityResult:
    result = check_availability(
        store,
        service_id,
        staff_id,
        appointment_date,
        start_time,
        salon=salon,
        clock=clock,
        ignore_appointment_id=ignore_appointment_id,
    )
    if not result.available:
        raise SlotUnavailable(
            result.reason or "The requested time is not available.",
            alternatives=result.alternatives,
        )
    return result


def first_available_staff(
    store: BookingRepository,
    service_id: int,
    appointment_date: str,
    start_time: str,
    *,
    salon: SalonConfig = DEFAULT_SALON,
    clock: Clock | None = None,
    ignore_appointment_id: int | None = None,
    preferred_staff_id: int | None = None,
) -> dict:
    """Return the first staff member who can take the slot, preferred first."""
    service = require_service(store, service_id)
    members = store.get_staff()
    members.sort(key=lambda item: (item["staff_id"] != preferred_staff_id, item["staff_id"]))
    last_reason = "No staff member is available at that date and time."
    for staff in members:
        ok, detail = _slot_ok_for_staff(
            store,
            staff,
            service,
            appointment_date,
            start_time,
            salon=salon,
            clock=clock,
            ignore_appointment_id=ignore_appointment_id,
            enforce_past=True,
        )
        if ok:
            return staff
        last_reason = detail
    alternatives = suggest_alternatives(
        store,
        service_id,
        appointment_date,
        start_time,
        None,
        salon=salon,
        clock=clock,
        ignore_appointment_id=ignore_appointment_id,
    )
    raise SlotUnavailable(last_reason, alternatives=alternatives)

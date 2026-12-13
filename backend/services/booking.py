"""Create, reschedule and cancel appointments using the repository protocol."""

from __future__ import annotations

from typing import Any, Optional

from database.database import AppointmentConflictError

from backend.config import Clock, SalonConfig, DEFAULT_SALON
from backend.errors import NotFound, SlotUnavailable, ValidationFailed
from backend.repository import BookingRepository
from backend.services.availability import (
    first_available_staff,
    require_available,
    suggest_alternatives,
)
from backend.services.validation import (
    parse_appointment_date,
    parse_appointment_time,
    require_appointment,
    require_customer,
    require_service,
    require_staff,
    validate_customer_payload,
)

Record = dict[str, Any]


def _resolve_service(store: BookingRepository, service_id: int | None, service_name: str | None) -> Record:
    if service_id is not None:
        return require_service(store, service_id)
    if service_name:
        found = store.find_service_by_name(service_name)
        if found is None:
            raise NotFound(f"No service named '{service_name}'.")
        return found
    raise ValidationFailed("A service is required.", {"service": "Choose a service."})


def _resolve_customer(
    store: BookingRepository,
    customer_id: int | None,
    name: str | None,
    phone: str | None,
    email: str | None,
) -> Record:
    if customer_id is not None:
        return require_customer(store, customer_id)
    if not phone:
        raise ValidationFailed(
            "Customer details are required.",
            {"phone": "Enter a phone number or a customer id."},
        )
    cleaned = validate_customer_payload(name or "", phone, email)
    existing = store.get_customer_by_phone(cleaned["phone"])
    if existing is not None:
        return existing
    return store.add_customer(cleaned["name"], cleaned["phone"], cleaned["email"] or None)


def book_appointment(
    store: BookingRepository,
    *,
    service_id: int | None = None,
    service_name: str | None = None,
    staff_id: int | None = None,
    customer_id: int | None = None,
    customer_name: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    appointment_date: str,
    start_time: str,
    notes: str = "",
    salon: SalonConfig = DEFAULT_SALON,
    clock: Clock | None = None,
) -> Record:
    """Validate, check availability, then persist the booking.

    Availability is checked again by the repository insert (SQLite uses
    ``BEGIN IMMEDIATE``). If two requests race for the same slot, the second
    one is rejected and alternatives are returned.
    """
    service = _resolve_service(store, service_id, service_name)
    customer = _resolve_customer(store, customer_id, customer_name, phone, email)
    day = parse_appointment_date(appointment_date)
    start = parse_appointment_time(start_time)

    if staff_id is not None:
        require_staff(store, staff_id)
        chosen_staff_id = staff_id
        require_available(
            store,
            service["service_id"],
            staff_id,
            day,
            start,
            salon=salon,
            clock=clock,
        )
    else:
        member = first_available_staff(
            store,
            service["service_id"],
            day,
            start,
            salon=salon,
            clock=clock,
        )
        chosen_staff_id = member["staff_id"]

    try:
        return store.create_appointment(
            customer["customer_id"],
            service["service_id"],
            chosen_staff_id,
            day,
            start,
            notes=notes or "",
        )
    except AppointmentConflictError as exc:
        alternatives = suggest_alternatives(
            store, service["service_id"], day, start, chosen_staff_id, salon=salon, clock=clock
        )
        raise SlotUnavailable(str(exc), alternatives=alternatives) from exc


def reschedule_appointment(
    store: BookingRepository,
    appointment_id: int,
    *,
    appointment_date: str | None = None,
    start_time: str | None = None,
    service_id: int | None = None,
    service_name: str | None = None,
    staff_id: int | None = None,
    notes: Optional[str] = None,
    salon: SalonConfig = DEFAULT_SALON,
    clock: Clock | None = None,
) -> Record:
    current = require_appointment(store, appointment_id)
    if current["status"] == "Cancelled":
        raise ValidationFailed("A cancelled appointment cannot be modified; create a new one.")

    service = (
        _resolve_service(store, service_id, service_name)
        if service_id is not None or service_name
        else require_service(store, current["service_id"])
    )
    day = parse_appointment_date(appointment_date) if appointment_date else current["appointment_date"]
    start = parse_appointment_time(start_time) if start_time else current["start_time"]
    chosen_staff_id = staff_id if staff_id is not None else current["staff_id"]
    require_staff(store, chosen_staff_id)

    require_available(
        store,
        service["service_id"],
        chosen_staff_id,
        day,
        start,
        salon=salon,
        clock=clock,
        ignore_appointment_id=appointment_id,
    )

    changes: dict[str, Any] = {
        "service_id": service["service_id"],
        "staff_id": chosen_staff_id,
        "appointment_date": day,
        "start_time": start,
    }
    if notes is not None:
        changes["notes"] = notes

    try:
        return store.update_appointment(appointment_id, **changes)
    except AppointmentConflictError as exc:
        alternatives = suggest_alternatives(
            store,
            service["service_id"],
            day,
            start,
            chosen_staff_id,
            salon=salon,
            clock=clock,
            ignore_appointment_id=appointment_id,
        )
        raise SlotUnavailable(str(exc), alternatives=alternatives) from exc


def cancel_appointment(store: BookingRepository, appointment_id: int) -> Record:
    require_appointment(store, appointment_id)
    return store.cancel_appointment(appointment_id)

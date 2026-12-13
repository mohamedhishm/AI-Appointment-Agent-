"""Business-rule checks that do not need a full availability scan."""

from __future__ import annotations

import re
from datetime import date, datetime

from database.models import normalize_date, normalize_time

from backend.config import Clock, SalonConfig, DEFAULT_SALON
from backend.errors import NotFound, ValidationFailed
from backend.repository import BookingRepository
from backend.time_utils import covers_range, end_time_for, minutes, parse_hours

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_PATTERN = re.compile(r"\+?\d{7,15}")


def parse_appointment_date(value) -> str:
    try:
        return normalize_date(value)
    except ValueError as exc:
        raise ValidationFailed("Choose a valid appointment date.", {"date": str(exc)}) from exc


def parse_appointment_time(value) -> str:
    try:
        return normalize_time(value)
    except ValueError as exc:
        raise ValidationFailed("Time must be a real 24-hour time in HH:MM format.", {"time": str(exc)}) from exc


def require_service(store: BookingRepository, service_id: int) -> dict:
    service = store.get_service(service_id)
    if service is None:
        raise NotFound(f"No service found with id {service_id}.")
    if int(service["duration"]) <= 0:
        raise ValidationFailed("Service duration must be greater than zero.")
    return service


def require_staff(store: BookingRepository, staff_id: int) -> dict:
    staff = store.get_staff_member(staff_id)
    if staff is None:
        raise NotFound(f"No staff found with id {staff_id}.")
    return staff


def require_customer(store: BookingRepository, customer_id: int) -> dict:
    customer = store.get_customer(customer_id)
    if customer is None:
        raise NotFound(f"No customer found with id {customer_id}.")
    return customer


def require_appointment(store: BookingRepository, appointment_id: int) -> dict:
    appointment = store.get_appointment(appointment_id)
    if appointment is None:
        raise NotFound(f"No appointment found with id {appointment_id}.")
    return appointment


def validate_customer_payload(name: str, phone: str, email: str | None) -> dict[str, str]:
    fields: dict[str, str] = {}
    clean_name = (name or "").strip()
    if len(clean_name) < 2:
        fields["customer_name"] = "Enter the customer name (at least 2 characters)."

    clean_phone = re.sub(r"[\s\-().]", "", phone or "")
    if not PHONE_PATTERN.fullmatch(clean_phone):
        fields["phone"] = "Enter a phone number with 7-15 digits (optional leading +)."

    clean_email = (email or "").strip().lower()
    if clean_email and not EMAIL_PATTERN.match(clean_email):
        fields["email"] = "Enter a valid email, for example name@example.com."

    if fields:
        raise ValidationFailed("Please correct the marked fields and try again.", fields)
    return {"name": clean_name, "phone": clean_phone, "email": clean_email}


def validate_not_in_past(
    appointment_date: str,
    start_time: str,
    *,
    salon: SalonConfig = DEFAULT_SALON,
    clock: Clock | None = None,
) -> None:
    now = salon.now(clock)
    if now.tzinfo is not None:
        now = now.replace(tzinfo=None)
    try:
        start = datetime.strptime(f"{appointment_date} {start_time}", "%Y-%m-%d %H:%M")
    except ValueError as exc:
        raise ValidationFailed("Date and time are not valid.") from exc
    if start < now:
        raise ValidationFailed(
            "Cannot book an appointment in the past.",
            {"date": "Choose today or a later date and time."},
        )


def validate_booking_window(
    appointment_date: str,
    *,
    salon: SalonConfig = DEFAULT_SALON,
    clock: Clock | None = None,
) -> None:
    day = date.fromisoformat(appointment_date)
    today = salon.now(clock).date()
    if day.weekday() in salon.closed_weekdays:
        raise ValidationFailed("The salon is closed on that day.", {"date": "Choose an opening day."})
    if (day - today).days > salon.max_days_ahead:
        raise ValidationFailed(
            f"Appointments can only be booked up to {salon.max_days_ahead} days ahead.",
            {"date": "Choose an earlier date."},
        )


def validate_within_salon_hours(
    start_time: str,
    end_time: str,
    *,
    salon: SalonConfig = DEFAULT_SALON,
) -> None:
    if not covers_range(salon.open_time, salon.close_time, start_time, end_time):
        raise ValidationFailed(
            f"The appointment must stay within salon hours "
            f"({salon.open_time}–{salon.close_time}).",
            {"time": "Choose a time inside opening hours."},
        )


def validate_staff_working(
    staff: dict,
    start_time: str,
    end_time: str,
) -> None:
    window_start, window_end = parse_hours(staff["working_hours"])
    if not covers_range(window_start, window_end, start_time, end_time):
        raise ValidationFailed(
            f"{staff['name']} is not working at that time "
            f"({staff['working_hours']}).",
            {"time": "Choose a time inside the staff member's hours."},
        )


def validate_service_fits(
    start_time: str,
    duration: int,
    *,
    salon: SalonConfig = DEFAULT_SALON,
    staff: dict | None = None,
) -> str:
    if duration <= 0:
        raise ValidationFailed("Service duration must be greater than zero.")
    try:
        end_time = end_time_for(start_time, duration)
    except ValueError as exc:
        raise ValidationFailed(str(exc), {"time": "The service would run past midnight."}) from exc
    if minutes(end_time) - minutes(start_time) != duration:
        raise ValidationFailed("Service duration does not match the requested slot.")
    validate_within_salon_hours(start_time, end_time, salon=salon)
    if staff is not None:
        validate_staff_working(staff, start_time, end_time)
    return end_time

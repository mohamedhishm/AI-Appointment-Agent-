"""Pydantic models: ALL input validation lives here (no SQL in this file).

Repository functions build one of these models from their arguments before
touching the database. Invalid data raises ``pydantic.ValidationError``,
which is a subclass of ``ValueError``.

Normalisation done here (so the database stores one consistent format):
    * phone  -> digits with optional leading '+', e.g. '+201001234567'
    * email  -> lower-case, or None
    * dates  -> 'YYYY-MM-DD'      * times -> 'HH:MM' (24h)
    * status / preferred_time -> capitalised ('confirmed' -> 'Confirmed')
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Same vocabulary as the frontend (frontend/services/mock_data.py STATUSES).
APPOINTMENT_STATUSES = ("Confirmed", "Pending", "Cancelled", "Completed")
TIME_PREFERENCES = ("Morning", "Afternoon", "Evening")

AppointmentStatus = Literal["Confirmed", "Pending", "Cancelled", "Completed"]
TimePreference = Literal["Morning", "Afternoon", "Evening"]


# ---------------------------------------------------------------------
# Plain helper functions (also used by repositories.py)
# ---------------------------------------------------------------------
def normalize_date(value: Any) -> str:
    """Return ``value`` as 'YYYY-MM-DD'. Accepts a string or a date object."""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        try:
            return datetime.strptime(value.strip(), "%Y-%m-%d").date().isoformat()
        except ValueError:
            pass
    raise ValueError("Date must be a real date in YYYY-MM-DD format.")


def normalize_time(value: Any) -> str:
    """Return ``value`` as 'HH:MM' (24h). Accepts a string or a time object."""
    if isinstance(value, datetime):
        value = value.time()
    if isinstance(value, time):
        return value.strftime("%H:%M")
    if isinstance(value, str):
        try:
            return datetime.strptime(value.strip(), "%H:%M").strftime("%H:%M")
        except ValueError:
            pass
    raise ValueError("Time must be a real 24-hour time in HH:MM format.")


def add_minutes(start_time: str, minutes: int) -> str:
    """Return ``start_time`` + ``minutes`` as 'HH:MM'.

    Raises ValueError if the result would pass midnight (appointments must
    start and end on the same day).
    """
    start = datetime.strptime(normalize_time(start_time), "%H:%M")
    end = start + timedelta(minutes=minutes)
    if end.date() != start.date():
        raise ValueError("The appointment would run past midnight.")
    return end.strftime("%H:%M")


def time_of_day_bucket(start_time: str) -> str:
    """Map a start time to 'Morning' (<12:00), 'Afternoon' (<17:00) or 'Evening'."""
    hour = int(normalize_time(start_time)[:2])
    if hour < 12:
        return "Morning"
    if hour < 17:
        return "Afternoon"
    return "Evening"


# ---------------------------------------------------------------------
# Base class + reusable validators
# ---------------------------------------------------------------------
class _StrictModel(BaseModel):
    """Strip spaces from text and reject unknown fields (catches typos)."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    def _require_some_change(self, *field_names: str) -> None:
        """Used by 'update' models: at least one field must be provided."""
        if all(getattr(self, name) is None for name in field_names):
            raise ValueError("Provide at least one field to update.")


def _clean_phone(value: Any) -> Any:
    if not isinstance(value, str):
        raise ValueError("Phone must be a string.")
    digits = re.sub(r"[\s\-().]", "", value)
    if not re.fullmatch(r"\+?\d{7,15}", digits):
        raise ValueError("Phone must contain 7-15 digits (optional leading +).")
    return digits


def _clean_email(value: Any) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Email must be a string.")
    value = value.strip().lower()
    if value == "":
        return None
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise ValueError("Email address is not valid.")
    return value


def _capitalise_choice(value: Any) -> Any:
    return value.strip().capitalize() if isinstance(value, str) else value


# ---------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------
class CustomerCreate(_StrictModel):
    name: str = Field(min_length=1, max_length=100)
    phone: str
    email: Optional[str] = None

    _check_phone = field_validator("phone", mode="before")(_clean_phone)
    _check_email = field_validator("email", mode="before")(_clean_email)


class CustomerUpdate(_StrictModel):
    """Fields left as None are NOT changed."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    phone: Optional[str] = None
    email: Optional[str] = None

    @field_validator("phone", mode="before")
    @classmethod
    def _check_phone(cls, value: Any) -> Any:
        return None if value is None else _clean_phone(value)

    _check_email = field_validator("email", mode="before")(_clean_email)

    @model_validator(mode="after")
    def _has_changes(self) -> "CustomerUpdate":
        self._require_some_change("name", "phone", "email")
        return self


# ---------------------------------------------------------------------
# Services and staff
# ---------------------------------------------------------------------
class ServiceCreate(_StrictModel):
    service_name: str = Field(min_length=1, max_length=100)
    duration: int = Field(gt=0, le=1440, description="Length in minutes")
    price: float = Field(ge=0)

    @field_validator("price")
    @classmethod
    def _round_price(cls, value: float) -> float:
        return round(value, 2)


def _clean_working_hours(value: str) -> str:
    """Return 'HH:MM-HH:MM' (shared by StaffCreate and StaffUpdate)."""
    parts = value.replace(" ", "").split("-")
    if len(parts) != 2:
        raise ValueError("working_hours must look like '09:00-17:00'.")
    start, end = normalize_time(parts[0]), normalize_time(parts[1])
    if end <= start:
        raise ValueError("working_hours must end after it starts.")
    return f"{start}-{end}"


class StaffCreate(_StrictModel):
    name: str = Field(min_length=1, max_length=100)
    working_hours: str = Field(description="Format 'HH:MM-HH:MM', e.g. '09:00-17:00'")

    _check_hours = field_validator("working_hours")(_clean_working_hours)


class ServiceUpdate(_StrictModel):
    """Fields left as None are NOT changed."""

    service_name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    duration: Optional[int] = Field(default=None, gt=0, le=1440)
    price: Optional[float] = Field(default=None, ge=0)

    @field_validator("price")
    @classmethod
    def _round_price(cls, value: Optional[float]) -> Optional[float]:
        return None if value is None else round(value, 2)

    @model_validator(mode="after")
    def _has_changes(self) -> "ServiceUpdate":
        self._require_some_change("service_name", "duration", "price")
        return self


class StaffUpdate(_StrictModel):
    """Fields left as None are NOT changed."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    working_hours: Optional[str] = None

    @field_validator("working_hours")
    @classmethod
    def _check_hours(cls, value: Optional[str]) -> Optional[str]:
        return None if value is None else _clean_working_hours(value)

    @model_validator(mode="after")
    def _has_changes(self) -> "StaffUpdate":
        self._require_some_change("name", "working_hours")
        return self


# ---------------------------------------------------------------------
# Appointments
# ---------------------------------------------------------------------
class AppointmentCreate(_StrictModel):
    customer_id: int = Field(gt=0)
    service_id: int = Field(gt=0)
    staff_id: int = Field(gt=0)
    appointment_date: str
    start_time: str
    end_time: Optional[str] = None  # None -> computed from service duration
    status: AppointmentStatus = "Confirmed"
    notes: str = Field(default="", max_length=500)

    _check_date = field_validator("appointment_date", mode="before")(normalize_date)
    _check_start = field_validator("start_time", mode="before")(normalize_time)
    _check_status = field_validator("status", mode="before")(_capitalise_choice)

    @field_validator("end_time", mode="before")
    @classmethod
    def _check_end(cls, value: Any) -> Optional[str]:
        return None if value is None else normalize_time(value)

    @model_validator(mode="after")
    def _end_after_start(self) -> "AppointmentCreate":
        if self.end_time is not None and self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time.")
        return self


class AppointmentUpdate(_StrictModel):
    """Fields left as None are NOT changed."""

    service_id: Optional[int] = Field(default=None, gt=0)
    staff_id: Optional[int] = Field(default=None, gt=0)
    appointment_date: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    status: Optional[AppointmentStatus] = None
    notes: Optional[str] = Field(default=None, max_length=500)  # "" clears the notes

    @field_validator("appointment_date", mode="before")
    @classmethod
    def _check_date(cls, value: Any) -> Optional[str]:
        return None if value is None else normalize_date(value)

    @field_validator("start_time", "end_time", mode="before")
    @classmethod
    def _check_times(cls, value: Any) -> Optional[str]:
        return None if value is None else normalize_time(value)

    _check_status = field_validator("status", mode="before")(_capitalise_choice)

    @model_validator(mode="after")
    def _has_changes(self) -> "AppointmentUpdate":
        self._require_some_change(
            "service_id", "staff_id", "appointment_date",
            "start_time", "end_time", "status", "notes",
        )
        return self


# ---------------------------------------------------------------------
# Preferences
# ---------------------------------------------------------------------
class PreferenceSave(_StrictModel):
    """Fields left as None keep their previously stored value."""

    preferred_staff: Optional[int] = Field(default=None, gt=0)
    preferred_time: Optional[TimePreference] = None

    _check_time = field_validator("preferred_time", mode="before")(_capitalise_choice)

    @model_validator(mode="after")
    def _has_changes(self) -> "PreferenceSave":
        self._require_some_change("preferred_staff", "preferred_time")
        return self

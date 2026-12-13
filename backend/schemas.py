"""Pydantic request and response models for the HTTP API."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from database.frontend_adapter import appointment_id_from_frontend


class AppointmentCreateRequest(BaseModel):
    """Accepts the assignment shape (ids) and the frontend shape (names)."""

    model_config = ConfigDict(extra="ignore")

    customer_id: Optional[int] = Field(default=None, gt=0)
    customer_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    service_id: Optional[int] = Field(default=None, gt=0)
    service: Optional[str] = None
    staff_id: Optional[int] = Field(default=None, gt=0)
    appointment_date: Optional[str] = None
    date: Optional[str] = None
    start_time: Optional[str] = None
    time: Optional[str] = None
    notes: str = ""

    @model_validator(mode="after")
    def _aliases(self) -> "AppointmentCreateRequest":
        if not self.appointment_date:
            self.appointment_date = self.date
        if not self.start_time:
            self.start_time = self.time
        if not self.appointment_date or not self.start_time:
            raise ValueError("date/appointment_date and time/start_time are required.")
        if self.service_id is None and not (self.service or "").strip():
            raise ValueError("service or service_id is required.")
        if self.customer_id is None and not (self.phone or "").strip() and not (self.customer_name or "").strip():
            raise ValueError("customer_id or customer_name and phone are required.")
        return self


class AppointmentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    service_id: Optional[int] = Field(default=None, gt=0)
    service: Optional[str] = None
    staff_id: Optional[int] = Field(default=None, gt=0)
    appointment_date: Optional[str] = None
    date: Optional[str] = None
    start_time: Optional[str] = None
    time: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = None

    @model_validator(mode="after")
    def _aliases(self) -> "AppointmentUpdateRequest":
        if self.appointment_date is None and self.date is not None:
            self.appointment_date = self.date
        if self.start_time is None and self.time is not None:
            self.start_time = self.time
        return self


class CancelRequest(BaseModel):
    reason: str = ""


class AppointmentOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    customer_name: str
    email: str = ""
    phone: str = ""
    service: str
    date: str
    time: str
    duration: int
    price: float
    status: str
    notes: str = ""
    created_at: str = ""


def parse_path_appointment_id(value: str) -> int:
    """Accept ``8`` or ``APT-1008``."""
    text = str(value).strip()
    if text.isdigit():
        number = int(text)
        if number <= 0:
            raise ValueError("appointment id must be a positive integer.")
        return number
    return appointment_id_from_frontend(text)

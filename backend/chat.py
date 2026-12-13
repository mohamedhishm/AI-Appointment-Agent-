"""Adapter between the conversational agent and the persisted booking services."""

from __future__ import annotations

import re
from typing import Optional

from agent.tools import ToolResult
from backend.config import Clock, SalonConfig
from backend.errors import NotFound, SlotUnavailable, ValidationFailed
from backend.presenters import to_public_appointment
from backend.repository import BookingRepository
from backend.services.availability import check_availability
from backend.services.booking import book_appointment, cancel_appointment, reschedule_appointment
from database.database import AppointmentConflictError, InvalidOperationError
from database.frontend_adapter import appointment_id_from_frontend, appointment_id_to_frontend


_AGENT_TO_DB_SERVICE = {
    "haircut": "Haircut",
    "hair_styling": "Hair Styling",
    "beard_trim": "Beard Trim",
    "facial": "Facial Treatment",
    "massage": "Massage",
    "consultation": "Consultation",
}
_DB_TO_AGENT_SERVICE = {value.lower(): key for key, value in _AGENT_TO_DB_SERVICE.items()}
_PHONE_SEPARATORS = re.compile(r"[\s\-().]")
_BOOKING_ID = re.compile(r"^BK-(\d+)$", re.IGNORECASE)


def _alternatives(day: str, times: list[str]) -> list[dict[str, str]]:
    return [{"date": day, "time": item} for item in times]


class DatabaseChatBackend:
    """Implements the agent tools using the same repository as the HTTP API."""

    def __init__(
        self,
        store: BookingRepository,
        *,
        customer_name: str,
        phone: str,
        email: str,
        salon: SalonConfig,
        clock: Clock,
    ) -> None:
        self.store = store
        self.customer_name = customer_name.strip()
        self.phone = _PHONE_SEPARATORS.sub("", phone or "")
        self.email = email.strip()
        self.salon = salon
        self.clock = clock

    def update_profile(self, *, customer_name: str, phone: str, email: str) -> None:
        self.customer_name = customer_name.strip()
        self.phone = _PHONE_SEPARATORS.sub("", phone or "")
        self.email = email.strip()

    def _service(self, name: str) -> Optional[dict]:
        requested = _AGENT_TO_DB_SERVICE.get(name.strip().lower(), name.strip())
        return self.store.find_service_by_name(requested)

    @staticmethod
    def _service_key(name: str) -> str:
        normalized = name.strip().lower()
        return _DB_TO_AGENT_SERVICE.get(normalized, re.sub(r"\W+", "_", normalized).strip("_"))

    def _customer(self) -> Optional[dict]:
        return self.store.get_customer_by_phone(self.phone) if self.phone else None

    @staticmethod
    def _booking_id(appointment_id: int) -> str:
        frontend_id = appointment_id_to_frontend(appointment_id)
        return "BK-" + frontend_id.removeprefix("APT-")

    @staticmethod
    def _appointment_id(booking_id: str) -> Optional[int]:
        match = _BOOKING_ID.fullmatch(booking_id.strip())
        if not match:
            return None
        try:
            return appointment_id_from_frontend("APT-" + match.group(1))
        except ValueError:
            return None

    def _booking(self, record: dict) -> dict:
        public = to_public_appointment(record, self.store)
        return {
            "booking_id": self._booking_id(record["appointment_id"]),
            "customer_id": str(record["customer_id"]),
            "service": self._service_key(public["service"]),
            "date": public["date"],
            "time": public["time"],
            "status": public["status"].lower(),
        }

    def get_services(self, service: Optional[str] = None) -> ToolResult:
        if service:
            record = self._service(service)
            if record is None:
                return ToolResult.fail("SERVICE_NOT_FOUND", f"Unknown service '{service}'")
            records = [record]
        else:
            records = self.store.get_services()
        return ToolResult.ok(
            services=[
                {
                    "name": self._service_key(item["service_name"]),
                    "duration_minutes": int(item["duration"]),
                    "price": float(item["price"]),
                    "currency": "EGP",
                }
                for item in records
            ]
        )

    def check_availability(self, service: str, date: str, time: Optional[str] = None) -> ToolResult:
        record = self._service(service)
        if record is None:
            return ToolResult.fail("SERVICE_NOT_FOUND", f"Unknown service '{service}'")
        try:
            result = check_availability(
                self.store,
                record["service_id"],
                None,
                date,
                time,
                salon=self.salon,
                clock=self.clock,
            )
        except (NotFound, ValidationFailed) as exc:
            return ToolResult.fail("INVALID_REQUEST", str(exc))
        return ToolResult.ok(
            available=result.available,
            service=service,
            date=date,
            time=time,
            slots=result.slots,
            alternatives=_alternatives(date, result.alternatives),
        )

    def book_appointment(self, customer_id: str, service: str, date: str, time: str) -> ToolResult:
        if len(self.customer_name) < 2 or not self.phone:
            return ToolResult.fail(
                "CUSTOMER_DETAILS_REQUIRED",
                "Save your name and phone number in Your details before booking.",
            )
        try:
            service_record = self._service(service)
            if service_record is None:
                return ToolResult.fail("SERVICE_NOT_FOUND", f"Unknown service '{service}'")
            record = book_appointment(
                self.store,
                service_id=service_record["service_id"],
                customer_name=self.customer_name,
                phone=self.phone,
                email=self.email or None,
                appointment_date=date,
                start_time=time,
                salon=self.salon,
                clock=self.clock,
            )
        except SlotUnavailable as exc:
            return ToolResult.fail(
                "SLOT_UNAVAILABLE",
                str(exc),
                alternatives=_alternatives(date, exc.alternatives),
            )
        except (NotFound, ValidationFailed, AppointmentConflictError) as exc:
            return ToolResult.fail("BOOKING_FAILED", str(exc))
        return ToolResult.ok(booking=self._booking(record))

    def get_customer_bookings(self, customer_id: str, status: str = "upcoming") -> ToolResult:
        customer = self._customer()
        if customer is None:
            return ToolResult.ok(bookings=[])
        records = self.store.get_customer_history(customer["customer_id"])
        now = self.clock()
        now_key = (now.date().isoformat(), now.strftime("%H:%M"))
        results = []
        for record in records:
            booking = self._booking(record)
            is_active = record["status"] in {"Confirmed", "Pending"}
            is_future = (booking["date"], booking["time"]) >= now_key
            if status == "upcoming" and not (is_active and is_future):
                continue
            if status == "past" and is_active and is_future:
                continue
            results.append(booking)
        results.sort(key=lambda item: (item["date"], item["time"]))
        return ToolResult.ok(bookings=results)

    def _owned_appointment(self, customer_id: str, booking_id: str) -> Optional[dict]:
        customer = self._customer()
        appointment_id = self._appointment_id(booking_id)
        if customer is None or appointment_id is None:
            return None
        record = self.store.get_appointment(appointment_id)
        if record is None or record["customer_id"] != customer["customer_id"]:
            return None
        return record

    def reschedule_appointment(
        self, customer_id: str, booking_id: str, new_date: str, new_time: str
    ) -> ToolResult:
        record = self._owned_appointment(customer_id, booking_id)
        if record is None:
            return ToolResult.fail("BOOKING_NOT_FOUND", f"No booking {booking_id}")
        previous = {"date": record["appointment_date"], "time": record["start_time"]}
        try:
            updated = reschedule_appointment(
                self.store,
                record["appointment_id"],
                appointment_date=new_date,
                start_time=new_time,
                salon=self.salon,
                clock=self.clock,
            )
        except SlotUnavailable as exc:
            return ToolResult.fail(
                "SLOT_UNAVAILABLE",
                str(exc),
                alternatives=_alternatives(new_date, exc.alternatives),
            )
        except (NotFound, ValidationFailed, AppointmentConflictError, InvalidOperationError) as exc:
            return ToolResult.fail("BOOKING_FAILED", str(exc))
        return ToolResult.ok(booking=self._booking(updated), previous=previous)

    def cancel_appointment(self, customer_id: str, booking_id: str) -> ToolResult:
        record = self._owned_appointment(customer_id, booking_id)
        if record is None:
            return ToolResult.fail("BOOKING_NOT_FOUND", f"No booking {booking_id}")
        if record["status"] != "Confirmed":
            return ToolResult.fail("NOT_CANCELLABLE", f"Booking {booking_id} is {record['status']}")
        try:
            cancelled = cancel_appointment(self.store, record["appointment_id"])
        except (NotFound, ValidationFailed, InvalidOperationError) as exc:
            return ToolResult.fail("NOT_CANCELLABLE", str(exc))
        return ToolResult.ok(booking=self._booking(cancelled))

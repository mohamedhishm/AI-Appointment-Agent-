"""Repository interface for booking logic.

Business rules talk to this protocol only. Swap ``InMemoryBookingRepository``
(tests / early development) for ``SqliteBookingRepository`` (Jody's database)
without rewriting availability or booking code.
"""

from __future__ import annotations

from datetime import datetime
from threading import Lock
from typing import Any, Optional, Protocol

from database import repositories as repo
from database.database import PathLike, RecordNotFoundError, initialize_database
from database.models import add_minutes, normalize_date, normalize_time

from backend.time_utils import ranges_overlap

Record = dict[str, Any]


class BookingRepository(Protocol):
    """Read/write surface the booking services need."""

    def get_service(self, service_id: int) -> Optional[Record]: ...
    def get_services(self) -> list[Record]: ...
    def find_service_by_name(self, name: str) -> Optional[Record]: ...
    def get_staff_member(self, staff_id: int) -> Optional[Record]: ...
    def get_staff(self) -> list[Record]: ...
    def get_customer(self, customer_id: int) -> Optional[Record]: ...
    def get_customer_by_phone(self, phone: str) -> Optional[Record]: ...
    def add_customer(self, name: str, phone: str, email: Optional[str] = None) -> Record: ...
    def get_appointment(self, appointment_id: int) -> Optional[Record]: ...
    def get_appointments(
        self,
        customer_id: Optional[int] = None,
        staff_id: Optional[int] = None,
        appointment_date: Optional[str] = None,
        status: Optional[str] = None,
    ) -> list[Record]: ...
    def get_customer_history(
        self, customer_id: int, include_cancelled: bool = True
    ) -> list[Record]: ...
    def create_appointment(
        self,
        customer_id: int,
        service_id: int,
        staff_id: int,
        appointment_date: str,
        start_time: str,
        notes: str = "",
        status: str = "Confirmed",
    ) -> Record: ...
    def update_appointment(self, appointment_id: int, **changes: Any) -> Record: ...
    def cancel_appointment(self, appointment_id: int) -> Record: ...


class SqliteBookingRepository:
    """Adapter over ``database.repositories``. One instance per database file."""

    def __init__(self, db_path: Optional[PathLike] = None) -> None:
        self.db_path = db_path
        initialize_database(db_path)

    def get_service(self, service_id: int) -> Optional[Record]:
        return repo.get_service(service_id, db_path=self.db_path)

    def get_services(self) -> list[Record]:
        return repo.get_services(db_path=self.db_path)

    def find_service_by_name(self, name: str) -> Optional[Record]:
        wanted = str(name or "").strip().lower()
        for service in self.get_services():
            if service["service_name"].lower() == wanted:
                return service
        return None

    def get_staff_member(self, staff_id: int) -> Optional[Record]:
        return repo.get_staff_member(staff_id, db_path=self.db_path)

    def get_staff(self) -> list[Record]:
        return repo.get_staff(db_path=self.db_path)

    def get_customer(self, customer_id: int) -> Optional[Record]:
        return repo.get_customer(customer_id, db_path=self.db_path)

    def get_customer_by_phone(self, phone: str) -> Optional[Record]:
        return repo.get_customer_by_phone(phone, db_path=self.db_path)

    def add_customer(self, name: str, phone: str, email: Optional[str] = None) -> Record:
        return repo.add_customer(name, phone, email, db_path=self.db_path)

    def get_appointment(self, appointment_id: int) -> Optional[Record]:
        return repo.get_appointment(appointment_id, db_path=self.db_path)

    def get_appointments(
        self,
        customer_id: Optional[int] = None,
        staff_id: Optional[int] = None,
        appointment_date: Optional[str] = None,
        status: Optional[str] = None,
    ) -> list[Record]:
        return repo.get_appointments(
            customer_id=customer_id,
            staff_id=staff_id,
            appointment_date=appointment_date,
            status=status,
            db_path=self.db_path,
        )

    def get_customer_history(
        self, customer_id: int, include_cancelled: bool = True
    ) -> list[Record]:
        return repo.get_customer_history(
            customer_id, include_cancelled=include_cancelled, db_path=self.db_path
        )

    def create_appointment(
        self,
        customer_id: int,
        service_id: int,
        staff_id: int,
        appointment_date: str,
        start_time: str,
        notes: str = "",
        status: str = "Confirmed",
    ) -> Record:
        return repo.create_appointment(
            customer_id,
            service_id,
            staff_id,
            appointment_date,
            start_time,
            notes=notes,
            status=status,
            db_path=self.db_path,
        )

    def update_appointment(self, appointment_id: int, **changes: Any) -> Record:
        return repo.update_appointment(appointment_id, db_path=self.db_path, **changes)

    def cancel_appointment(self, appointment_id: int) -> Record:
        return repo.cancel_appointment(appointment_id, db_path=self.db_path)


class InMemoryBookingRepository:
    """Mock store with the same record shapes as the SQLite repositories.

    Use this until a real database is wired, and in unit tests that should
    not touch a file. Writes are locked so two threads cannot book the same
    slot in the same process.
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self.customers: dict[int, Record] = {}
        self.services: dict[int, Record] = {}
        self.staff: dict[int, Record] = {}
        self.appointments: dict[int, Record] = {}
        self._ids = {"customer": 0, "service": 0, "staff": 0, "appointment": 0}

    def _next(self, kind: str) -> int:
        self._ids[kind] += 1
        return self._ids[kind]

    def seed_service(self, service_name: str, duration: int, price: float) -> Record:
        record = {
            "service_id": self._next("service"),
            "service_name": service_name,
            "duration": duration,
            "price": float(price),
        }
        self.services[record["service_id"]] = record
        return dict(record)

    def seed_staff(self, name: str, working_hours: str) -> Record:
        record = {"staff_id": self._next("staff"), "name": name, "working_hours": working_hours}
        self.staff[record["staff_id"]] = record
        return dict(record)

    def seed_customer(self, name: str, phone: str, email: Optional[str] = None) -> Record:
        return self.add_customer(name, phone, email)

    def get_service(self, service_id: int) -> Optional[Record]:
        record = self.services.get(service_id)
        return dict(record) if record else None

    def get_services(self) -> list[Record]:
        return [dict(item) for item in self.services.values()]

    def find_service_by_name(self, name: str) -> Optional[Record]:
        wanted = str(name or "").strip().lower()
        for service in self.services.values():
            if service["service_name"].lower() == wanted:
                return dict(service)
        return None

    def get_staff_member(self, staff_id: int) -> Optional[Record]:
        record = self.staff.get(staff_id)
        return dict(record) if record else None

    def get_staff(self) -> list[Record]:
        return [dict(item) for item in self.staff.values()]

    def get_customer(self, customer_id: int) -> Optional[Record]:
        record = self.customers.get(customer_id)
        return dict(record) if record else None

    def get_customer_by_phone(self, phone: str) -> Optional[Record]:
        digits = phone.replace(" ", "").replace("-", "")
        for customer in self.customers.values():
            if customer["phone"].replace(" ", "") == digits:
                return dict(customer)
        return None

    def add_customer(self, name: str, phone: str, email: Optional[str] = None) -> Record:
        with self._lock:
            record = {
                "customer_id": self._next("customer"),
                "name": name.strip(),
                "phone": phone.replace(" ", "").replace("-", ""),
                "email": (email or "").strip().lower() or None,
            }
            self.customers[record["customer_id"]] = record
            return dict(record)

    def get_appointment(self, appointment_id: int) -> Optional[Record]:
        record = self.appointments.get(appointment_id)
        return dict(record) if record else None

    def get_appointments(
        self,
        customer_id: Optional[int] = None,
        staff_id: Optional[int] = None,
        appointment_date: Optional[str] = None,
        status: Optional[str] = None,
    ) -> list[Record]:
        day = normalize_date(appointment_date) if appointment_date else None
        results: list[Record] = []
        for record in self.appointments.values():
            if customer_id is not None and record["customer_id"] != customer_id:
                continue
            if staff_id is not None and record["staff_id"] != staff_id:
                continue
            if day is not None and record["appointment_date"] != day:
                continue
            if status is not None and record["status"] != status:
                continue
            results.append(dict(record))
        results.sort(key=lambda item: (item["appointment_date"], item["start_time"], item["appointment_id"]))
        return results

    def get_customer_history(
        self, customer_id: int, include_cancelled: bool = True
    ) -> list[Record]:
        if customer_id not in self.customers:
            raise RecordNotFoundError(f"No customer found with id {customer_id}.")
        items = self.get_appointments(customer_id=customer_id)
        if not include_cancelled:
            items = [item for item in items if item["status"] != "Cancelled"]
        items.sort(
            key=lambda item: (item["appointment_date"], item["start_time"], item["appointment_id"]),
            reverse=True,
        )
        return items

    def _hydrate(self, record: Record) -> Record:
        customer = self.customers[record["customer_id"]]
        service = self.services[record["service_id"]]
        staff = self.staff[record["staff_id"]]
        return {
            **record,
            "customer_name": customer["name"],
            "service_name": service["service_name"],
            "staff_name": staff["name"],
        }

    def create_appointment(
        self,
        customer_id: int,
        service_id: int,
        staff_id: int,
        appointment_date: str,
        start_time: str,
        notes: str = "",
        status: str = "Confirmed",
    ) -> Record:
        with self._lock:
            if customer_id not in self.customers:
                raise RecordNotFoundError(f"No customer found with id {customer_id}.")
            if service_id not in self.services:
                raise RecordNotFoundError(f"No service found with id {service_id}.")
            if staff_id not in self.staff:
                raise RecordNotFoundError(f"No staff found with id {staff_id}.")
            day = normalize_date(appointment_date)
            start = normalize_time(start_time)
            end = add_minutes(start, self.services[service_id]["duration"])
            if status != "Cancelled":
                for existing in self.appointments.values():
                    if existing["staff_id"] != staff_id or existing["appointment_date"] != day:
                        continue
                    if existing["status"] == "Cancelled":
                        continue
                    if ranges_overlap(start, end, existing["start_time"], existing["end_time"]):
                        from database.database import AppointmentConflictError

                        raise AppointmentConflictError(
                            f"Staff {staff_id} already has appointment "
                            f"{existing['appointment_id']} on {day} from "
                            f"{existing['start_time']} to {existing['end_time']}."
                        )
            appointment_id = self._next("appointment")
            record = {
                "appointment_id": appointment_id,
                "customer_id": customer_id,
                "service_id": service_id,
                "staff_id": staff_id,
                "appointment_date": day,
                "start_time": start,
                "end_time": end,
                "status": status,
                "notes": notes,
                "created_at": datetime.now().isoformat(timespec="minutes"),
            }
            self.appointments[appointment_id] = record
            return self._hydrate(record)

    def update_appointment(self, appointment_id: int, **changes: Any) -> Record:
        with self._lock:
            current = self.appointments.get(appointment_id)
            if current is None:
                raise RecordNotFoundError(f"No appointment found with id {appointment_id}.")
            from database.database import InvalidOperationError

            if current["status"] == "Cancelled":
                raise InvalidOperationError(
                    "A cancelled appointment cannot be modified; create a new one."
                )
            merged = dict(current)
            for key in (
                "service_id",
                "staff_id",
                "appointment_date",
                "start_time",
                "end_time",
                "status",
                "notes",
            ):
                if key in changes and changes[key] is not None:
                    merged[key] = changes[key]
            if "appointment_date" in changes and changes["appointment_date"] is not None:
                merged["appointment_date"] = normalize_date(merged["appointment_date"])
            if "start_time" in changes and changes["start_time"] is not None:
                merged["start_time"] = normalize_time(merged["start_time"])
            if "end_time" not in changes or changes.get("end_time") is None:
                if "start_time" in changes or "service_id" in changes:
                    duration = self.services[merged["service_id"]]["duration"]
                    merged["end_time"] = add_minutes(merged["start_time"], duration)
            if merged["status"] != "Cancelled":
                from database.database import AppointmentConflictError

                for existing in self.appointments.values():
                    if existing["appointment_id"] == appointment_id:
                        continue
                    if existing["staff_id"] != merged["staff_id"]:
                        continue
                    if existing["appointment_date"] != merged["appointment_date"]:
                        continue
                    if existing["status"] == "Cancelled":
                        continue
                    if ranges_overlap(
                        merged["start_time"],
                        merged["end_time"],
                        existing["start_time"],
                        existing["end_time"],
                    ):
                        raise AppointmentConflictError(
                            f"Staff {merged['staff_id']} already has appointment "
                            f"{existing['appointment_id']}."
                        )
            self.appointments[appointment_id] = merged
            return self._hydrate(merged)

    def cancel_appointment(self, appointment_id: int) -> Record:
        with self._lock:
            current = self.appointments.get(appointment_id)
            if current is None:
                raise RecordNotFoundError(f"No appointment found with id {appointment_id}.")
            from database.database import InvalidOperationError

            if current["status"] == "Completed":
                raise InvalidOperationError("A completed appointment cannot be cancelled.")
            current["status"] = "Cancelled"
            return self._hydrate(current)

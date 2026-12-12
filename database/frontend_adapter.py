"""Translate between database records and the frontend's appointment object.

The frontend (``frontend/api_client.py``, README "Appointment object") works
with ONE flat appointment dict:

    {"id": "APT-1008", "customer_name", "email", "phone", "service", "date",
     "time", "duration", "price", "status", "notes", "created_at"}

The database stores the same booking normalised over five tables and returns
records such as ``{"appointment_id": 8, "customer_id", "service_id", ...}``.
This module converts between the two. It is OPTIONAL glue for the backend
developer: the repository functions in ``repositories.py`` keep their own
formats and are not changed by it. It contains no HTTP code and no
business rules beyond picking a staff member for a booking.

ID mapping (deterministic, reversible):  database id n  <->  "APT-{1000 + n}"
so the first database appointment is APT-1001, like the frontend sample data.

Errors are the database exceptions from ``database.database`` (for example
``AppointmentConflictError`` -> HTTP 409, ``RecordNotFoundError`` -> 404,
``ValueError`` -> 400), so the backend decides how to report them.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from database import repositories as repo
from database.database import AppointmentConflictError, PathLike, RecordNotFoundError
from database.models import add_minutes, normalize_time

Record = Dict[str, Any]

ID_PREFIX = "APT-"
ID_OFFSET = 1000


# =====================================================================
# Small converters
# =====================================================================
def appointment_id_to_frontend(appointment_id: int) -> str:
    """8 -> 'APT-1008'."""
    return f"{ID_PREFIX}{ID_OFFSET + int(appointment_id)}"


def appointment_id_from_frontend(frontend_id: str) -> int:
    """'APT-1008' (any case, spaces allowed) -> 8. Raises ValueError if invalid."""
    match = re.fullmatch(rf"{ID_PREFIX}(\d+)", str(frontend_id).strip(), re.IGNORECASE)
    if not match or int(match.group(1)) <= ID_OFFSET:
        raise ValueError(f"'{frontend_id}' is not a valid appointment id (expected APT-{ID_OFFSET + 1} or higher).")
    return int(match.group(1)) - ID_OFFSET


def format_phone_for_frontend(phone: str) -> str:
    """'+201002345678' -> '+20 100 234 5678' (the frontend's display style).

    Numbers that do not look Egyptian are returned unchanged.
    """
    match = re.fullmatch(r"\+20(\d{3})(\d{3})(\d{4})", phone or "")
    return f"+20 {match.group(1)} {match.group(2)} {match.group(3)}" if match else (phone or "")


def _minutes(hhmm: str) -> int:
    hour, minute = hhmm.split(":")
    return int(hour) * 60 + int(minute)


# =====================================================================
# Database record -> frontend appointment
# =====================================================================
def to_frontend_appointments(
    records: List[Record], *, db_path: Optional[PathLike] = None
) -> List[Record]:
    """Convert appointment records (from repositories) to frontend dicts.

    Customers and services are loaded once for the whole list.
    """
    if not records:
        return []
    customers = {c["customer_id"]: c for c in repo.get_customers(db_path=db_path)}
    services = {s["service_id"]: s for s in repo.get_services(db_path=db_path)}
    result: List[Record] = []
    for rec in records:
        customer = customers.get(rec["customer_id"], {})
        service = services.get(rec["service_id"], {})
        result.append(
            {
                "id": appointment_id_to_frontend(rec["appointment_id"]),
                "customer_name": rec["customer_name"],
                "email": customer.get("email") or "",
                "phone": format_phone_for_frontend(customer.get("phone", "")),
                "service": rec["service_name"],
                "date": rec["appointment_date"],
                "time": rec["start_time"],
                "duration": _minutes(rec["end_time"]) - _minutes(rec["start_time"]),
                "price": float(service.get("price", 0.0)),
                "status": rec["status"],
                "notes": rec.get("notes", ""),
                "created_at": rec.get("created_at", ""),
            }
        )
    return result


def to_frontend_appointment(record: Record, *, db_path: Optional[PathLike] = None) -> Record:
    """Convert ONE appointment record to the frontend format."""
    return to_frontend_appointments([record], db_path=db_path)[0]


# =====================================================================
# Reads (same filters as frontend api_client.get_appointments)
# =====================================================================
def get_frontend_appointments(
    status: Optional[str] = None,
    service: Optional[str] = None,
    date_value: Optional[Any] = None,
    *,
    db_path: Optional[PathLike] = None,
) -> List[Record]:
    """Appointments in frontend format, sorted by date and time (oldest first).

    ``status`` / ``service`` of None or 'All' mean no filter.
    """
    status = None if status in (None, "", "All") else status
    records = repo.get_appointments(status=status, appointment_date=date_value or None, db_path=db_path)
    if service not in (None, "", "All"):
        records = [r for r in records if r["service_name"] == service]
    return to_frontend_appointments(records, db_path=db_path)


def get_frontend_appointment(
    frontend_id: str, *, db_path: Optional[PathLike] = None
) -> Optional[Record]:
    """One appointment in frontend format, or None if it does not exist."""
    record = repo.get_appointment(appointment_id_from_frontend(frontend_id), db_path=db_path)
    return None if record is None else to_frontend_appointment(record, db_path=db_path)


# =====================================================================
# Writes
# =====================================================================
def _service_by_name(name: str, db_path: Optional[PathLike]) -> Record:
    wanted = str(name or "").strip().lower()
    for service in repo.get_services(db_path=db_path):
        if service["service_name"].lower() == wanted:
            return service
    raise RecordNotFoundError(f"No service named '{name}'.")


def _works_at(staff: Record, start: str, end: str) -> bool:
    """True if the staff member's working_hours cover start..end."""
    first, last = staff["working_hours"].split("-")
    return _minutes(first) <= _minutes(start) and _minutes(end) <= _minutes(last)


def _staff_candidates(customer_id: int, db_path: Optional[PathLike]) -> List[Record]:
    """All staff, the customer's preferred staff member first (persistent memory)."""
    staff = repo.get_staff(db_path=db_path)
    prefs = repo.get_customer_preferences(customer_id, db_path=db_path)
    preferred = prefs["preferred_staff"] if prefs else None
    return sorted(staff, key=lambda s: (s["staff_id"] != preferred, s["staff_id"]))


def create_frontend_appointment(
    payload: Record, *, staff_id: Optional[int] = None, db_path: Optional[PathLike] = None
) -> Record:
    """Create a booking from the frontend's create payload.

    payload keys: customer_name, phone, email (optional), service, date, time,
    notes (optional) - exactly what ``api_client.create_appointment`` sends.

    * The customer is found by phone, or created if new.
    * The service is found by name (case-insensitive).
    * ``staff_id`` given -> that staff member is used.
      Otherwise the customer's preferred staff member is tried first, then the
      others; only staff whose working hours cover the slot and who have no
      overlapping appointment are considered.
    Raises: ValueError (bad input), RecordNotFoundError (unknown service or
    staff), AppointmentConflictError (nobody is free -> backend returns 409).
    """
    service = _service_by_name(payload.get("service", ""), db_path)
    start = normalize_time(payload.get("time"))
    end = add_minutes(start, service["duration"])

    phone = str(payload.get("phone") or "")
    customer = repo.get_customer_by_phone(phone, db_path=db_path)
    if customer is None:
        customer = repo.add_customer(
            str(payload.get("customer_name") or ""), phone,
            str(payload.get("email") or "") or None, db_path=db_path,
        )

    if staff_id is not None:
        candidates = [repo.get_staff_member(staff_id, db_path=db_path)]
        if candidates[0] is None:
            raise RecordNotFoundError(f"No staff found with id {staff_id}.")
    else:
        candidates = [
            s for s in _staff_candidates(customer["customer_id"], db_path)
            if _works_at(s, start, end)
        ]

    last_conflict: Optional[AppointmentConflictError] = None
    for member in candidates:
        try:
            record = repo.create_appointment(
                customer["customer_id"], service["service_id"], member["staff_id"],
                payload.get("date"), start, notes=str(payload.get("notes") or ""),
                db_path=db_path,
            )
        except AppointmentConflictError as exc:
            last_conflict = exc
            continue
        return to_frontend_appointment(record, db_path=db_path)
    raise last_conflict or AppointmentConflictError(
        "No staff member is available at that date and time."
    )


def update_frontend_appointment(
    frontend_id: str, changes: Record, *, db_path: Optional[PathLike] = None
) -> Record:
    """Apply frontend-style changes (service, date, time, notes, status, ...).

    ``customer_name`` / ``email`` / ``phone`` are applied to the appointment's
    customer record. Keys that are None or empty are ignored.
    Raises: RecordNotFoundError, AppointmentConflictError,
    InvalidOperationError (cancelled appointment), ValueError.
    """
    appointment_id = appointment_id_from_frontend(frontend_id)
    current = repo.get_appointment(appointment_id, db_path=db_path)
    if current is None:
        raise RecordNotFoundError(f"No appointment found with id {frontend_id}.")

    # None and "" mean "not provided", except notes: "" clears the notes.
    changes = {
        key: value for key, value in changes.items()
        if value is not None and (value != "" or key == "notes")
    }
    appointment_changes: Record = {}
    if "service" in changes:
        appointment_changes["service_id"] = _service_by_name(changes["service"], db_path)["service_id"]
    for source, target in (("date", "appointment_date"), ("time", "start_time"),
                           ("notes", "notes"), ("status", "status"), ("staff_id", "staff_id")):
        if source in changes:
            appointment_changes[target] = changes[source]
    if appointment_changes:  # appointment first: a conflict must not change the customer
        repo.update_appointment(appointment_id, db_path=db_path, **appointment_changes)

    customer_changes = {
        target: changes[source]
        for source, target in (("customer_name", "name"), ("phone", "phone"), ("email", "email"))
        if source in changes
    }
    if customer_changes:
        repo.update_customer(current["customer_id"], db_path=db_path, **customer_changes)

    return get_frontend_appointment(frontend_id, db_path=db_path)  # type: ignore[return-value]


def cancel_frontend_appointment(
    frontend_id: str, reason: str = "", *, db_path: Optional[PathLike] = None
) -> Record:
    """Cancel an appointment (kept for history) and return it in frontend format.

    ``reason`` is accepted for compatibility with ``api_client.cancel_appointment``
    but is NOT stored: the schema has no column for it (see the integration notes).
    """
    record = repo.cancel_appointment(appointment_id_from_frontend(frontend_id), db_path=db_path)
    return to_frontend_appointment(record, db_path=db_path)

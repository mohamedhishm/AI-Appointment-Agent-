"""Repository functions: every database read/write used by other modules.

Conventions (same for every function)
-------------------------------------
* Every function accepts an optional keyword-only ``db_path`` (default: the
  production database, see database.py). Tests pass a temporary file.
* Records are returned as plain ``dict`` objects (lists of dicts for lists).
* ``get_*`` functions return ``None`` / ``[]`` when nothing is found.
  ``update_*``, ``cancel_*``, ``create_*`` raise ``RecordNotFoundError`` when
  a referenced record does not exist.
* Bad input raises ``ValueError`` (pydantic's ValidationError is a subclass).
* Database problems raise subclasses of ``DatabaseError`` (never sqlite3).
* All SQL uses ``?`` placeholders (parameterised) - values are never pasted
  into SQL strings, which prevents SQL injection.
* Successful writes are committed automatically; failed writes are rolled
  back, so the database is never left half-changed.

Date format 'YYYY-MM-DD', time format 'HH:MM', duration in minutes.
Statuses (same as the frontend): Confirmed, Pending, Completed, Cancelled.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from typing import Any, Dict, List, Optional

from database.database import (
    AppointmentConflictError,
    InvalidOperationError,
    PathLike,
    RecordNotFoundError,
    connect,
    transaction,
)
from database.models import (
    AppointmentCreate,
    AppointmentUpdate,
    CustomerCreate,
    CustomerUpdate,
    PreferenceSave,
    ServiceCreate,
    ServiceUpdate,
    StaffCreate,
    StaffUpdate,
    add_minutes,
    normalize_date,
    time_of_day_bucket,
)

Record = Dict[str, Any]

# Fixed lookup table (NOT user input) used by _require_record.
_LOOKUP = {
    "customer": ("Customers", "customer_id"),
    "service": ("Services", "service_id"),
    "staff": ("Staff", "staff_id"),
}

# One SELECT shared by every appointment query. JOINs add readable names so
# the AI agent does not need extra queries to say "Haircut with Layla".
_APPOINTMENT_SELECT = """
    SELECT a.appointment_id, a.customer_id, c.name AS customer_name,
           a.service_id, s.service_name, a.staff_id, st.name AS staff_name,
           a.appointment_date, a.start_time, a.end_time, a.status,
           a.notes, a.created_at
    FROM Appointments AS a
    JOIN Customers AS c  ON c.customer_id = a.customer_id
    JOIN Services  AS s  ON s.service_id  = a.service_id
    JOIN Staff     AS st ON st.staff_id   = a.staff_id
"""


# =====================================================================
# Private helpers
# =====================================================================
def _check_id(value: Any, name: str) -> int:
    """Make sure an id is a positive integer (bool is rejected on purpose)."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer.")
    return value


def _find_record(conn: sqlite3.Connection, kind: str, record_id: int) -> Optional[Record]:
    table, id_column = _LOOKUP[kind]
    row = conn.execute(
        f"SELECT * FROM {table} WHERE {id_column} = ?", (record_id,)
    ).fetchone()
    return dict(row) if row else None


def _require_record(conn: sqlite3.Connection, kind: str, record_id: int) -> Record:
    record = _find_record(conn, kind, record_id)
    if record is None:
        raise RecordNotFoundError(f"No {kind} found with id {record_id}.")
    return record


_USAGE_COLUMN = {"customer": "customer_id", "service": "service_id", "staff": "staff_id"}


def _refuse_if_in_use(conn: sqlite3.Connection, kind: str, record_id: int) -> None:
    """Raise InvalidOperationError if appointments still reference the record."""
    column = _USAGE_COLUMN[kind]  # fixed lookup, never user input
    used = conn.execute(
        f"SELECT COUNT(*) FROM Appointments WHERE {column} = ?", (record_id,)
    ).fetchone()[0]
    if used:
        raise InvalidOperationError(
            f"This {kind} is used by {used} appointment(s) and cannot be deleted. "
            "Cancel or reassign those appointments first."
        )


def _find_appointment(conn: sqlite3.Connection, appointment_id: int) -> Optional[Record]:
    row = conn.execute(
        _APPOINTMENT_SELECT + " WHERE a.appointment_id = ?", (appointment_id,)
    ).fetchone()
    return dict(row) if row else None


def _assert_no_overlap(
    conn: sqlite3.Connection,
    staff_id: int,
    appointment_date: str,
    start_time: str,
    end_time: str,
    ignore_appointment_id: Optional[int] = None,
) -> None:
    """Raise AppointmentConflictError if the staff member is already busy.

    Two time ranges overlap when each one starts before the other ends.
    Cancelled appointments do not block a slot.
    """
    row = conn.execute(
        """
        SELECT appointment_id, start_time, end_time FROM Appointments
        WHERE staff_id = ? AND appointment_date = ? AND status <> 'Cancelled'
          AND start_time < ? AND end_time > ?
          AND (? IS NULL OR appointment_id <> ?)
        LIMIT 1
        """,
        (staff_id, appointment_date, end_time, start_time,
         ignore_appointment_id, ignore_appointment_id),
    ).fetchone()
    if row is not None:
        raise AppointmentConflictError(
            f"Staff {staff_id} already has appointment {row['appointment_id']} "
            f"on {appointment_date} from {row['start_time']} to {row['end_time']}."
        )


def _query_appointments(
    conn: sqlite3.Connection,
    customer_id: Optional[int] = None,
    staff_id: Optional[int] = None,
    appointment_date: Optional[Any] = None,
    status: Optional[str] = None,
    exclude_cancelled: bool = False,
    newest_first: bool = False,
) -> List[Record]:
    """Build a parameterised WHERE clause from the filters that are not None."""
    conditions: List[str] = []
    params: List[Any] = []
    if customer_id is not None:
        conditions.append("a.customer_id = ?")
        params.append(_check_id(customer_id, "customer_id"))
    if staff_id is not None:
        conditions.append("a.staff_id = ?")
        params.append(_check_id(staff_id, "staff_id"))
    if appointment_date is not None:
        conditions.append("a.appointment_date = ?")
        params.append(normalize_date(appointment_date))
    if status is not None:
        clean_status = str(status).strip().capitalize()
        # Validate with the same rules as create/update.
        AppointmentUpdate(status=clean_status)  # raises ValueError if invalid
        conditions.append("a.status = ?")
        params.append(clean_status)
    if exclude_cancelled:
        conditions.append("a.status <> 'Cancelled'")

    sql = _APPOINTMENT_SELECT
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    direction = "DESC" if newest_first else "ASC"
    sql += (
        f" ORDER BY a.appointment_date {direction}, a.start_time {direction},"
        f" a.appointment_id {direction}"
    )
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


# =====================================================================
# Customers
# =====================================================================
def add_customer(
    name: str, phone: str, email: Optional[str] = None, *, db_path: Optional[PathLike] = None
) -> Record:
    """Create a customer.

    Returns: {"customer_id", "name", "phone", "email"} (phone is normalised).
    Raises: ValueError (bad input), DuplicateRecordError (phone/email in use).
    """
    data = CustomerCreate(name=name, phone=phone, email=email)
    with transaction(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO Customers (name, phone, email) VALUES (?, ?, ?)",
            (data.name, data.phone, data.email),
        )
        return _require_record(conn, "customer", cursor.lastrowid)


def get_customer(customer_id: int, *, db_path: Optional[PathLike] = None) -> Optional[Record]:
    """Return the customer dict, or None if the id does not exist."""
    _check_id(customer_id, "customer_id")
    with connect(db_path) as conn:
        return _find_record(conn, "customer", customer_id)


def get_customer_by_phone(phone: str, *, db_path: Optional[PathLike] = None) -> Optional[Record]:
    """Helper: find a customer by phone number (any common format). None if absent.

    Handy for the AI agent, which usually knows a phone number, not an id.
    """
    normalised = CustomerCreate(name="x", phone=phone).phone
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM Customers WHERE phone = ?", (normalised,)
        ).fetchone()
        return dict(row) if row else None


def get_customers(*, db_path: Optional[PathLike] = None) -> List[Record]:
    """Helper: return all customers (list of customer dicts, ordered by customer_id)."""
    with connect(db_path) as conn:
        rows = conn.execute("SELECT * FROM Customers ORDER BY customer_id").fetchall()
        return [dict(row) for row in rows]


def update_customer(
    customer_id: int,
    name: Optional[str] = None,
    phone: Optional[str] = None,
    email: Optional[str] = None,
    *,
    db_path: Optional[PathLike] = None,
) -> Record:
    """Change the given fields (None = keep the current value).

    Returns: the updated customer dict.
    Raises: ValueError, RecordNotFoundError, DuplicateRecordError.
    Note: an existing email cannot be cleared with this function.
    """
    _check_id(customer_id, "customer_id")
    changes = CustomerUpdate(name=name, phone=phone, email=email)
    updates = {k: v for k, v in changes.model_dump().items() if v is not None}
    with transaction(db_path) as conn:
        _require_record(conn, "customer", customer_id)
        # Column names come from the model's fixed field names, never from users.
        assignments = ", ".join(f"{column} = ?" for column in updates)
        conn.execute(
            f"UPDATE Customers SET {assignments} WHERE customer_id = ?",
            (*updates.values(), customer_id),
        )
        return _require_record(conn, "customer", customer_id)


def delete_customer(customer_id: int, *, db_path: Optional[PathLike] = None) -> Record:
    """Delete a customer who has NO appointments (preferences are deleted too).

    Customers with booking history cannot be deleted, so history is never
    orphaned. Returns the deleted customer dict.
    Raises: RecordNotFoundError, InvalidOperationError (has appointments).
    """
    _check_id(customer_id, "customer_id")
    with transaction(db_path) as conn:
        record = _require_record(conn, "customer", customer_id)
        _refuse_if_in_use(conn, "customer", customer_id)
        conn.execute("DELETE FROM Customers WHERE customer_id = ?", (customer_id,))
        return record


# =====================================================================
# Services and staff
# =====================================================================
def add_service(
    service_name: str, duration: int, price: float, *, db_path: Optional[PathLike] = None
) -> Record:
    """Create a service (duration in minutes).

    Returns: {"service_id", "service_name", "duration", "price"}.
    Raises: ValueError, DuplicateRecordError (name already exists).
    """
    data = ServiceCreate(service_name=service_name, duration=duration, price=price)
    with transaction(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO Services (service_name, duration, price) VALUES (?, ?, ?)",
            (data.service_name, data.duration, data.price),
        )
        return _require_record(conn, "service", cursor.lastrowid)


def get_services(*, db_path: Optional[PathLike] = None) -> List[Record]:
    """Return all services (list of service dicts, ordered by service_id)."""
    with connect(db_path) as conn:
        rows = conn.execute("SELECT * FROM Services ORDER BY service_id").fetchall()
        return [dict(row) for row in rows]


def get_service(service_id: int, *, db_path: Optional[PathLike] = None) -> Optional[Record]:
    """Helper: return one service dict or None."""
    _check_id(service_id, "service_id")
    with connect(db_path) as conn:
        return _find_record(conn, "service", service_id)


def add_staff(
    name: str, working_hours: str, *, db_path: Optional[PathLike] = None
) -> Record:
    """Helper: create a staff member. working_hours like '09:00-17:00'.

    Returns: {"staff_id", "name", "working_hours"}.
    """
    data = StaffCreate(name=name, working_hours=working_hours)
    with transaction(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO Staff (name, working_hours) VALUES (?, ?)",
            (data.name, data.working_hours),
        )
        return _require_record(conn, "staff", cursor.lastrowid)


def get_staff(*, db_path: Optional[PathLike] = None) -> List[Record]:
    """Helper: return all staff members (list of dicts, ordered by staff_id)."""
    with connect(db_path) as conn:
        rows = conn.execute("SELECT * FROM Staff ORDER BY staff_id").fetchall()
        return [dict(row) for row in rows]


def get_staff_member(staff_id: int, *, db_path: Optional[PathLike] = None) -> Optional[Record]:
    """Helper: return one staff dict or None."""
    _check_id(staff_id, "staff_id")
    with connect(db_path) as conn:
        return _find_record(conn, "staff", staff_id)


def update_service(
    service_id: int,
    service_name: Optional[str] = None,
    duration: Optional[int] = None,
    price: Optional[float] = None,
    *,
    db_path: Optional[PathLike] = None,
) -> Record:
    """Change the given fields (None = keep). Returns the updated service dict.

    Existing appointments keep their stored end_time; only new bookings use
    the new duration.
    Raises: ValueError, RecordNotFoundError, DuplicateRecordError.
    """
    _check_id(service_id, "service_id")
    changes = ServiceUpdate(service_name=service_name, duration=duration, price=price)
    updates = {k: v for k, v in changes.model_dump().items() if v is not None}
    with transaction(db_path) as conn:
        _require_record(conn, "service", service_id)
        assignments = ", ".join(f"{column} = ?" for column in updates)  # fixed field names
        conn.execute(
            f"UPDATE Services SET {assignments} WHERE service_id = ?",
            (*updates.values(), service_id),
        )
        return _require_record(conn, "service", service_id)


def delete_service(service_id: int, *, db_path: Optional[PathLike] = None) -> Record:
    """Delete a service that no appointment uses. Returns the deleted service dict.

    Raises: RecordNotFoundError, InvalidOperationError (used by appointments).
    """
    _check_id(service_id, "service_id")
    with transaction(db_path) as conn:
        record = _require_record(conn, "service", service_id)
        _refuse_if_in_use(conn, "service", service_id)
        conn.execute("DELETE FROM Services WHERE service_id = ?", (service_id,))
        return record


def update_staff(
    staff_id: int,
    name: Optional[str] = None,
    working_hours: Optional[str] = None,
    *,
    db_path: Optional[PathLike] = None,
) -> Record:
    """Change the given fields (None = keep). Returns the updated staff dict.

    Raises: ValueError, RecordNotFoundError, DuplicateRecordError.
    """
    _check_id(staff_id, "staff_id")
    changes = StaffUpdate(name=name, working_hours=working_hours)
    updates = {k: v for k, v in changes.model_dump().items() if v is not None}
    with transaction(db_path) as conn:
        _require_record(conn, "staff", staff_id)
        assignments = ", ".join(f"{column} = ?" for column in updates)  # fixed field names
        conn.execute(
            f"UPDATE Staff SET {assignments} WHERE staff_id = ?",
            (*updates.values(), staff_id),
        )
        return _require_record(conn, "staff", staff_id)


def delete_staff(staff_id: int, *, db_path: Optional[PathLike] = None) -> Record:
    """Delete a staff member who has no appointments.

    Customers whose preferred_staff pointed at this member simply lose that
    preference (ON DELETE SET NULL). Returns the deleted staff dict.
    Raises: RecordNotFoundError, InvalidOperationError (has appointments).
    """
    _check_id(staff_id, "staff_id")
    with transaction(db_path) as conn:
        record = _require_record(conn, "staff", staff_id)
        _refuse_if_in_use(conn, "staff", staff_id)
        conn.execute("DELETE FROM Staff WHERE staff_id = ?", (staff_id,))
        return record


# =====================================================================
# Appointments
# =====================================================================
def create_appointment(
    customer_id: int,
    service_id: int,
    staff_id: int,
    appointment_date: Any,
    start_time: Any,
    end_time: Optional[Any] = None,
    status: str = "Confirmed",
    notes: str = "",
    *,
    db_path: Optional[PathLike] = None,
) -> Record:
    """Create an appointment.

    ``end_time`` is optional: when omitted it is start_time + service duration.
    ``notes`` is optional free text (max 500 characters).
    Returns: {"appointment_id", "customer_id", "customer_name", "service_id",
              "service_name", "staff_id", "staff_name", "appointment_date",
              "start_time", "end_time", "status", "notes", "created_at"}.
    Raises: ValueError, RecordNotFoundError (unknown customer/service/staff),
            AppointmentConflictError (staff already busy at that time).
    """
    data = AppointmentCreate(
        customer_id=customer_id, service_id=service_id, staff_id=staff_id,
        appointment_date=appointment_date, start_time=start_time,
        end_time=end_time, status=status, notes=notes,
    )
    with transaction(db_path) as conn:
        _require_record(conn, "customer", data.customer_id)
        service = _require_record(conn, "service", data.service_id)
        _require_record(conn, "staff", data.staff_id)

        final_end = data.end_time or add_minutes(data.start_time, service["duration"])
        if data.status != "Cancelled":
            _assert_no_overlap(
                conn, data.staff_id, data.appointment_date, data.start_time, final_end
            )
        cursor = conn.execute(
            """
            INSERT INTO Appointments (customer_id, service_id, staff_id,
                appointment_date, start_time, end_time, status, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (data.customer_id, data.service_id, data.staff_id,
             data.appointment_date, data.start_time, final_end, data.status,
             data.notes),
        )
        return _find_appointment(conn, cursor.lastrowid)  # type: ignore[return-value]


def get_appointment(
    appointment_id: int, *, db_path: Optional[PathLike] = None
) -> Optional[Record]:
    """Helper: return one appointment dict (same keys as create_appointment) or None."""
    _check_id(appointment_id, "appointment_id")
    with connect(db_path) as conn:
        return _find_appointment(conn, appointment_id)


def get_appointments(
    customer_id: Optional[int] = None,
    staff_id: Optional[int] = None,
    appointment_date: Optional[Any] = None,
    status: Optional[str] = None,
    *,
    db_path: Optional[PathLike] = None,
) -> List[Record]:
    """Return appointments matching ALL given filters (no filters = everything).

    Result: list of appointment dicts (keys as in create_appointment), ordered
    by date and start time, oldest first. Empty list when nothing matches.
    """
    with connect(db_path) as conn:
        return _query_appointments(
            conn, customer_id=customer_id, staff_id=staff_id,
            appointment_date=appointment_date, status=status,
        )


def update_appointment(
    appointment_id: int,
    service_id: Optional[int] = None,
    staff_id: Optional[int] = None,
    appointment_date: Optional[Any] = None,
    start_time: Optional[Any] = None,
    end_time: Optional[Any] = None,
    status: Optional[str] = None,
    notes: Optional[str] = None,
    *,
    db_path: Optional[PathLike] = None,
) -> Record:
    """Change the given fields (None = keep). Used for rescheduling.

    If start_time or service_id changes and end_time is not given, end_time is
    recalculated from the service duration. Cancelled appointments cannot be
    edited (create a new booking instead).
    Returns: the updated appointment dict.
    Raises: ValueError, RecordNotFoundError, InvalidOperationError,
            AppointmentConflictError.
    """
    _check_id(appointment_id, "appointment_id")
    changes = AppointmentUpdate(
        service_id=service_id, staff_id=staff_id, appointment_date=appointment_date,
        start_time=start_time, end_time=end_time, status=status, notes=notes,
    )
    new_values = {k: v for k, v in changes.model_dump().items() if v is not None}

    with transaction(db_path) as conn:
        current = _find_appointment(conn, appointment_id)
        if current is None:
            raise RecordNotFoundError(f"No appointment found with id {appointment_id}.")
        if current["status"] == "Cancelled":
            raise InvalidOperationError(
                "A cancelled appointment cannot be modified; create a new one."
            )

        merged = {key: new_values.get(key, current[key]) for key in (
            "service_id", "staff_id", "appointment_date",
            "start_time", "end_time", "status", "notes")}
        service = _require_record(conn, "service", merged["service_id"])
        _require_record(conn, "staff", merged["staff_id"])

        if "end_time" not in new_values and (
            "start_time" in new_values or "service_id" in new_values
        ):
            merged["end_time"] = add_minutes(merged["start_time"], service["duration"])
        if merged["end_time"] <= merged["start_time"]:
            raise ValueError("end_time must be after start_time.")

        if merged["status"] != "Cancelled":
            _assert_no_overlap(
                conn, merged["staff_id"], merged["appointment_date"],
                merged["start_time"], merged["end_time"],
                ignore_appointment_id=appointment_id,
            )
        conn.execute(
            """
            UPDATE Appointments SET service_id = ?, staff_id = ?, appointment_date = ?,
                start_time = ?, end_time = ?, status = ?, notes = ?
            WHERE appointment_id = ?
            """,
            (merged["service_id"], merged["staff_id"], merged["appointment_date"],
             merged["start_time"], merged["end_time"], merged["status"],
             merged["notes"], appointment_id),
        )
        return _find_appointment(conn, appointment_id)  # type: ignore[return-value]


def cancel_appointment(
    appointment_id: int, *, db_path: Optional[PathLike] = None
) -> Record:
    """Set the appointment's status to 'Cancelled' (the row is NOT deleted).

    Cancelling an already-cancelled appointment is harmless and returns it
    unchanged. A 'Completed' appointment cannot be cancelled.
    Returns: the appointment dict (status == 'Cancelled').
    Raises: RecordNotFoundError, InvalidOperationError.
    """
    _check_id(appointment_id, "appointment_id")
    with transaction(db_path) as conn:
        current = _find_appointment(conn, appointment_id)
        if current is None:
            raise RecordNotFoundError(f"No appointment found with id {appointment_id}.")
        if current["status"] == "Completed":
            raise InvalidOperationError("A completed appointment cannot be cancelled.")
        if current["status"] != "Cancelled":
            conn.execute(
                "UPDATE Appointments SET status = 'Cancelled' WHERE appointment_id = ?",
                (appointment_id,),
            )
        return _find_appointment(conn, appointment_id)  # type: ignore[return-value]


def delete_appointment(
    appointment_id: int, *, db_path: Optional[PathLike] = None
) -> Record:
    """Permanently remove an appointment row (e.g. entered by mistake).

    Prefer :func:`cancel_appointment`, which keeps the booking history.
    Returns the deleted appointment dict. Raises: RecordNotFoundError.
    """
    _check_id(appointment_id, "appointment_id")
    with transaction(db_path) as conn:
        current = _find_appointment(conn, appointment_id)
        if current is None:
            raise RecordNotFoundError(f"No appointment found with id {appointment_id}.")
        conn.execute("DELETE FROM Appointments WHERE appointment_id = ?", (appointment_id,))
        return current


# =====================================================================
# Persistent memory: history and preferences
# =====================================================================
def get_customer_history(
    customer_id: int, include_cancelled: bool = True, *, db_path: Optional[PathLike] = None
) -> List[Record]:
    """Return ALL of a customer's appointments, newest first.

    Result: list of appointment dicts (keys as in create_appointment); [] if
    the customer has never booked.
    Raises: RecordNotFoundError if the customer does not exist.
    """
    _check_id(customer_id, "customer_id")
    with connect(db_path) as conn:
        _require_record(conn, "customer", customer_id)
        return _query_appointments(
            conn, customer_id=customer_id,
            exclude_cancelled=not include_cancelled, newest_first=True,
        )


def save_customer_preferences(
    customer_id: int,
    preferred_staff: Optional[int] = None,
    preferred_time: Optional[str] = None,
    *,
    db_path: Optional[PathLike] = None,
) -> Record:
    """Create or update the customer's preferences (one row per customer).

    Only the values you pass are changed; None keeps the stored value.
    ``preferred_staff`` is a staff_id; ``preferred_time`` is 'Morning',
    'Afternoon' or 'Evening' (case-insensitive).
    Returns: same dict as get_customer_preferences().
    Raises: ValueError, RecordNotFoundError (unknown customer or staff).
    """
    _check_id(customer_id, "customer_id")
    data = PreferenceSave(preferred_staff=preferred_staff, preferred_time=preferred_time)
    with transaction(db_path) as conn:
        _require_record(conn, "customer", customer_id)
        if data.preferred_staff is not None:
            _require_record(conn, "staff", data.preferred_staff)
        # UPSERT: insert, or update the existing row when customer_id exists.
        # COALESCE keeps the old value when the new one is NULL.
        conn.execute(
            """
            INSERT INTO Customer_Preferences (customer_id, preferred_staff, preferred_time)
            VALUES (?, ?, ?)
            ON CONFLICT(customer_id) DO UPDATE SET
                preferred_staff = COALESCE(excluded.preferred_staff, preferred_staff),
                preferred_time  = COALESCE(excluded.preferred_time, preferred_time)
            """,
            (customer_id, data.preferred_staff, data.preferred_time),
        )
        return _find_preferences(conn, customer_id)  # type: ignore[return-value]


def _find_preferences(conn: sqlite3.Connection, customer_id: int) -> Optional[Record]:
    row = conn.execute(
        """
        SELECT p.preference_id, p.customer_id, p.preferred_staff,
               st.name AS preferred_staff_name, p.preferred_time
        FROM Customer_Preferences AS p
        LEFT JOIN Staff AS st ON st.staff_id = p.preferred_staff
        WHERE p.customer_id = ?
        """,
        (customer_id,),
    ).fetchone()
    return dict(row) if row else None


def get_customer_preferences(
    customer_id: int, *, db_path: Optional[PathLike] = None
) -> Optional[Record]:
    """Return {"preference_id", "customer_id", "preferred_staff",
    "preferred_staff_name", "preferred_time"} or None if nothing is stored.

    ``preferred_staff`` / ``preferred_time`` may individually be None.
    """
    _check_id(customer_id, "customer_id")
    with connect(db_path) as conn:
        return _find_preferences(conn, customer_id)


def infer_preferences_from_history(
    customer_id: int, *, db_path: Optional[PathLike] = None
) -> Record:
    """Helper: work out habits from past (non-cancelled) bookings. Writes nothing.

    Returns: {"customer_id", "preferred_staff", "preferred_staff_name",
              "preferred_time", "based_on_bookings"}.
    The most frequent staff member / time-of-day wins; ties go to the most
    recent booking. Values are None when there are no bookings yet.
    Raises: RecordNotFoundError if the customer does not exist.
    """
    history = get_customer_history(customer_id, include_cancelled=False, db_path=db_path)
    result: Record = {
        "customer_id": customer_id, "preferred_staff": None,
        "preferred_staff_name": None, "preferred_time": None,
        "based_on_bookings": len(history),
    }
    if not history:
        return result
    # history is newest first, so Counter ties resolve to the newest booking.
    staff_counts = Counter((a["staff_id"], a["staff_name"]) for a in history)
    time_counts = Counter(time_of_day_bucket(a["start_time"]) for a in history)
    (staff_id, staff_name), _ = staff_counts.most_common(1)[0]
    result.update(
        preferred_staff=staff_id,
        preferred_staff_name=staff_name,
        preferred_time=time_counts.most_common(1)[0][0],
    )
    return result


def update_preferences_from_history(
    customer_id: int, *, db_path: Optional[PathLike] = None
) -> Optional[Record]:
    """Helper: infer habits from history and SAVE them as the preferences.

    Returns the saved preferences dict, or None if the customer has no
    bookings to learn from (nothing is written in that case).
    """
    inferred = infer_preferences_from_history(customer_id, db_path=db_path)
    if inferred["based_on_bookings"] == 0:
        return None
    return save_customer_preferences(
        customer_id,
        preferred_staff=inferred["preferred_staff"],
        preferred_time=inferred["preferred_time"],
        db_path=db_path,
    )

"""Automated tests for the database module.

Every test gets its own brand-new temporary database file (pytest's
``tmp_path``), so tests never touch the real booking.db and never depend on
each other. Run with:  pytest -v
"""

import re
import sqlite3

import pytest

from database import repositories as repo
from database.database import (
    AppointmentConflictError,
    DuplicateRecordError,
    InvalidOperationError,
    InvalidReferenceError,
    RecordNotFoundError,
    connect,
    get_connection,
    initialize_database,
)
from database.seed_data import seed_database


# ---------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------
@pytest.fixture
def db(tmp_path):
    """Path of an empty, initialised temporary database."""
    path = tmp_path / "test_booking.db"
    initialize_database(path)
    return path


@pytest.fixture
def base(db):
    """A database with one customer, one 30-minute service and two staff."""
    return {
        "db": db,
        "customer": repo.add_customer("Ahmed Hassan", "+201001234501", "ahmed@example.com", db_path=db),
        "service": repo.add_service("Haircut", 30, 15.0, db_path=db),
        "staff1": repo.add_staff("Omar Khaled", "09:00-17:00", db_path=db),
        "staff2": repo.add_staff("Layla Mansour", "13:00-21:00", db_path=db),
    }


def book(base, day="2026-12-20", start="10:00", staff="staff1", **extra):
    """Shortcut: create an appointment for the fixture customer."""
    return repo.create_appointment(
        base["customer"]["customer_id"], base["service"]["service_id"],
        base[staff]["staff_id"], day, start, db_path=base["db"], **extra,
    )


# ---------------------------------------------------------------------
# 1-3. Customers
# ---------------------------------------------------------------------
def test_add_customer_returns_dict_with_generated_id(db):
    customer = repo.add_customer("Sara Mohamed", "0100 123 4502", "Sara@Example.com", db_path=db)
    assert customer == {
        "customer_id": 1, "name": "Sara Mohamed",
        "phone": "01001234502",          # spaces removed
        "email": "sara@example.com",     # lower-cased
    }


def test_add_customer_without_email(db):
    assert repo.add_customer("No Email", "+201000000001", db_path=db)["email"] is None


def test_add_customer_duplicate_phone_rejected(db):
    repo.add_customer("A", "+201000000001", db_path=db)
    with pytest.raises(DuplicateRecordError):
        repo.add_customer("B", "+20 100 000 0001", db_path=db)  # same number, other format


def test_add_customer_duplicate_email_rejected(db):
    repo.add_customer("A", "+201000000001", "x@example.com", db_path=db)
    with pytest.raises(DuplicateRecordError):
        repo.add_customer("B", "+201000000002", "X@example.com", db_path=db)


def test_get_customer_returns_same_data(base):
    found = repo.get_customer(base["customer"]["customer_id"], db_path=base["db"])
    assert found == base["customer"]


def test_get_customer_missing_returns_none(db):
    assert repo.get_customer(999, db_path=db) is None


def test_get_customer_by_phone_accepts_other_formats(base):
    found = repo.get_customer_by_phone("+20 100-123-4501", db_path=base["db"])
    assert found["name"] == "Ahmed Hassan"
    assert repo.get_customer_by_phone("+209999999999", db_path=base["db"]) is None


def test_update_customer_changes_only_given_fields(base):
    cid = base["customer"]["customer_id"]
    updated = repo.update_customer(cid, name="Ahmed H. Hassan", db_path=base["db"])
    assert updated["name"] == "Ahmed H. Hassan"
    assert updated["phone"] == base["customer"]["phone"]
    assert updated["email"] == base["customer"]["email"]


def test_update_customer_phone_and_email(base):
    cid = base["customer"]["customer_id"]
    updated = repo.update_customer(cid, phone="+201111111111", email="new@example.com", db_path=base["db"])
    assert (updated["phone"], updated["email"]) == ("+201111111111", "new@example.com")


def test_update_customer_missing_raises(db):
    with pytest.raises(RecordNotFoundError):
        repo.update_customer(42, name="Ghost", db_path=db)


def test_update_customer_to_existing_phone_rejected_and_rolled_back(base):
    other = repo.add_customer("Other", "+201222222222", db_path=base["db"])
    with pytest.raises(DuplicateRecordError):
        repo.update_customer(other["customer_id"], phone=base["customer"]["phone"], db_path=base["db"])
    assert repo.get_customer(other["customer_id"], db_path=base["db"])["phone"] == "+201222222222"


# ---------------------------------------------------------------------
# 4. Services (and staff helpers)
# ---------------------------------------------------------------------
def test_add_and_get_services(db):
    s1 = repo.add_service("Haircut", 30, 15, db_path=db)
    s2 = repo.add_service("Massage", 60, 50.556, db_path=db)
    assert s1 == {"service_id": 1, "service_name": "Haircut", "duration": 30, "price": 15.0}
    assert s2["price"] == 50.56  # rounded to 2 decimals
    assert repo.get_services(db_path=db) == [s1, s2]
    assert repo.get_service(1, db_path=db) == s1
    assert repo.get_service(99, db_path=db) is None


def test_get_services_empty_list(db):
    assert repo.get_services(db_path=db) == []


def test_duplicate_service_name_rejected(db):
    repo.add_service("Haircut", 30, 15, db_path=db)
    with pytest.raises(DuplicateRecordError):
        repo.add_service("Haircut", 45, 20, db_path=db)


def test_add_and_get_staff(db):
    staff = repo.add_staff("Omar Khaled", "9:00 - 17:00", db_path=db)
    assert staff["working_hours"] == "09:00-17:00"
    assert repo.get_staff(db_path=db) == [staff]
    assert repo.get_staff_member(staff["staff_id"], db_path=db) == staff


# ---------------------------------------------------------------------
# 5-8. Appointments
# ---------------------------------------------------------------------
def test_create_appointment_calculates_end_time_and_names(base):
    appt = book(base)
    assert appt["appointment_id"] == 1
    assert (appt["start_time"], appt["end_time"]) == ("10:00", "10:30")
    assert appt["status"] == "Confirmed"
    assert appt["customer_name"] == "Ahmed Hassan"
    assert appt["service_name"] == "Haircut"
    assert appt["staff_name"] == "Omar Khaled"


def test_create_appointment_with_explicit_end_time(base):
    appt = book(base, end_time="11:15")
    assert appt["end_time"] == "11:15"


def test_create_appointment_accepts_date_and_time_objects(base):
    import datetime
    appt = book(base, day=datetime.date(2026, 12, 21), start=datetime.time(9, 5))
    assert (appt["appointment_date"], appt["start_time"]) == ("2026-12-21", "09:05")


def test_get_appointments_filters(base):
    a1 = book(base, "2026-12-20", "10:00")
    a2 = book(base, "2026-12-20", "11:00", staff="staff2")
    a3 = book(base, "2026-12-21", "10:00")
    db_path = base["db"]
    assert repo.get_appointments(db_path=db_path) == [a1, a2, a3]
    assert repo.get_appointments(appointment_date="2026-12-20", db_path=db_path) == [a1, a2]
    assert repo.get_appointments(staff_id=base["staff2"]["staff_id"], db_path=db_path) == [a2]
    assert repo.get_appointments(customer_id=base["customer"]["customer_id"], db_path=db_path) == [a1, a2, a3]
    assert repo.get_appointments(status="confirmed", db_path=db_path) == [a1, a2, a3]
    assert repo.get_appointments(status="Cancelled", db_path=db_path) == []


def test_get_appointment_by_id(base):
    appt = book(base)
    assert repo.get_appointment(appt["appointment_id"], db_path=base["db"]) == appt
    assert repo.get_appointment(999, db_path=base["db"]) is None


def test_update_appointment_reschedules_and_recalculates_end(base):
    appt = book(base)
    updated = repo.update_appointment(
        appt["appointment_id"], appointment_date="2026-12-22", start_time="14:00", db_path=base["db"]
    )
    assert (updated["appointment_date"], updated["start_time"], updated["end_time"]) == (
        "2026-12-22", "14:00", "14:30")


def test_update_appointment_change_staff(base):
    appt = book(base)
    updated = repo.update_appointment(appt["appointment_id"], staff_id=base["staff2"]["staff_id"], db_path=base["db"])
    assert updated["staff_name"] == "Layla Mansour"
    assert updated["start_time"] == "10:00"


def test_update_appointment_status_completed(base):
    appt = book(base)
    updated = repo.update_appointment(appt["appointment_id"], status="completed", db_path=base["db"])
    assert updated["status"] == "Completed"


def test_update_appointment_missing_raises(db):
    with pytest.raises(RecordNotFoundError):
        repo.update_appointment(5, start_time="10:00", db_path=db)


def test_update_cancelled_appointment_not_allowed(base):
    appt = book(base)
    repo.cancel_appointment(appt["appointment_id"], db_path=base["db"])
    with pytest.raises(InvalidOperationError):
        repo.update_appointment(appt["appointment_id"], start_time="12:00", db_path=base["db"])


def test_cancel_appointment_keeps_the_row(base):
    appt = book(base)
    cancelled = repo.cancel_appointment(appt["appointment_id"], db_path=base["db"])
    assert cancelled["status"] == "Cancelled"
    # still stored: history is preserved
    assert repo.get_appointment(appt["appointment_id"], db_path=base["db"])["status"] == "Cancelled"
    assert len(repo.get_appointments(db_path=base["db"])) == 1


def test_cancel_is_idempotent_and_missing_raises(base, db):
    appt = book(base)
    repo.cancel_appointment(appt["appointment_id"], db_path=base["db"])
    assert repo.cancel_appointment(appt["appointment_id"], db_path=base["db"])["status"] == "Cancelled"
    with pytest.raises(RecordNotFoundError):
        repo.cancel_appointment(999, db_path=base["db"])


def test_cannot_cancel_completed_appointment(base):
    appt = book(base, status="Completed")
    with pytest.raises(InvalidOperationError):
        repo.cancel_appointment(appt["appointment_id"], db_path=base["db"])


def test_overlapping_appointment_for_same_staff_rejected(base):
    book(base, start="10:00")                       # 10:00-10:30
    with pytest.raises(AppointmentConflictError):
        book(base, start="10:15")                   # overlaps
    book(base, start="10:30")                       # touching is fine
    book(base, start="10:00", staff="staff2")       # other staff is fine


def test_cancelled_slot_can_be_rebooked(base):
    appt = book(base, start="10:00")
    repo.cancel_appointment(appt["appointment_id"], db_path=base["db"])
    assert book(base, start="10:00")["status"] == "Confirmed"


def test_reschedule_into_busy_slot_rejected(base):
    book(base, start="10:00")
    second = book(base, start="11:00")
    with pytest.raises(AppointmentConflictError):
        repo.update_appointment(second["appointment_id"], start_time="10:10", db_path=base["db"])


def test_appointment_may_be_rescheduled_over_its_own_old_slot(base):
    appt = book(base, start="10:00")
    updated = repo.update_appointment(appt["appointment_id"], start_time="10:10", db_path=base["db"])
    assert updated["start_time"] == "10:10"


# ---------------------------------------------------------------------
# 9. Foreign keys
# ---------------------------------------------------------------------
def test_foreign_keys_pragma_is_on(db):
    conn = get_connection(db)
    try:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        conn.close()


def test_database_rejects_appointment_with_unknown_references(db):
    """Even raw SQL cannot create an orphan appointment."""
    conn = get_connection(db)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO Appointments (customer_id, service_id, staff_id, appointment_date,"
                " start_time, end_time, status) VALUES (1, 1, 1, '2026-12-20', '10:00', '10:30', 'Confirmed')"
            )
    finally:
        conn.close()


def test_create_appointment_unknown_references_raise(base):
    good = (base["customer"]["customer_id"], base["service"]["service_id"], base["staff1"]["staff_id"])
    for position in range(3):
        ids = list(good)
        ids[position] = 999
        with pytest.raises(RecordNotFoundError):
            repo.create_appointment(*ids, "2026-12-20", "10:00", db_path=base["db"])
    assert repo.get_appointments(db_path=base["db"]) == []


def test_cannot_delete_customer_who_has_appointments(base):
    book(base)
    conn = get_connection(base["db"])
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM Customers WHERE customer_id = ?", (base["customer"]["customer_id"],))
    finally:
        conn.close()


def test_preference_for_unknown_staff_rejected(base):
    with pytest.raises(RecordNotFoundError):
        repo.save_customer_preferences(base["customer"]["customer_id"], preferred_staff=99, db_path=base["db"])


def test_translated_error_for_raw_foreign_key_violation(db):
    """connect() converts sqlite3 errors into our own exception classes."""
    with pytest.raises(InvalidReferenceError):
        with connect(db) as conn:
            conn.execute("INSERT INTO Customer_Preferences (customer_id) VALUES (123)")


# ---------------------------------------------------------------------
# 10. Booking history
# ---------------------------------------------------------------------
def test_customer_history_newest_first_and_filters_cancelled(base):
    cid = base["customer"]["customer_id"]
    old = book(base, "2026-10-01", "10:00")
    mid = book(base, "2026-11-01", "10:00")
    new = book(base, "2026-12-01", "10:00")
    repo.cancel_appointment(mid["appointment_id"], db_path=base["db"])
    history = repo.get_customer_history(cid, db_path=base["db"])
    assert [a["appointment_id"] for a in history] == [new["appointment_id"], mid["appointment_id"], old["appointment_id"]]
    assert history[1]["status"] == "Cancelled"
    active = repo.get_customer_history(cid, include_cancelled=False, db_path=base["db"])
    assert [a["appointment_id"] for a in active] == [new["appointment_id"], old["appointment_id"]]


def test_customer_history_is_per_customer_and_empty_for_new_customer(base):
    book(base)
    other = repo.add_customer("Other", "+201555555555", db_path=base["db"])
    assert repo.get_customer_history(other["customer_id"], db_path=base["db"]) == []


def test_customer_history_unknown_customer_raises(db):
    with pytest.raises(RecordNotFoundError):
        repo.get_customer_history(1, db_path=db)


# ---------------------------------------------------------------------
# 11. Preferences
# ---------------------------------------------------------------------
def test_no_preferences_returns_none(base):
    assert repo.get_customer_preferences(base["customer"]["customer_id"], db_path=base["db"]) is None


def test_save_and_get_preferences(base):
    cid, staff2 = base["customer"]["customer_id"], base["staff2"]["staff_id"]
    saved = repo.save_customer_preferences(cid, staff2, "evening", db_path=base["db"])
    assert saved["preferred_staff"] == staff2
    assert saved["preferred_staff_name"] == "Layla Mansour"
    assert saved["preferred_time"] == "Evening"
    assert repo.get_customer_preferences(cid, db_path=base["db"]) == saved


def test_save_preferences_updates_existing_row_and_keeps_other_values(base):
    cid, staff1, staff2 = (base["customer"]["customer_id"], base["staff1"]["staff_id"], base["staff2"]["staff_id"])
    first = repo.save_customer_preferences(cid, staff1, "Morning", db_path=base["db"])
    second = repo.save_customer_preferences(cid, preferred_staff=staff2, db_path=base["db"])
    assert second["preference_id"] == first["preference_id"]      # same row, not a new one
    assert second["preferred_staff"] == staff2
    assert second["preferred_time"] == "Morning"                  # untouched
    third = repo.save_customer_preferences(cid, preferred_time="Afternoon", db_path=base["db"])
    assert (third["preferred_staff"], third["preferred_time"]) == (staff2, "Afternoon")


def test_infer_and_save_preferences_from_history(base):
    """Ahmed books staff 2 in the evening -> memory learns it."""
    cid, staff2 = base["customer"]["customer_id"], base["staff2"]["staff_id"]
    book(base, "2026-11-01", "18:00", staff="staff2")
    book(base, "2026-11-08", "17:30", staff="staff2")
    book(base, "2026-11-15", "10:00", staff="staff1")
    inferred = repo.infer_preferences_from_history(cid, db_path=base["db"])
    assert inferred["preferred_staff"] == staff2
    assert inferred["preferred_time"] == "Evening"
    assert inferred["based_on_bookings"] == 3
    assert repo.get_customer_preferences(cid, db_path=base["db"]) is None   # infer writes nothing
    saved = repo.update_preferences_from_history(cid, db_path=base["db"])
    assert (saved["preferred_staff"], saved["preferred_time"]) == (staff2, "Evening")


def test_update_preferences_from_history_without_bookings_returns_none(base):
    cid = base["customer"]["customer_id"]
    assert repo.update_preferences_from_history(cid, db_path=base["db"]) is None
    assert repo.get_customer_preferences(cid, db_path=base["db"]) is None


def test_inference_ignores_cancelled_appointments(base):
    cid = base["customer"]["customer_id"]
    book(base, "2026-11-01", "10:00", staff="staff1")
    for day in ("2026-11-02", "2026-11-03"):
        cancelled = book(base, day, "18:00", staff="staff2")
        repo.cancel_appointment(cancelled["appointment_id"], db_path=base["db"])
    inferred = repo.infer_preferences_from_history(cid, db_path=base["db"])
    assert inferred["preferred_staff_name"] == "Omar Khaled"
    assert inferred["preferred_time"] == "Morning"


# ---------------------------------------------------------------------
# 12. Persistence after closing and reopening
# ---------------------------------------------------------------------
def test_data_survives_closing_and_reopening(tmp_path):
    path = tmp_path / "persist.db"
    initialize_database(path)
    customer = repo.add_customer("Persistent Pat", "+201777777777", db_path=path)
    service = repo.add_service("Haircut", 30, 15, db_path=path)
    staff = repo.add_staff("Omar Khaled", "09:00-17:00", db_path=path)
    appt = repo.create_appointment(customer["customer_id"], service["service_id"], staff["staff_id"],
                                   "2026-12-20", "10:00", db_path=path)
    repo.save_customer_preferences(customer["customer_id"], staff["staff_id"], "Morning", db_path=path)

    # Simulate an application restart: open a connection, close it, open a new one.
    conn = get_connection(path)
    conn.close()
    reopened = get_connection(path)
    try:
        assert reopened.execute("SELECT COUNT(*) FROM Customers").fetchone()[0] == 1
    finally:
        reopened.close()

    assert repo.get_customer(customer["customer_id"], db_path=path) == customer
    assert repo.get_appointments(db_path=path) == [appt]
    assert repo.get_customer_preferences(customer["customer_id"], db_path=path)["preferred_time"] == "Morning"


def test_initialize_database_is_idempotent_and_keeps_data(db):
    repo.add_customer("Keep Me", "+201000000009", db_path=db)
    initialize_database(db)
    assert repo.get_customer(1, db_path=db)["name"] == "Keep Me"


def test_tables_are_created_automatically_on_first_use(tmp_path):
    fresh = tmp_path / "never_initialised.db"
    assert repo.get_services(db_path=fresh) == []


def test_environment_variable_selects_database(tmp_path, monkeypatch):
    path = tmp_path / "from_env.db"
    monkeypatch.setenv("BOOKING_DB_PATH", str(path))
    repo.add_customer("Env User", "+201000000010")          # no db_path given
    assert path.exists()
    assert repo.get_customer(1)["name"] == "Env User"


# ---------------------------------------------------------------------
# 13. Invalid input handling
# ---------------------------------------------------------------------
@pytest.mark.parametrize("kwargs", [
    {"name": "", "phone": "+201000000001"},
    {"name": "   ", "phone": "+201000000001"},
    {"name": "A", "phone": "abc"},
    {"name": "A", "phone": "123"},
    {"name": "A", "phone": "+201000000001", "email": "not-an-email"},
    {"name": "A" * 101, "phone": "+201000000001"},
])
def test_add_customer_invalid_input(db, kwargs):
    with pytest.raises(ValueError):
        repo.add_customer(db_path=db, **kwargs)
    assert repo.get_customer_by_phone("+201000000001", db_path=db) is None


@pytest.mark.parametrize("name,duration,price", [
    ("", 30, 10), ("X", 0, 10), ("X", -5, 10), ("X", 30, -1), ("X", "abc", 10), ("X", 30, "free"),
])
def test_add_service_invalid_input(db, name, duration, price):
    with pytest.raises(ValueError):
        repo.add_service(name, duration, price, db_path=db)


@pytest.mark.parametrize("hours", ["", "9-5", "17:00-09:00", "09:00", "25:00-26:00"])
def test_add_staff_invalid_working_hours(db, hours):
    with pytest.raises(ValueError):
        repo.add_staff("Someone", hours, db_path=db)


@pytest.mark.parametrize("day,start,end,status", [
    ("2026-13-01", "10:00", None, "Confirmed"),     # impossible month
    ("20/12/2026", "10:00", None, "Confirmed"),     # wrong format
    ("2026-12-20", "25:00", None, "Confirmed"),     # impossible hour
    ("2026-12-20", "10:00", "09:00", "Confirmed"),  # end before start
    ("2026-12-20", "10:00", "10:00", "Confirmed"),  # zero length
    ("2026-12-20", "10:00", None, "Postponed"),     # unknown status ("Pending" is valid since the frontend integration)
    ("2026-12-20", "23:50", None, "Confirmed"),     # 30-min service passes midnight
])
def test_create_appointment_invalid_input(base, day, start, end, status):
    with pytest.raises(ValueError):
        repo.create_appointment(
            base["customer"]["customer_id"], base["service"]["service_id"], base["staff1"]["staff_id"],
            day, start, end_time=end, status=status, db_path=base["db"])
    assert repo.get_appointments(db_path=base["db"]) == []


@pytest.mark.parametrize("bad_id", [0, -1, "1", None, 1.5, True])
def test_invalid_ids_rejected(db, bad_id):
    with pytest.raises(ValueError):
        repo.get_customer(bad_id, db_path=db)


def test_update_with_no_fields_rejected(base):
    with pytest.raises(ValueError):
        repo.update_customer(base["customer"]["customer_id"], db_path=base["db"])
    appt = book(base)
    with pytest.raises(ValueError):
        repo.update_appointment(appt["appointment_id"], db_path=base["db"])


def test_invalid_preference_values_rejected(base):
    cid = base["customer"]["customer_id"]
    with pytest.raises(ValueError):
        repo.save_customer_preferences(cid, db_path=base["db"])                     # nothing given
    with pytest.raises(ValueError):
        repo.save_customer_preferences(cid, preferred_time="Midnight", db_path=base["db"])
    with pytest.raises(ValueError):
        repo.save_customer_preferences(cid, preferred_staff=0, db_path=base["db"])


def test_sql_injection_text_is_stored_literally(db):
    nasty = "Robert'); DROP TABLE Customers;--"
    customer = repo.add_customer(nasty, "+201000000011", db_path=db)
    assert repo.get_customer(customer["customer_id"], db_path=db)["name"] == nasty
    with pytest.raises(ValueError):                  # injection via a filter is just an invalid value
        repo.get_appointments(status="Confirmed' OR '1'='1", db_path=db)
    assert repo.get_customer(customer["customer_id"], db_path=db) is not None  # table still exists


# ---------------------------------------------------------------------
# 14. Seed data
# ---------------------------------------------------------------------
def count(db_path, table):
    conn = get_connection(db_path)
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


def test_seed_inserts_expected_amounts(db):
    added = seed_database(db)
    # 20 customers, 3 staff, 15 appointments as required. 6 services (not 5):
    # the frontend catalogue has six, see database/seed_data.py.
    assert added == {"customers": 20, "services": 6, "staff": 3, "appointments": 15, "preferences": 9}
    assert count(db, "Customers") == 20
    assert count(db, "Services") == 6
    assert count(db, "Staff") == 3
    assert count(db, "Appointments") == 15
    statuses = {a["status"] for a in repo.get_appointments(db_path=db)}
    assert {"Confirmed", "Pending", "Completed", "Cancelled"} <= statuses


def test_seed_twice_creates_no_duplicates(db):
    seed_database(db)
    second = seed_database(db)
    assert second == {"customers": 0, "services": 0, "staff": 0, "appointments": 0, "preferences": 0}
    assert (count(db, "Customers"), count(db, "Services"), count(db, "Staff"),
            count(db, "Appointments"), count(db, "Customer_Preferences")) == (20, 6, 3, 15, 9)


def test_seed_twice_on_different_days_does_not_duplicate_appointments(db):
    from datetime import date
    seed_database(db, today=date(2026, 12, 12))
    assert seed_database(db, today=date(2026, 12, 13))["appointments"] == 0
    assert count(db, "Appointments") == 15


def test_seed_does_not_overwrite_changed_preferences(db):
    seed_database(db)
    ahmed = repo.get_customer_by_phone("+201005557712", db_path=db)
    repo.save_customer_preferences(ahmed["customer_id"], preferred_time="Morning", db_path=db)
    seed_database(db)
    assert repo.get_customer_preferences(ahmed["customer_id"], db_path=db)["preferred_time"] == "Morning"


def test_seeded_ahmed_example_works_end_to_end(db):
    """Ahmed Fathy (the chat profile): preferences match what his history shows."""
    seed_database(db)
    ahmed = repo.get_customer_by_phone("+20 100 555 7712", db_path=db)  # frontend phone format
    assert ahmed["name"] == "Ahmed Fathy"
    prefs = repo.get_customer_preferences(ahmed["customer_id"], db_path=db)
    assert (prefs["preferred_staff_name"], prefs["preferred_time"]) == ("Reem Abdallah", "Afternoon")
    inferred = repo.infer_preferences_from_history(ahmed["customer_id"], db_path=db)
    assert (inferred["preferred_staff"], inferred["preferred_time"]) == (prefs["preferred_staff"], "Afternoon")
    assert len(repo.get_customer_history(ahmed["customer_id"], db_path=db)) == 2


# ---------------------------------------------------------------------
# 15. Frontend integration: 'Pending' status, notes, created_at
# ---------------------------------------------------------------------
def test_pending_status_is_accepted_and_case_insensitive(base):
    appt = book(base, status="pending")
    assert appt["status"] == "Pending"
    assert repo.get_appointments(status="Pending", db_path=base["db"]) == [appt]
    done = repo.update_appointment(appt["appointment_id"], status="Confirmed", db_path=base["db"])
    assert done["status"] == "Confirmed"
    back = repo.update_appointment(appt["appointment_id"], status="Pending", db_path=base["db"])
    assert back["status"] == "Pending"


def test_pending_appointment_blocks_the_slot(base):
    book(base, status="Pending")
    with pytest.raises(AppointmentConflictError):
        book(base)


def test_notes_default_create_update_and_clear(base):
    plain = book(base)
    assert plain["notes"] == ""
    noted = book(base, start="12:00", notes="  Wants a braided style.  ")
    assert noted["notes"] == "Wants a braided style."          # stripped
    changed = repo.update_appointment(noted["appointment_id"], notes="Allergic to ammonia", db_path=base["db"])
    assert changed["notes"] == "Allergic to ammonia"
    kept = repo.update_appointment(noted["appointment_id"], start_time="12:30", db_path=base["db"])
    assert kept["notes"] == "Allergic to ammonia"              # None = keep
    cleared = repo.update_appointment(noted["appointment_id"], notes="", db_path=base["db"])
    assert cleared["notes"] == ""                              # "" = clear


def test_notes_longer_than_500_characters_rejected(base):
    with pytest.raises(ValueError):
        book(base, notes="x" * 501)


def test_created_at_is_filled_automatically(base):
    appt = book(base)
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", appt["created_at"])


# ---------------------------------------------------------------------
# 16. Extra CRUD: list customers, update/delete services, staff, customers
# ---------------------------------------------------------------------
def test_get_customers_lists_everyone_in_id_order(db):
    assert repo.get_customers(db_path=db) == []
    a = repo.add_customer("A One", "+201000000101", db_path=db)
    b = repo.add_customer("B Two", "+201000000102", db_path=db)
    assert repo.get_customers(db_path=db) == [a, b]


def test_update_service_changes_only_given_fields(base):
    updated = repo.update_service(base["service"]["service_id"], price=18.456, db_path=base["db"])
    assert updated == {**base["service"], "price": 18.46}
    renamed = repo.update_service(base["service"]["service_id"], service_name="Kids Haircut",
                                  duration=20, db_path=base["db"])
    assert (renamed["service_name"], renamed["duration"], renamed["price"]) == ("Kids Haircut", 20, 18.46)


def test_update_service_errors(base):
    other = repo.add_service("Massage", 60, 50, db_path=base["db"])
    with pytest.raises(DuplicateRecordError):
        repo.update_service(other["service_id"], service_name="Haircut", db_path=base["db"])
    with pytest.raises(RecordNotFoundError):
        repo.update_service(99, price=1, db_path=base["db"])
    with pytest.raises(ValueError):
        repo.update_service(other["service_id"], db_path=base["db"])      # nothing to change
    with pytest.raises(ValueError):
        repo.update_service(other["service_id"], duration=0, db_path=base["db"])


def test_update_staff(base):
    updated = repo.update_staff(base["staff1"]["staff_id"], working_hours="8:00 - 16:00", db_path=base["db"])
    assert updated["working_hours"] == "08:00-16:00"
    assert repo.update_staff(base["staff1"]["staff_id"], name="Omar K.", db_path=base["db"])["name"] == "Omar K."
    with pytest.raises(DuplicateRecordError):
        repo.update_staff(base["staff1"]["staff_id"], name="Layla Mansour", db_path=base["db"])
    with pytest.raises(ValueError):
        repo.update_staff(base["staff1"]["staff_id"], working_hours="18:00-09:00", db_path=base["db"])
    with pytest.raises(RecordNotFoundError):
        repo.update_staff(99, name="Ghost", db_path=base["db"])


def test_delete_unused_service_and_staff_returns_the_record(base):
    spare_service = repo.add_service("Massage", 60, 50, db_path=base["db"])
    assert repo.delete_service(spare_service["service_id"], db_path=base["db"]) == spare_service
    assert repo.get_service(spare_service["service_id"], db_path=base["db"]) is None
    assert repo.delete_staff(base["staff2"]["staff_id"], db_path=base["db"]) == base["staff2"]
    assert repo.get_staff_member(base["staff2"]["staff_id"], db_path=base["db"]) is None


def test_cannot_delete_records_that_have_appointments(base):
    book(base)
    for func, key in ((repo.delete_customer, "customer"), (repo.delete_service, "service"),
                      (repo.delete_staff, "staff1")):
        id_key = {"customer": "customer_id", "service": "service_id", "staff1": "staff_id"}[key]
        with pytest.raises(InvalidOperationError):
            func(base[key][id_key], db_path=base["db"])
    assert repo.get_customer(base["customer"]["customer_id"], db_path=base["db"]) is not None


def test_delete_customer_without_appointments_removes_preferences_too(base):
    cid = base["customer"]["customer_id"]
    repo.save_customer_preferences(cid, base["staff1"]["staff_id"], "Morning", db_path=base["db"])
    assert repo.delete_customer(cid, db_path=base["db"]) == base["customer"]
    assert repo.get_customer_preferences(cid, db_path=base["db"]) is None


def test_delete_staff_clears_the_preference_that_pointed_to_it(base):
    cid = base["customer"]["customer_id"]
    repo.save_customer_preferences(cid, base["staff2"]["staff_id"], "Evening", db_path=base["db"])
    repo.delete_staff(base["staff2"]["staff_id"], db_path=base["db"])
    prefs = repo.get_customer_preferences(cid, db_path=base["db"])
    assert (prefs["preferred_staff"], prefs["preferred_time"]) == (None, "Evening")


def test_delete_appointment_and_missing_ids(base):
    appt = book(base)
    assert repo.delete_appointment(appt["appointment_id"], db_path=base["db"]) == appt
    assert repo.get_appointment(appt["appointment_id"], db_path=base["db"]) is None
    for func in (repo.delete_appointment, repo.delete_customer, repo.delete_service, repo.delete_staff):
        with pytest.raises(RecordNotFoundError):
            func(999, db_path=base["db"])


# ---------------------------------------------------------------------
# 17. Upgrading a database created by the FIRST version of the schema
# ---------------------------------------------------------------------
LEGACY_SCHEMA = """
CREATE TABLE Customers (customer_id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
    phone TEXT NOT NULL UNIQUE, email TEXT UNIQUE);
CREATE TABLE Services (service_id INTEGER PRIMARY KEY AUTOINCREMENT, service_name TEXT NOT NULL UNIQUE,
    duration INTEGER NOT NULL, price REAL NOT NULL);
CREATE TABLE Staff (staff_id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
    working_hours TEXT NOT NULL);
CREATE TABLE Appointments (
    appointment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES Customers (customer_id) ON DELETE RESTRICT,
    service_id INTEGER NOT NULL REFERENCES Services (service_id) ON DELETE RESTRICT,
    staff_id INTEGER NOT NULL REFERENCES Staff (staff_id) ON DELETE RESTRICT,
    appointment_date TEXT NOT NULL, start_time TEXT NOT NULL, end_time TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Confirmed' CHECK (status IN ('Confirmed', 'Cancelled', 'Completed')),
    CHECK (end_time > start_time));
CREATE INDEX idx_appointments_customer ON Appointments (customer_id, appointment_date);
CREATE UNIQUE INDEX idx_no_double_booking ON Appointments (staff_id, appointment_date, start_time)
    WHERE status <> 'Cancelled';
CREATE TABLE Customer_Preferences (preference_id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL UNIQUE REFERENCES Customers (customer_id) ON DELETE CASCADE,
    preferred_staff INTEGER REFERENCES Staff (staff_id) ON DELETE SET NULL,
    preferred_time TEXT CHECK (preferred_time IN ('Morning', 'Afternoon', 'Evening')));
INSERT INTO Customers (name, phone, email) VALUES ('Old Customer', '+201000000201', NULL);
INSERT INTO Services (service_name, duration, price) VALUES ('Haircut', 30, 15.0);
INSERT INTO Staff (name, working_hours) VALUES ('Old Staff', '09:00-17:00');
INSERT INTO Appointments (customer_id, service_id, staff_id, appointment_date, start_time, end_time, status)
    VALUES (1, 1, 1, '2026-11-01', '10:00', '10:30', 'Completed'),
           (1, 1, 1, '2026-12-20', '11:00', '11:30', 'Confirmed');
INSERT INTO Customer_Preferences (customer_id, preferred_staff, preferred_time) VALUES (1, 1, 'Morning');
"""


@pytest.fixture
def legacy_db(tmp_path):
    path = tmp_path / "legacy.db"
    raw = sqlite3.connect(str(path))
    raw.executescript(LEGACY_SCHEMA)
    raw.commit()
    raw.close()
    return path


def test_legacy_database_is_upgraded_without_losing_data(legacy_db):
    appointments = repo.get_appointments(db_path=legacy_db)        # first use triggers the upgrade
    assert [(a["appointment_id"], a["status"], a["start_time"]) for a in appointments] == [
        (1, "Completed", "10:00"), (2, "Confirmed", "11:00")]
    assert all(a["notes"] == "" and a["created_at"] for a in appointments)
    assert repo.get_customer(1, db_path=legacy_db)["name"] == "Old Customer"
    assert repo.get_customer_preferences(1, db_path=legacy_db)["preferred_time"] == "Morning"


def test_upgraded_database_accepts_pending_and_notes_and_keeps_protections(legacy_db):
    initialize_database(legacy_db)
    new = repo.create_appointment(1, 1, 1, "2026-12-21", "10:00", status="Pending",
                                  notes="after upgrade", db_path=legacy_db)
    assert (new["appointment_id"], new["status"], new["notes"]) == (3, "Pending", "after upgrade")
    with pytest.raises(AppointmentConflictError):                  # overlap check still works
        repo.create_appointment(1, 1, 1, "2026-12-21", "10:15", db_path=legacy_db)
    conn = get_connection(legacy_db)
    try:
        with pytest.raises(sqlite3.IntegrityError):                # unique index was recreated
            conn.execute("INSERT INTO Appointments (customer_id, service_id, staff_id, appointment_date,"
                         " start_time, end_time) VALUES (1, 1, 1, '2026-12-21', '10:00', '10:30')")
        names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        assert {"idx_no_double_booking", "idx_appointments_customer", "idx_appointments_staff_date"} <= names
        leftovers = conn.execute("SELECT name FROM sqlite_master WHERE name = 'Appointments_legacy'").fetchall()
        assert leftovers == []
    finally:
        conn.close()


def test_upgrade_runs_only_once_and_is_idempotent(legacy_db):
    initialize_database(legacy_db)
    initialize_database(legacy_db)
    assert [a["appointment_id"] for a in repo.get_appointments(db_path=legacy_db)] == [1, 2]

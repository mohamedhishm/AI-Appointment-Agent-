"""Database connection, initialisation and error handling.

This is the ONLY module that talks to ``sqlite3`` connections directly.
Other modules (repositories, seed script, tests) use :func:`connect` or
:func:`transaction`, so connection details stay in one place.

Which database file is used?  (first match wins)
    1. the ``db_path`` argument passed to a function,
    2. the ``BOOKING_DB_PATH`` environment variable,
    3. ``booking.db`` in the project root folder.

Command line:  ``python -m database.database``  creates the tables.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional, Union

PathLike = Union[str, "os.PathLike[str]"]

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
DEFAULT_DB_PATH = PROJECT_ROOT / "booking.db"
DB_PATH_ENV_VAR = "BOOKING_DB_PATH"


# ---------------------------------------------------------------------
# Exceptions: other modules catch these instead of sqlite3 errors, so
# nobody outside this package needs to know SQLite is used underneath.
# ---------------------------------------------------------------------
class DatabaseError(Exception):
    """Base class for every error raised by this module."""


class RecordNotFoundError(DatabaseError):
    """A record that must exist (e.g. a customer_id) was not found."""


class DuplicateRecordError(DatabaseError):
    """A UNIQUE rule was broken (e.g. two customers with the same phone)."""


class InvalidReferenceError(DatabaseError):
    """A foreign key points to a record that does not exist."""


class AppointmentConflictError(DatabaseError):
    """The staff member already has an overlapping appointment."""


class InvalidOperationError(DatabaseError):
    """The action is not allowed in the record's current state."""


# ---------------------------------------------------------------------
# Connections
# ---------------------------------------------------------------------
def resolve_db_path(db_path: Optional[PathLike] = None) -> Path:
    """Return the database file path to use (see module docstring)."""
    if db_path is not None:
        return Path(db_path)
    from_env = os.environ.get(DB_PATH_ENV_VAR)
    return Path(from_env) if from_env else DEFAULT_DB_PATH


def get_connection(db_path: Optional[PathLike] = None) -> sqlite3.Connection:
    """Open a new connection with foreign keys ON and dict-like rows.

    ``isolation_level=None`` means Python will not open hidden
    transactions; :func:`transaction` controls them explicitly.
    The caller must close the connection (prefer :func:`connect`).
    """
    path = resolve_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")  # must be set on EVERY connection
    return conn


def _schema_exists(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'Customers'"
    ).fetchone()
    return row is not None


def _create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


# Columns of the ORIGINAL Appointments table (before 'Pending', notes and
# created_at were added to match the frontend). Used by the migration below.
_LEGACY_APPOINTMENT_COLUMNS = (
    "appointment_id, customer_id, service_id, staff_id, "
    "appointment_date, start_time, end_time, status"
)


def _appointments_table_is_current(conn: sqlite3.Connection) -> bool:
    """True when Appointments has the 'Pending' status, notes and created_at."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'Appointments'"
    ).fetchone()
    if row is None:
        return True  # nothing to migrate; _create_schema will create it
    sql = row["sql"] or ""
    return "'Pending'" in sql and "notes" in sql and "created_at" in sql


def _migrate_appointments(conn: sqlite3.Connection) -> None:
    """Upgrade an Appointments table created by the first version of the schema.

    SQLite cannot change a CHECK constraint in place, so the table is rebuilt:
    rename -> create new table -> copy every row -> drop the old table, all
    inside ONE transaction (any failure rolls everything back and no booking
    is lost). Existing rows keep their ids; notes become '' and created_at
    becomes the migration time.
    """
    script = (
        "BEGIN IMMEDIATE;\n"
        "ALTER TABLE Appointments RENAME TO Appointments_legacy;\n"
        "DROP INDEX IF EXISTS idx_appointments_customer;\n"
        "DROP INDEX IF EXISTS idx_appointments_staff_date;\n"
        "DROP INDEX IF EXISTS idx_no_double_booking;\n"
        + SCHEMA_PATH.read_text(encoding="utf-8")
        + f"\nINSERT INTO Appointments ({_LEGACY_APPOINTMENT_COLUMNS})\n"
        f"    SELECT {_LEGACY_APPOINTMENT_COLUMNS} FROM Appointments_legacy;\n"
        "DROP TABLE Appointments_legacy;\n"
        "COMMIT;\n"
    )
    try:
        conn.executescript(script)
    except sqlite3.Error:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def _ensure_schema(conn: sqlite3.Connection) -> None:
    """Create the tables on a new database, or upgrade an older one."""
    if not _schema_exists(conn):
        _create_schema(conn)
    elif not _appointments_table_is_current(conn):
        _migrate_appointments(conn)


def initialize_database(db_path: Optional[PathLike] = None) -> Path:
    """Create all tables if they do not exist yet (safe to call repeatedly).

    An existing database made by an older version of the schema is upgraded
    in place (no data is lost). Returns the path of the database file.
    """
    path = resolve_db_path(db_path)
    conn = get_connection(path)
    try:
        _ensure_schema(conn)
    except sqlite3.Error as exc:
        raise _translate_error(exc) from exc
    finally:
        conn.close()
    return path


def _translate_error(exc: sqlite3.Error) -> DatabaseError:
    """Convert a low-level sqlite3 error into one of our own exceptions."""
    message = str(exc)
    if isinstance(exc, sqlite3.IntegrityError):
        if "UNIQUE constraint failed" in message:
            where = message.split(":", 1)[-1].strip()
            return DuplicateRecordError(
                f"A record with the same unique value already exists ({where})."
            )
        if "FOREIGN KEY constraint failed" in message:
            return InvalidReferenceError(
                "The operation references a record that does not exist, or "
                "would remove a record that other records still depend on."
            )
        return DatabaseError(f"Data violates a database rule: {message}")
    return DatabaseError(f"Database error: {message}")


@contextmanager
def connect(db_path: Optional[PathLike] = None) -> Iterator[sqlite3.Connection]:
    """Context manager for READ operations: opens, yields, always closes.

    Creates the tables automatically if the database is brand new, and
    upgrades an older schema (see :func:`_migrate_appointments`).
    sqlite3 errors are re-raised as :class:`DatabaseError` subclasses.
    """
    conn = get_connection(db_path)
    try:
        _ensure_schema(conn)
        yield conn
    except sqlite3.Error as exc:
        raise _translate_error(exc) from exc
    finally:
        conn.close()


@contextmanager
def transaction(db_path: Optional[PathLike] = None) -> Iterator[sqlite3.Connection]:
    """Context manager for WRITE operations.

    Everything inside the ``with`` block is ONE all-or-nothing unit:
    committed when the block finishes normally, rolled back on any error.
    ``BEGIN IMMEDIATE`` locks the database for writing right away, which
    makes "check for conflicts, then insert" safe against two programs
    booking at the same moment.
    """
    with connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        else:
            conn.execute("COMMIT")


if __name__ == "__main__":
    created = initialize_database()
    print(f"Database ready at: {created}")

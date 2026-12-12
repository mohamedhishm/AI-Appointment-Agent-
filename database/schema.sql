-- =====================================================================
-- AI Appointment Booking Agent - SQLite schema
-- Safe to run many times: every statement uses IF NOT EXISTS.
-- NOTE: foreign key enforcement is a *per-connection* setting in SQLite.
-- It is switched on in database.py (PRAGMA foreign_keys = ON).
-- Formats: dates = 'YYYY-MM-DD', times = 'HH:MM' (24h), duration = minutes.
-- =====================================================================

-- ---------------------------------------------------------------------
-- Customers: people who book appointments.
-- Phone is the unique identifier the agent can use to recognise someone.
-- Email is optional (NULL allowed) but unique when present.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Customers (
    customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL CHECK (length(trim(name)) > 0),
    phone       TEXT NOT NULL UNIQUE CHECK (length(trim(phone)) > 0),
    email       TEXT UNIQUE CHECK (email IS NULL OR instr(email, '@') > 1)
);

-- ---------------------------------------------------------------------
-- Services: what can be booked. duration is in minutes.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Services (
    service_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    service_name TEXT NOT NULL UNIQUE CHECK (length(trim(service_name)) > 0),
    duration     INTEGER NOT NULL CHECK (duration > 0),
    price        REAL NOT NULL CHECK (price >= 0)
);

-- ---------------------------------------------------------------------
-- Staff: people who perform services.
-- working_hours format: 'HH:MM-HH:MM', e.g. '09:00-17:00'.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Staff (
    staff_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    working_hours TEXT NOT NULL CHECK (length(trim(working_hours)) > 0)
);

-- ---------------------------------------------------------------------
-- Appointments: one booking = customer + service + staff + time slot.
-- status follows the frontend vocabulary: Confirmed, Pending, Completed, Cancelled.
-- notes / created_at carry the frontend's `notes` and `created_at` fields.
-- ON DELETE RESTRICT: a customer/service/staff row that has appointments
-- cannot be deleted, so booking history is never orphaned.
-- Cancelling = status 'Cancelled' (the row is kept for history).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Appointments (
    appointment_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id      INTEGER NOT NULL
                     REFERENCES Customers (customer_id) ON DELETE RESTRICT,
    service_id       INTEGER NOT NULL
                     REFERENCES Services (service_id) ON DELETE RESTRICT,
    staff_id         INTEGER NOT NULL
                     REFERENCES Staff (staff_id) ON DELETE RESTRICT,
    appointment_date TEXT NOT NULL
                     CHECK (appointment_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    start_time       TEXT NOT NULL
                     CHECK (start_time GLOB '[0-2][0-9]:[0-5][0-9]'),
    end_time         TEXT NOT NULL
                     CHECK (end_time GLOB '[0-2][0-9]:[0-5][0-9]'),
    status           TEXT NOT NULL DEFAULT 'Confirmed'
                     CHECK (status IN ('Confirmed', 'Pending', 'Cancelled', 'Completed')),
    notes            TEXT NOT NULL DEFAULT '' CHECK (length(notes) <= 500),
    created_at       TEXT NOT NULL
                     DEFAULT (strftime('%Y-%m-%dT%H:%M', 'now', 'localtime')),
    CHECK (end_time > start_time)
);

-- Speeds up "history of customer X" and "schedule of staff Y on day Z".
CREATE INDEX IF NOT EXISTS idx_appointments_customer
    ON Appointments (customer_id, appointment_date);
CREATE INDEX IF NOT EXISTS idx_appointments_staff_date
    ON Appointments (staff_id, appointment_date);

-- Last line of defence against double booking: one staff member cannot
-- have two non-cancelled appointments starting at the same time.
-- (Overlap checks for different start times are done in repositories.py.)
CREATE UNIQUE INDEX IF NOT EXISTS idx_no_double_booking
    ON Appointments (staff_id, appointment_date, start_time)
    WHERE status <> 'Cancelled';

-- ---------------------------------------------------------------------
-- Customer_Preferences: the agent's long-term memory about a customer.
-- At most ONE row per customer (customer_id is UNIQUE).
-- preferred_staff and preferred_time are optional.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Customer_Preferences (
    preference_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id     INTEGER NOT NULL UNIQUE
                    REFERENCES Customers (customer_id) ON DELETE CASCADE,
    preferred_staff INTEGER
                    REFERENCES Staff (staff_id) ON DELETE SET NULL,
    preferred_time  TEXT
                    CHECK (preferred_time IN ('Morning', 'Afternoon', 'Evening'))
);

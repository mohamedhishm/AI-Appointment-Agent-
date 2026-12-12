# Database & Persistent Memory

SQLite storage for the beauty salon booking agent. Everything lives in the `database/` package. Other modules import it; nothing else touches SQLite directly.

```python
from database import add_customer, create_appointment, get_customer_preferences   # flat API
from database import repositories as repo                                         # same functions
from database import frontend_adapter as fa                                       # frontend-shaped data
```

The database file is `booking.db` in the project root (included in this package). To use another file, set the `BOOKING_DB_PATH` environment variable or pass `db_path=...` to any function. Tables are created automatically on first use.

## 1. Tables

| Table | Columns |
|---|---|
| **Customers** | `customer_id` PK · `name` · `phone` UNIQUE (normalised, e.g. `+201005557712`) · `email` UNIQUE, optional |
| **Services** | `service_id` PK · `service_name` UNIQUE · `duration` (minutes) · `price` |
| **Staff** | `staff_id` PK · `name` UNIQUE · `working_hours` (`'09:00-17:00'`) |
| **Appointments** | `appointment_id` PK · `customer_id` FK · `service_id` FK · `staff_id` FK · `appointment_date` (`YYYY-MM-DD`) · `start_time` / `end_time` (`HH:MM`) · `status` (`Confirmed` / `Pending` / `Completed` / `Cancelled`) · `notes` (≤ 500 chars, default `''`) · `created_at` (`YYYY-MM-DDTHH:MM`, automatic) |
| **Customer_Preferences** | `preference_id` PK · `customer_id` FK UNIQUE · `preferred_staff` FK, optional · `preferred_time` (`Morning` / `Afternoon` / `Evening`), optional |

```text
Customers 1 ──< Appointments >── 1 Services
                     └──────────>── 1 Staff
Customers 1 ──── 0..1 Customer_Preferences >── 0..1 Staff (preferred_staff)
```
## 1.1 Database Relationship Diagram

The following ER diagram illustrates the database tables and their relationships.

![Database ER Diagram](database-erd.png)

* Customers, services and staff that have appointments cannot be deleted (`ON DELETE RESTRICT`), so history is never orphaned.
* Deleting a customer deletes their preferences (`CASCADE`); deleting a staff member clears `preferred_staff` (`SET NULL`).
* Foreign keys are enforced on every connection opened by this package (`PRAGMA foreign_keys = ON` in `database/database.py`). SQLite makes this a per-connection setting, so a tool that opens `booking.db` directly (a raw `sqlite3.connect()` or a database browser) must switch it on itself.
* A staff member cannot have two overlapping non-cancelled appointments: checked inside one write transaction, plus a unique index on `(staff_id, appointment_date, start_time)` as a last line of defence.
* **Cancelling keeps the row** (`status = 'Cancelled'`); cancelled slots can be booked again.

## 2. Public functions

All functions take an optional keyword-only `db_path`. Records are plain `dict`s; `get_*` returns `None` / `[]` when nothing is found.

| Area | Functions |
|---|---|
| Customers | `add_customer(name, phone, email=None)` · `get_customer(id)` · `get_customer_by_phone(phone)` · `get_customers()` · `update_customer(id, name=, phone=, email=)` · `delete_customer(id)` |
| Services | `add_service(name, duration, price)` · `get_services()` · `get_service(id)` · `update_service(id, service_name=, duration=, price=)` · `delete_service(id)` |
| Staff | `add_staff(name, working_hours)` · `get_staff()` · `get_staff_member(id)` · `update_staff(id, name=, working_hours=)` · `delete_staff(id)` |
| Appointments | `create_appointment(customer_id, service_id, staff_id, date, start_time, end_time=None, status="Confirmed", notes="")` · `get_appointment(id)` · `get_appointments(customer_id=, staff_id=, appointment_date=, status=)` · `update_appointment(id, service_id=, staff_id=, appointment_date=, start_time=, end_time=, status=, notes=)` · `cancel_appointment(id)` · `delete_appointment(id)` |
| Memory | `get_customer_history(customer_id, include_cancelled=True)` · `save_customer_preferences(customer_id, preferred_staff=, preferred_time=)` · `get_customer_preferences(customer_id)` · `infer_preferences_from_history(customer_id)` · `update_preferences_from_history(customer_id)` |

Appointment record: `appointment_id, customer_id, customer_name, service_id, service_name, staff_id, staff_name, appointment_date, start_time, end_time, status, notes, created_at`.

Errors (all subclasses of `DatabaseError`, never `sqlite3` errors): `RecordNotFoundError`, `DuplicateRecordError`, `InvalidReferenceError`, `AppointmentConflictError`, `InvalidOperationError`. Bad input raises `ValueError`.

**Added during the frontend integration (all backward compatible):** the `Pending` status, the `notes` and `created_at` fields, the optional `notes` argument of `create_appointment` / `update_appointment`, and the functions `get_customers`, `update_service`, `update_staff`, `delete_customer`, `delete_service`, `delete_staff`, `delete_appointment`. No existing function, argument or key was renamed or removed.

## 3. Frontend compatibility

| Frontend (`frontend/api_client.py`, mock data) | Database |
|---|---|
| id `"APT-1008"` | `appointment_id = 8` (rule: `APT-(1000 + id)`) |
| `customer_name`, `email`, `phone` | stored on **Customers** (phone shown as `+20 100 555 7712`) |
| `service` (name), `duration`, `price` | **Services** by name; duration is `end_time − start_time` |
| `date`, `time` | `appointment_date`, `start_time` |
| `status` (4 values) | `status` (same 4 values) |
| `notes`, `created_at` | `notes`, `created_at` |
| *(none)* | `staff_id`: the frontend has no staff concept |

`database/frontend_adapter.py` performs this translation (`get_frontend_appointments`, `get_frontend_appointment`, `create_frontend_appointment`, `update_frontend_appointment`, `cancel_frontend_appointment`). It has no HTTP code. The backend can call it from its endpoints and map the database exceptions to status codes, for example `AppointmentConflictError` → 409, `RecordNotFoundError` → 404, `ValueError` → 400.

`create_frontend_appointment` chooses a staff member when none is given: the customer's **preferred staff member first** (persistent memory), then the others, considering only staff whose working hours cover the slot and who are free.

### Service catalogue: six services, not five

The database contains **6 services instead of 5**. The sixth service, **Consultation** (30 min, price 0), was intentionally added for compatibility with the frontend service catalogue. The frontend catalogue (`frontend/services/mock_data.py`, not part of this package) has six services and the UI accepts only those names, so the database seeds all six with the frontend's own durations and prices: Haircut 45 min / 25, Hair Styling 60 / 40, Beard Trim 30 / 15, Facial Treatment 60 / 55, Massage 90 / 70, Consultation 30 / 0. Nothing was deleted to force five. No test in this package compares the two catalogues, because the frontend is not included; if either side changes, the other must be changed by hand.

If the instructor strictly requires exactly five services, the team must change **both** sides together (remove the service from `SERVICES` in `mock_data.py` and in `database/seed_data.py`, and drop the sample appointments that use it). Removing it from the database alone would make the UI offer a service that cannot be booked.

## 4. Sample data (`python -m database.seed_data`)

The seed script creates the data below. The included `booking.db` contains this seed data plus one additional, manually created test customer (see "Additional test customer" under the table).

| Table | Seed data | Actual `booking.db` total | Notes |
|---|---|---|---|
| Customers | 20 | 21 | seed: the frontend's 17 sample customers plus 3 (Heba Wael, Mostafa Saeed, Aya Gamal); total includes the test customer "Persistence Test" |
| Services | 6 | 6 | the frontend's six services, including Consultation (see section 3) |
| Staff | 3 | 3 | Nadine Farouk 09:00–17:00, Tamer Shawky 10:00–18:00, Reem Abdallah 09:00–18:00 (inside the salon's 09:00–18:00 opening hours) |
| Appointments | 15 | 15 | the frontend's APT-1001 … APT-1015 with the same services, statuses and notes; dates are relative to the day of seeding, like the frontend |
| Customer_Preferences | 9 | 9 | one has a preferred time only (no preferred staff member) |

**Additional test customer (not seed data).** `booking.db` contains one customer that `seed_data.py` does not create: **"Persistence Test"** (`customer_id` 21, phone `+201000000001`, email `persistence@test.com`). It was created manually to verify that customer data persists after closing and reopening Python, and it is kept as evidence of that test. It has no appointments and no preferences. Counting: 20 seeded customers + 1 manually created test customer = 21 customers in the database. Re-running the seed script neither adds nor removes this customer.

Appointment statuses in the sample data: 6 Completed, 5 Confirmed, 2 Pending, 2 Cancelled (both Confirmed and Cancelled bookings are present).

Safe to run repeatedly: customers, services, staff and preferences are matched by a natural key; appointments are seeded only into an **empty** Appointments table because their dates move with "today". Running the seed on the included `booking.db` therefore adds nothing.

## 5. Existing databases are upgraded automatically

A `booking.db` created by the first version of the schema (no `Pending`, no `notes`, no `created_at`) is rebuilt on first use inside one transaction. All rows and ids are kept; `notes` becomes `''`. Tested in `tests/test_database.py` section 17.

## 6. Tests

```powershell
python -m pytest -v
```

| File | Covers |
|---|---|
| `tests/test_database.py` | 106 tests: repositories, validation, constraints, foreign keys, transactions, booking history, preferences, persistence after reopening, seed data, migration of an older schema |

`database/frontend_adapter.py` has no automated tests in this package.

Every test uses a temporary database file; `booking.db` is never touched by the tests.

## 7. Open points for the backend developer

1. **Working hours are not enforced by `create_appointment`.** The repository only prevents overlaps. `create_frontend_appointment` enforces working hours when it picks the staff member itself, but not when `staff_id` is given. Decide where the rule lives.
2. **Availability / slots (`GET /availability`) is not implemented here.** Build it from `get_staff()` (working hours) and `get_appointments(staff_id=…, appointment_date=…)`.
3. **Statistics (`GET /dashboard/statistics`) is not implemented here.** All inputs are available via `get_frontend_appointments()`.
4. **Cancel reason is not stored.** `cancel_frontend_appointment(id, reason)` accepts it for API compatibility; add a column if it is needed.
5. **Frontend requires an email; the database allows none** (one seed customer, Mostafa Saeed, has none; it is returned as `""`).
6. **Past dates are accepted by the database** (needed for history and seed data). The "today or later" rule belongs in the backend validation, as in the frontend mock.
7. **Alternatives on conflict** (`SlotUnavailableError.alternatives`) must be computed by the backend (see 2); the database only raises `AppointmentConflictError`.
8. `create_frontend_appointment` creates the customer before the appointment, so a conflict leaves a new customer without a booking. That is harmless, but call it inside your own transaction scope if you prefer otherwise.
9. `BOOKING_DB_PATH` is read from the process environment. Call `load_dotenv()` before the first database call if it is set in `.env`.
10. SQLite allows one writer at a time (a busy writer waits up to 10 s). Fine for this project; run the backend as a single process or accept the wait.

Behaviours of the current implementation that other modules should know about:

11. **Phone numbers are normalised only by removing spaces, dashes, dots and brackets.** `+20 100 555 7712` becomes `+201005557712`, but a local number such as `01005557712` is stored as typed and does not match `+201005557712` in `get_customer_by_phone`. Send numbers with the `+` country code, or normalise them before calling the database.
12. **IDs must be real positive integers.** `get_customer('8')` or `get_customer(8.0)` raises `ValueError`; convert IDs with `int()` first.
13. **`update_appointment` can change the status of a `Completed` appointment** (for example to `Cancelled` or `Pending`), whereas `cancel_appointment` refuses to cancel a `Completed` appointment. Only `Cancelled` appointments are locked against `update_appointment`.
14. **A wrong database path creates a new, empty database** instead of raising an error (`BOOKING_DB_PATH` or `db_path`), so a typo shows up as "no customers, no services". Check the path if the data looks empty.
15. **Email cannot be cleared** with `update_customer`, and a stored preference cannot be reset to empty with `save_customer_preferences` (a value of `None` means "keep the stored value").
16. **A customer's own overlapping appointments are not checked**, only the staff member's availability.

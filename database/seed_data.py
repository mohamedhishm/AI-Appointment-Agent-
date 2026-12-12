"""Populate the database with realistic sample data for the beauty salon.

Run from the project root:   python -m database.seed_data

The data follows the conventions of the GitHub frontend
(``frontend/services/mock_data.py``): same service names, durations and
prices, the same customers, the same status mix (Confirmed / Pending /
Completed / Cancelled) and appointment dates relative to today, so the demo
always shows past, present and future bookings.

Totals after seeding a fresh database
    20 customers - 6 services - 3 staff - 15 appointments - 9 preferences

Why 6 services and not 5?  The frontend catalogue has six services and the
UI validates against exactly those names. Seeding all six guarantees that
every service the UI can send exists in the database. Nothing was dropped to
reach a count. ``tests/test_database_integration.py`` fails if this catalogue
and the frontend catalogue ever drift apart.

Safe to run many times:
    * customers, services, staff and preferences are looked up by a natural
      key (phone, name) and only inserted when missing;
    * appointments use dates relative to today, so they are only seeded into
      an EMPTY Appointments table (re-running never duplicates or shifts them).
Uses only repository functions - no raw SQL.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

from database import repositories as repo
from database.database import PathLike, initialize_database

# (name, phone, email) - the first 17 are the frontend's sample customers.
# Phones are written as stored in the database (normalised, no spaces).
CUSTOMERS: List[Tuple[str, str, Optional[str]]] = [
    ("Sarah Johnson", "+201002345678", "sarah.johnson@example.com"),
    ("Omar Khaled", "+201014452210", "omar.khaled@example.com"),
    ("Layla Hassan", "+201027789034", "layla.hassan@example.com"),
    ("Youssef Adel", "+201063321188", "youssef.adel@example.com"),
    ("Nour Ibrahim", "+201092207761", "nour.ibrahim@example.com"),
    ("Karim Mostafa", "+201009914432", "karim.mostafa@example.com"),
    ("Hana Samir", "+201118845520", "hana.samir@example.com"),
    ("Ahmed Fathy", "+201005557712", "ahmed.fathy@example.com"),  # chat profile
    ("Mariam El-Sayed", "+201223109987", "mariam.elsayed@example.com"),
    ("John Carter", "+201284472299", "john.carter@example.com"),
    ("Farida Nabil", "+201006623311", "farida.nabil@example.com"),
    ("Ziad Ramadan", "+201159034471", "ziad.ramadan@example.com"),
    ("Salma Youssef", "+201015508834", "salma.youssef@example.com"),
    ("Dina Mahmoud", "+201066407712", "dina.mahmoud@example.com"),
    ("Yara Ali", "+201097715523", "yara.ali@example.com"),
    ("Ali Mansour", "+201228841176", "ali.mansour@example.com"),
    ("Rana Hossam", "+201283306642", "rana.hossam@example.com"),
    # Three extra customers to reach the required 20 (no bookings yet).
    ("Heba Wael", "+201004103385", "heba.wael@example.com"),
    ("Mostafa Saeed", "+201117029048", None),
    ("Aya Gamal", "+201226591403", "aya.gamal@example.com"),
]

# (service_name, duration_minutes, price) - identical to frontend SERVICES.
SERVICES: List[Tuple[str, int, float]] = [
    ("Haircut", 45, 25.00),
    ("Hair Styling", 60, 40.00),
    ("Beard Trim", 30, 15.00),
    ("Facial Treatment", 60, 55.00),
    ("Massage", 90, 70.00),
    ("Consultation", 30, 0.00),
]

# (name, working_hours) -> staff ids 1, 2, 3 on a fresh database.
# Hours stay inside the salon's opening hours (09:00-18:00) used by the
# frontend. Names are chosen NOT to clash with any customer name.
STAFF: List[Tuple[str, str]] = [
    ("Nadine Farouk", "09:00-17:00"),   # hair stylist
    ("Tamer Shawky", "10:00-18:00"),    # barber
    ("Reem Abdallah", "09:00-18:00"),   # skin care and massage therapist
]

# (customer_phone, service_name, staff_name, day_offset_from_today, start, status, notes)
# These are the frontend's sample appointments APT-1001 ... APT-1015, in the
# same order, so the database id n maps to the frontend id APT-(1000 + n).
APPOINTMENTS: List[Tuple[str, str, str, int, str, str, str]] = [
    ("+201002345678", "Haircut", "Nadine Farouk", -8, "10:00", "Completed", "Prefers a short cut."),
    ("+201014452210", "Hair Styling", "Nadine Farouk", -7, "14:00", "Completed", "Wedding preparation."),
    ("+201027789034", "Beard Trim", "Tamer Shawky", -6, "11:30", "Completed", ""),
    ("+201063321188", "Facial Treatment", "Reem Abdallah", -4, "16:00", "Cancelled", "Customer had a schedule conflict."),
    ("+201092207761", "Massage", "Reem Abdallah", -3, "12:00", "Completed", "Requested a soft pressure massage."),
    ("+201009914432", "Consultation", "Nadine Farouk", -2, "09:30", "Completed", "Asked about skin care products."),
    ("+201118845520", "Haircut", "Tamer Shawky", -1, "15:00", "Completed", ""),
    ("+201005557712", "Haircut", "Nadine Farouk", 0, "11:00", "Confirmed", "Regular customer."),
    ("+201223109987", "Massage", "Reem Abdallah", 0, "14:30", "Confirmed", ""),
    ("+201284472299", "Beard Trim", "Tamer Shawky", 0, "17:00", "Pending", "Wait for customer confirmation."),
    ("+201006623311", "Hair Styling", "Nadine Farouk", 1, "10:00", "Confirmed", "Wants a braided style."),
    ("+201159034471", "Haircut", "Tamer Shawky", 1, "13:00", "Cancelled", "Customer cancelled by phone."),
    ("+201015508834", "Consultation", "Nadine Farouk", 2, "09:00", "Confirmed", ""),
    ("+201005557712", "Massage", "Reem Abdallah", 2, "16:00", "Pending", "Prefers a late afternoon time."),
    ("+201066407712", "Facial Treatment", "Reem Abdallah", 3, "12:30", "Confirmed", "Sensitive skin."),
]

# (customer_phone, preferred_staff_name, preferred_time)
PREFERENCES: List[Tuple[str, Optional[str], Optional[str]]] = [
    ("+201005557712", "Reem Abdallah", "Afternoon"),   # Ahmed Fathy (matches his history)
    ("+201002345678", "Nadine Farouk", "Morning"),     # Sarah Johnson
    ("+201014452210", "Nadine Farouk", "Afternoon"),   # Omar Khaled
    ("+201027789034", "Tamer Shawky", "Morning"),      # Layla Hassan
    ("+201092207761", "Reem Abdallah", "Afternoon"),   # Nour Ibrahim
    ("+201118845520", "Tamer Shawky", "Afternoon"),    # Hana Samir
    ("+201223109987", "Reem Abdallah", "Afternoon"),   # Mariam El-Sayed
    ("+201006623311", "Nadine Farouk", "Morning"),     # Farida Nabil
    ("+201015508834", None, "Morning"),                # Salma Youssef (time only)
]


def seed_database(
    db_path: Optional[PathLike] = None, *, today: Optional[date] = None
) -> Dict[str, int]:
    """Insert the sample data; returns how many NEW rows were added per table.

    ``today`` fixes the date that the relative appointment dates are counted
    from (default: the real today); tests use it for repeatable results.
    Running it a second time returns all zeros.
    """
    initialize_database(db_path)
    today = today or date.today()
    added = {"customers": 0, "services": 0, "staff": 0, "appointments": 0, "preferences": 0}

    # --- customers (natural key: phone) -------------------------------
    customer_ids: Dict[str, int] = {}
    for name, phone, email in CUSTOMERS:
        existing = repo.get_customer_by_phone(phone, db_path=db_path)
        if existing is None:
            existing = repo.add_customer(name, phone, email, db_path=db_path)
            added["customers"] += 1
        customer_ids[phone] = existing["customer_id"]

    # --- services (natural key: name) ---------------------------------
    service_by_name = {s["service_name"]: s for s in repo.get_services(db_path=db_path)}
    for name, duration, price in SERVICES:
        if name not in service_by_name:
            service_by_name[name] = repo.add_service(name, duration, price, db_path=db_path)
            added["services"] += 1

    # --- staff (natural key: name) ------------------------------------
    staff_by_name = {s["name"]: s for s in repo.get_staff(db_path=db_path)}
    for name, hours in STAFF:
        if name not in staff_by_name:
            staff_by_name[name] = repo.add_staff(name, hours, db_path=db_path)
            added["staff"] += 1

    # --- appointments (only into an empty table, see module docstring) --
    if not repo.get_appointments(db_path=db_path):
        for phone, service_name, staff_name, offset, start, status, notes in APPOINTMENTS:
            repo.create_appointment(
                customer_id=customer_ids[phone],
                service_id=service_by_name[service_name]["service_id"],
                staff_id=staff_by_name[staff_name]["staff_id"],
                appointment_date=today + timedelta(days=offset),
                start_time=start,
                status=status,
                notes=notes,
                db_path=db_path,
            )
            added["appointments"] += 1

    # --- preferences (only for customers who have none yet, so re-running
    #     never overwrites preferences that were changed later) ----------
    for phone, staff_name, preferred_time in PREFERENCES:
        customer_id = customer_ids[phone]
        if repo.get_customer_preferences(customer_id, db_path=db_path) is not None:
            continue
        staff_id = staff_by_name[staff_name]["staff_id"] if staff_name else None
        repo.save_customer_preferences(
            customer_id, preferred_staff=staff_id,
            preferred_time=preferred_time, db_path=db_path,
        )
        added["preferences"] += 1

    return added


if __name__ == "__main__":
    result = seed_database()
    print("New rows added:", result)

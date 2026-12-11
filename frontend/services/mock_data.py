"""Reusable sample data for Mock Mode.

All values in this module are demonstration data. Appointment dates are built
relative to today, so the demo always shows past, present and future bookings.

The module has no Streamlit dependency, so the mock service, the API client and
the tests can all import it.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

# Service catalogue shared by the UI, the mock booking service and the chat agent.
SERVICES: dict[str, dict] = {
    "Haircut": {
        "duration": 45,
        "price": 25.0,
        "description": "Cut and finish with a senior stylist.",
    },
    "Hair Styling": {
        "duration": 60,
        "price": 40.0,
        "description": "Wash, blow-dry and finishing style.",
    },
    "Beard Trim": {
        "duration": 30,
        "price": 15.0,
        "description": "Shape and trim with a razor finish.",
    },
    "Facial Treatment": {
        "duration": 60,
        "price": 55.0,
        "description": "Deep cleansing facial with a short massage.",
    },
    "Massage": {
        "duration": 90,
        "price": 70.0,
        "description": "Full body relaxation massage.",
    },
    "Consultation": {
        "duration": 30,
        "price": 0.0,
        "description": "Short advice session with a specialist.",
    },
}

SERVICE_NAMES: list[str] = list(SERVICES)

STATUSES: tuple[str, ...] = ("Confirmed", "Pending", "Completed", "Cancelled")

# Statuses that block a time slot for new bookings.
BLOCKING_STATUSES: tuple[str, ...] = ("Confirmed", "Pending")

OPENING_TIME = time(9, 0)
CLOSING_TIME = time(18, 0)
SLOT_MINUTES = 30

# Default customer profile used by the chat assistant in Mock Mode.
DEFAULT_CUSTOMER: dict[str, str] = {
    "name": "Ahmed Fathy",
    "email": "ahmed.fathy@example.com",
    "phone": "+20 100 555 7712",
}

# (number, name, email, phone, service, day offset from today, time, status, notes)
_SAMPLE_ROWS: list[tuple] = [
    (1001, "Sarah Johnson", "sarah.johnson@example.com", "+20 100 234 5678",
     "Haircut", -8, "10:00", "Completed", "Prefers a short cut."),
    (1002, "Omar Khaled", "omar.khaled@example.com", "+20 101 445 2210",
     "Hair Styling", -7, "14:00", "Completed", "Wedding preparation."),
    (1003, "Layla Hassan", "layla.hassan@example.com", "+20 102 778 9034",
     "Beard Trim", -6, "11:30", "Completed", ""),
    (1004, "Youssef Adel", "youssef.adel@example.com", "+20 106 332 1188",
     "Facial Treatment", -4, "16:00", "Cancelled", "Customer had a schedule conflict."),
    (1005, "Nour Ibrahim", "nour.ibrahim@example.com", "+20 109 220 7761",
     "Massage", -3, "12:00", "Completed", "Requested a soft pressure massage."),
    (1006, "Karim Mostafa", "karim.mostafa@example.com", "+20 100 991 4432",
     "Consultation", -2, "09:30", "Completed", "Asked about skin care products."),
    (1007, "Hana Samir", "hana.samir@example.com", "+20 111 884 5520",
     "Haircut", -1, "15:00", "Completed", ""),
    (1008, "Ahmed Fathy", "ahmed.fathy@example.com", "+20 100 555 7712",
     "Haircut", 0, "11:00", "Confirmed", "Regular customer."),
    (1009, "Mariam El-Sayed", "mariam.elsayed@example.com", "+20 122 310 9987",
     "Massage", 0, "14:30", "Confirmed", ""),
    (1010, "John Carter", "john.carter@example.com", "+20 128 447 2299",
     "Beard Trim", 0, "17:00", "Pending", "Wait for customer confirmation."),
    (1011, "Farida Nabil", "farida.nabil@example.com", "+20 100 662 3311",
     "Hair Styling", 1, "10:00", "Confirmed", "Wants a braided style."),
    (1012, "Ziad Ramadan", "ziad.ramadan@example.com", "+20 115 903 4471",
     "Haircut", 1, "13:00", "Cancelled", "Customer cancelled by phone."),
    (1013, "Salma Youssef", "salma.youssef@example.com", "+20 101 550 8834",
     "Consultation", 2, "09:00", "Confirmed", ""),
    (1014, "Ahmed Fathy", "ahmed.fathy@example.com", "+20 100 555 7712",
     "Massage", 2, "16:00", "Pending", "Prefers a late afternoon time."),
    (1015, "Dina Mahmoud", "dina.mahmoud@example.com", "+20 106 640 7712",
     "Facial Treatment", 3, "12:30", "Confirmed", "Sensitive skin."),
    (1016, "Yara Ali", "yara.ali@example.com", "+20 109 771 5523",
     "Haircut", 3, "15:00", "Cancelled", "Customer rescheduled by phone."),
    (1017, "Ali Mansour", "ali.mansour@example.com", "+20 122 884 1176",
     "Hair Styling", 4, "11:00", "Confirmed", ""),
    (1018, "Rana Hossam", "rana.hossam@example.com", "+20 128 330 6642",
     "Beard Trim", 5, "10:30", "Pending", "New customer."),
]


def get_slots() -> list[str]:
    """Return every bookable start time as "HH:MM" (09:00 to 17:30)."""
    slots: list[str] = []
    cursor = datetime.combine(date.today(), OPENING_TIME)
    end = datetime.combine(date.today(), CLOSING_TIME)
    while cursor < end:
        slots.append(cursor.strftime("%H:%M"))
        cursor += timedelta(minutes=SLOT_MINUTES)
    return slots


def get_service_duration(service: str) -> int:
    """Duration in minutes for a service, or the default slot length."""
    return SERVICES.get(service, {}).get("duration", SLOT_MINUTES)


def get_service_price(service: str) -> float:
    """Price for a service, or 0.0 for an unknown service."""
    return float(SERVICES.get(service, {}).get("price", 0.0))


def build_sample_appointments(today: date | None = None) -> list[dict]:
    """Build the sample appointment list. Ids and data stay consistent."""
    today = today or date.today()
    now = datetime.now()
    appointments: list[dict] = []

    for index, row in enumerate(_SAMPLE_ROWS):
        number, name, email, phone, service, offset, start, status, notes = row
        appointment_day = today + timedelta(days=offset)
        appointments.append(
            {
                "id": f"APT-{number}",
                "customer_name": name,
                "email": email,
                "phone": phone,
                "service": service,
                "date": appointment_day.isoformat(),
                "time": start,
                "duration": get_service_duration(service),
                "price": get_service_price(service),
                "status": status,
                "notes": notes,
                "created_at": (now - timedelta(days=len(_SAMPLE_ROWS) - index)).isoformat(
                    timespec="minutes"
                ),
            }
        )

    return appointments

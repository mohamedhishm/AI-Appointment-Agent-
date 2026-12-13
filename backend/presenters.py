"""Convert repository appointment dicts into the frontend/API appointment object."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from database.frontend_adapter import appointment_id_to_frontend, format_phone_for_frontend

from backend.repository import BookingRepository
from backend.time_utils import minutes

Record = dict[str, Any]


def to_public_appointment(record: Record, store: BookingRepository) -> Record:
    customer = store.get_customer(record["customer_id"]) or {}
    service = store.get_service(record["service_id"]) or {}
    duration = minutes(record["end_time"]) - minutes(record["start_time"])
    return {
        "id": appointment_id_to_frontend(record["appointment_id"]),
        "appointment_id": record["appointment_id"],
        "customer_id": record["customer_id"],
        "staff_id": record["staff_id"],
        "staff_name": record.get("staff_name", ""),
        "customer_name": record.get("customer_name") or customer.get("name", ""),
        "email": customer.get("email") or "",
        "phone": format_phone_for_frontend(customer.get("phone", "")),
        "service": record.get("service_name") or service.get("service_name", ""),
        "date": record["appointment_date"],
        "time": record["start_time"],
        "duration": duration,
        "price": float(service.get("price", 0.0)),
        "status": record["status"],
        "notes": record.get("notes", ""),
        "created_at": record.get("created_at", ""),
    }


def dashboard_statistics(store: BookingRepository, today: date | None = None) -> dict:
    today = today or date.today()
    appointments = [to_public_appointment(item, store) for item in store.get_appointments()]
    now = datetime.combine(today, datetime.min.time())
    status_counts = {"Confirmed": 0, "Pending": 0, "Completed": 0, "Cancelled": 0}
    for item in appointments:
        if item["status"] in status_counts:
            status_counts[item["status"]] += 1

    def is_upcoming(item: dict) -> bool:
        if item["status"] not in {"Confirmed", "Pending"}:
            return False
        try:
            start = datetime.fromisoformat(f"{item['date']}T{item['time']}")
        except ValueError:
            return False
        return start >= now

    upcoming_items = sorted(
        [item for item in appointments if is_upcoming(item)],
        key=lambda item: (item["date"], item["time"]),
    )
    recent = sorted(appointments, key=lambda item: str(item.get("created_at", "")), reverse=True)[:6]
    return {
        "total": len(appointments),
        "upcoming": len(upcoming_items),
        "confirmed": status_counts["Confirmed"],
        "cancelled": status_counts["Cancelled"],
        "pending": status_counts["Pending"],
        "completed": status_counts["Completed"],
        "today": len([item for item in appointments if item["date"] == today.isoformat()]),
        "status_counts": status_counts,
        "recent": recent,
        "upcoming_list": upcoming_items[:6],
    }

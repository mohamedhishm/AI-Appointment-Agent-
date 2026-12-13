"""Booking, reschedule, cancel, validation and HTTP endpoints."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from backend.config import SalonConfig
from backend.errors import NotFound, SlotUnavailable, ValidationFailed
from backend.main import create_app
from backend.repository import InMemoryBookingRepository, SqliteBookingRepository
from backend.services.booking import book_appointment, cancel_appointment, reschedule_appointment
from database.database import initialize_database

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=ZoneInfo("Africa/Cairo"))
SALON = SalonConfig()
DAY = "2026-12-20"


@pytest.fixture
def store():
    repo = InMemoryBookingRepository()
    repo.seed_service("Haircut", 60, 25.0)
    repo.seed_staff("Nadine Farouk", "09:00-17:00")
    repo.seed_customer("Ahmed Hassan", "+201001234501", "ahmed@example.com")
    return repo


def _ids(store):
    return {
        "service_id": store.get_services()[0]["service_id"],
        "staff_id": store.get_staff()[0]["staff_id"],
        "customer_id": next(iter(store.customers)),
    }


def _book(store, start="15:00", **extra):
    ids = _ids(store)
    return book_appointment(
        store,
        service_id=ids["service_id"],
        staff_id=ids["staff_id"],
        customer_id=ids["customer_id"],
        appointment_date=DAY,
        start_time=start,
        salon=SALON,
        clock=lambda: NOW,
        **extra,
    )


def test_book_available_slot(store):
    record = _book(store, "15:00")
    assert record["status"] == "Confirmed"
    assert record["start_time"] == "15:00"
    assert record["end_time"] == "16:00"
    assert store.get_appointment(record["appointment_id"]) is not None


def test_book_overlapping_slot_rejected(store):
    _book(store, "15:00")
    with pytest.raises(SlotUnavailable) as exc:
        _book(store, "15:30")
    assert exc.value.alternatives


def test_reschedule_existing_appointment(store):
    booked = _book(store, "10:00")
    moved = reschedule_appointment(
        store,
        booked["appointment_id"],
        appointment_date=DAY,
        start_time="14:00",
        salon=SALON,
        clock=lambda: NOW,
    )
    assert moved["start_time"] == "14:00"
    assert store.get_appointment(booked["appointment_id"])["start_time"] == "14:00"


def test_reschedule_missing_appointment(store):
    with pytest.raises(NotFound):
        reschedule_appointment(store, 999, start_time="14:00", salon=SALON, clock=lambda: NOW)


def test_cancel_then_rebook_same_slot(store):
    booked = _book(store, "15:00")
    cancelled = cancel_appointment(store, booked["appointment_id"])
    assert cancelled["status"] == "Cancelled"
    again = _book(store, "15:00")
    assert again["status"] == "Confirmed"
    assert again["appointment_id"] != booked["appointment_id"]


def test_cancel_missing_appointment(store):
    with pytest.raises(NotFound):
        cancel_appointment(store, 999)


def test_cannot_book_in_the_past(store):
    ids = _ids(store)
    with pytest.raises(SlotUnavailable):
        book_appointment(
            store,
            service_id=ids["service_id"],
            staff_id=ids["staff_id"],
            customer_id=ids["customer_id"],
            appointment_date="2026-12-01",
            start_time="15:00",
            salon=SALON,
            clock=lambda: NOW,
        )


def test_cannot_book_outside_hours(store):
    ids = _ids(store)
    with pytest.raises((SlotUnavailable, ValidationFailed)):
        book_appointment(
            store,
            service_id=ids["service_id"],
            staff_id=ids["staff_id"],
            customer_id=ids["customer_id"],
            appointment_date=DAY,
            start_time="19:00",
            salon=SALON,
            clock=lambda: NOW,
        )


def test_invalid_customer_payload(store):
    ids = _ids(store)
    with pytest.raises(ValidationFailed) as exc:
        book_appointment(
            store,
            service_id=ids["service_id"],
            staff_id=ids["staff_id"],
            customer_name="A",
            phone="12",
            email="not-an-email",
            appointment_date=DAY,
            start_time="11:00",
            salon=SALON,
            clock=lambda: NOW,
        )
    assert "customer_name" in exc.value.fields
    assert "phone" in exc.value.fields


def test_sqlite_repository_persists_booking(tmp_path):
    path = tmp_path / "booking.db"
    initialize_database(path)
    sqlite = SqliteBookingRepository(path)
    customer = sqlite.add_customer("Sara", "+201009998887", "sara@example.com")
    service = sqlite.get_services()
    assert service == []
    from database import repositories as repo

    svc = repo.add_service("Haircut", 60, 25, db_path=path)
    staff = repo.add_staff("Nadine Farouk", "09:00-17:00", db_path=path)
    sqlite = SqliteBookingRepository(path)
    record = book_appointment(
        sqlite,
        service_id=svc["service_id"],
        staff_id=staff["staff_id"],
        customer_id=customer["customer_id"],
        appointment_date=DAY,
        start_time="11:00",
        salon=SALON,
        clock=lambda: NOW,
    )
    reloaded = SqliteBookingRepository(path)
    found = reloaded.get_appointment(record["appointment_id"])
    assert found is not None
    assert found["start_time"] == "11:00"


@pytest.fixture
def client(store):
    app = create_app()
    app.state.repository = store
    app.state.clock = lambda: NOW
    app.state.salon = SALON
    return TestClient(app)


def test_get_services(client):
    response = client.get("/services")
    assert response.status_code == 200
    names = [item["service_name"] for item in response.json()]
    assert "Haircut" in names


def test_api_book_available(client, store):
    ids = _ids(store)
    response = client.post(
        "/appointments",
        json={
            "customer_id": ids["customer_id"],
            "service_id": ids["service_id"],
            "staff_id": ids["staff_id"],
            "appointment_date": DAY,
            "start_time": "15:00",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "Confirmed"
    assert body["time"] == "15:00"
    assert body["id"].startswith("APT-")


def test_api_conflict_returns_409_with_alternatives(client, store):
    ids = _ids(store)
    first = client.post(
        "/appointments",
        json={
            "customer_id": ids["customer_id"],
            "service_id": ids["service_id"],
            "staff_id": ids["staff_id"],
            "date": DAY,
            "time": "15:00",
        },
    )
    assert first.status_code == 201
    second = client.post(
        "/appointments",
        json={
            "customer_id": ids["customer_id"],
            "service_id": ids["service_id"],
            "staff_id": ids["staff_id"],
            "date": DAY,
            "time": "15:30",
        },
    )
    assert second.status_code == 409
    payload = second.json()
    assert payload["detail"]
    assert isinstance(payload["alternatives"], list)
    assert payload["alternatives"]


def test_api_availability_alternatives(client, store):
    ids = _ids(store)
    _book(store, "15:00")
    response = client.get(
        "/availability",
        params={
            "date": DAY,
            "time": "15:00",
            "service_id": ids["service_id"],
            "staff_id": ids["staff_id"],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["available"] is False
    assert body["alternatives"]


def test_api_chat_asks_for_missing_availability_details(client):
    response = client.post(
        "/chat",
        json={
            "conversation_id": "a" * 32,
            "message": "Show me the open times.",
            "profile": {"name": "Ahmed Hassan", "phone": "+201001234501"},
        },
    )
    assert response.status_code == 200
    assert "which service" in response.json()["reply"].lower()
    assert response.json()["intent"] == "check_availability"


def test_api_chat_booking_is_saved_to_the_same_repository(client, store):
    response = client.post(
        "/chat",
        json={
            "conversation_id": "b" * 32,
            "message": "Book a haircut on December 20 at 11 AM.",
            "profile": {
                "name": "Ahmed Hassan",
                "email": "ahmed@example.com",
                "phone": "+201001234501",
            },
        },
    )
    assert response.status_code == 200
    assert "booked" in response.json()["reply"].lower()

    appointments = store.get_appointments()
    assert len(appointments) == 1
    assert appointments[0]["customer_id"] == _ids(store)["customer_id"]
    assert appointments[0]["appointment_date"] == "2026-12-20"
    assert appointments[0]["start_time"] == "11:00"


def test_api_chat_booking_persists_in_sqlite(tmp_path):
    from database import repositories as repo

    path = tmp_path / "chat.db"
    initialize_database(path)
    customer = repo.add_customer("Ahmed Hassan", "+201001234501", db_path=path)
    repo.add_service("Haircut", 60, 25.0, db_path=path)
    repo.add_staff("Nadine Farouk", "09:00-17:00", db_path=path)

    app = create_app()
    app.state.db_path = path
    app.state.clock = lambda: NOW
    with TestClient(app) as sqlite_client:
        response = sqlite_client.post(
            "/chat",
            json={
                "conversation_id": "c" * 32,
                "message": "Book a haircut on December 20 at 11 AM.",
                "profile": {
                    "name": "Ahmed Hassan",
                    "email": "ahmed@example.com",
                    "phone": "+201001234501",
                },
            },
        )

    assert response.status_code == 200
    persisted = SqliteBookingRepository(path).get_appointments(customer_id=customer["customer_id"])
    assert len(persisted) == 1
    assert persisted[0]["appointment_date"] == "2026-12-20"


def test_api_reschedule_and_cancel(client, store):
    booked = _book(store, "10:00")
    public_id = f"APT-{1000 + booked['appointment_id']}"
    moved = client.put(
        f"/appointments/{public_id}",
        json={"date": DAY, "time": "13:00"},
    )
    assert moved.status_code == 200
    assert moved.json()["time"] == "13:00"

    patched = client.patch(
        f"/appointments/{booked['appointment_id']}",
        json={"time": "14:00"},
    )
    assert patched.status_code == 200
    assert patched.json()["time"] == "14:00"

    cancelled = client.delete(f"/appointments/{public_id}")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "Cancelled"


def test_api_frontend_cancel_path(client, store):
    booked = _book(store, "11:00")
    response = client.post(
        f"/appointments/{booked['appointment_id']}/cancel",
        json={"reason": "Changed plans"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "Cancelled"


def test_api_past_and_outside_hours(client, store):
    ids = _ids(store)
    past = client.post(
        "/appointments",
        json={
            "customer_id": ids["customer_id"],
            "service_id": ids["service_id"],
            "staff_id": ids["staff_id"],
            "date": "2026-12-10",
            "time": "15:00",
        },
    )
    assert past.status_code == 409

    late = client.post(
        "/appointments",
        json={
            "customer_id": ids["customer_id"],
            "service_id": ids["service_id"],
            "staff_id": ids["staff_id"],
            "date": DAY,
            "time": "19:00",
        },
    )
    assert late.status_code in {400, 409}


def test_api_customer_history(client, store):
    booked = _book(store, "10:00")
    ids = _ids(store)
    response = client.get(f"/customers/{ids['customer_id']}/appointments")
    assert response.status_code == 200
    items = response.json()["appointments"]
    assert any(item["appointment_id"] == booked["appointment_id"] for item in items)


def test_docs_available(client):
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200

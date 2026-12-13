from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, status

from backend.config import Clock, SalonConfig
from backend.deps import get_clock, get_repository, get_salon
from backend.errors import NotFound, ValidationFailed
from backend.presenters import dashboard_statistics, to_public_appointment
from backend.repository import BookingRepository
from backend.schemas import (
    AppointmentCreateRequest,
    AppointmentUpdateRequest,
    CancelRequest,
    parse_path_appointment_id,
)
from backend.services.availability import check_availability, list_open_slots
from backend.services.booking import book_appointment, cancel_appointment, reschedule_appointment
from backend.services.validation import require_appointment

router = APIRouter(tags=["appointments"])


def _service_id_from_query(
    store: BookingRepository, service_id: Optional[int], service: Optional[str]
) -> Optional[int]:
    if service_id is not None:
        return service_id
    if service:
        found = store.find_service_by_name(service)
        if found is None:
            raise NotFound(f"No service named '{service}'.")
        return found["service_id"]
    return None


@router.get("/availability")
def get_availability(
    date: Optional[str] = Query(default=None, description="Day to check, YYYY-MM-DD"),
    appointment_date: Optional[str] = Query(default=None),
    start_time: Optional[str] = Query(default=None, description="Requested start, HH:MM"),
    time: Optional[str] = Query(default=None),
    service_id: Optional[int] = Query(default=None),
    service: Optional[str] = Query(default=None, description="Service name, e.g. Haircut"),
    staff_id: Optional[int] = Query(default=None),
    exclude_id: Optional[str] = Query(
        default=None,
        description="Appointment to ignore while rescheduling (id or APT-xxxx)",
    ),
    store: BookingRepository = Depends(get_repository),
    salon: SalonConfig = Depends(get_salon),
    clock: Clock = Depends(get_clock),
) -> dict:
    """Check a slot, or list every open start time for a date.

    With ``time``: ``{"available": bool, "alternatives": [...], "slots": [...]}``.
    Without ``time``: the same object, ``available`` meaning the day is not full.
    The frontend also reads ``slots``.
    """
    day = appointment_date or date
    if not day:
        raise ValidationFailed("A date is required.", {"date": "Provide date=YYYY-MM-DD."})
    resolved_service = _service_id_from_query(store, service_id, service)
    if resolved_service is None:
        catalogue = store.get_services()
        if not catalogue:
            raise NotFound("No services are configured.")
        resolved_service = catalogue[0]["service_id"]

    ignore = parse_path_appointment_id(exclude_id) if exclude_id else None
    requested = start_time or time
    result = check_availability(
        store,
        resolved_service,
        staff_id,
        day,
        requested,
        salon=salon,
        clock=clock,
        ignore_appointment_id=ignore,
    )
    payload = result.to_dict()
    if requested is None:
        payload["slots"] = list_open_slots(
            store,
            resolved_service,
            day,
            staff_id,
            salon=salon,
            clock=clock,
            ignore_appointment_id=ignore,
        )
        payload["available"] = bool(payload["slots"])
    return payload


@router.get("/appointments")
def list_appointments(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    service: Optional[str] = Query(default=None),
    date_value: Optional[str] = Query(default=None, alias="date"),
    store: BookingRepository = Depends(get_repository),
) -> list[dict]:
    status_value = None if status_filter in (None, "", "All") else status_filter
    records = store.get_appointments(appointment_date=date_value, status=status_value)
    items = [to_public_appointment(item, store) for item in records]
    if service not in (None, "", "All"):
        items = [item for item in items if item["service"] == service]
    return items


@router.get("/appointments/{appointment_id}")
def get_appointment(
    appointment_id: str,
    store: BookingRepository = Depends(get_repository),
) -> dict:
    record = require_appointment(store, parse_path_appointment_id(appointment_id))
    return to_public_appointment(record, store)


@router.post("/appointments", status_code=status.HTTP_201_CREATED)
def create_appointment(
    payload: AppointmentCreateRequest,
    store: BookingRepository = Depends(get_repository),
    salon: SalonConfig = Depends(get_salon),
    clock: Clock = Depends(get_clock),
) -> dict:
    record = book_appointment(
        store,
        service_id=payload.service_id,
        service_name=payload.service,
        staff_id=payload.staff_id,
        customer_id=payload.customer_id,
        customer_name=payload.customer_name,
        phone=payload.phone,
        email=payload.email,
        appointment_date=payload.appointment_date or "",
        start_time=payload.start_time or "",
        notes=payload.notes,
        salon=salon,
        clock=clock,
    )
    return to_public_appointment(record, store)


def _update(
    appointment_id: str,
    payload: AppointmentUpdateRequest,
    store: BookingRepository,
    salon: SalonConfig,
    clock: Clock,
) -> dict:
    record = reschedule_appointment(
        store,
        parse_path_appointment_id(appointment_id),
        appointment_date=payload.appointment_date,
        start_time=payload.start_time,
        service_id=payload.service_id,
        service_name=payload.service,
        staff_id=payload.staff_id,
        notes=payload.notes,
        salon=salon,
        clock=clock,
    )
    return to_public_appointment(record, store)


@router.put("/appointments/{appointment_id}")
def replace_appointment(
    appointment_id: str,
    payload: AppointmentUpdateRequest,
    store: BookingRepository = Depends(get_repository),
    salon: SalonConfig = Depends(get_salon),
    clock: Clock = Depends(get_clock),
) -> dict:
    return _update(appointment_id, payload, store, salon, clock)


@router.patch("/appointments/{appointment_id}")
def patch_appointment(
    appointment_id: str,
    payload: AppointmentUpdateRequest,
    store: BookingRepository = Depends(get_repository),
    salon: SalonConfig = Depends(get_salon),
    clock: Clock = Depends(get_clock),
) -> dict:
    return _update(appointment_id, payload, store, salon, clock)


@router.delete("/appointments/{appointment_id}")
def delete_appointment(
    appointment_id: str,
    store: BookingRepository = Depends(get_repository),
) -> dict:
    """Soft-cancel: the row stays in history and the slot becomes free."""
    record = cancel_appointment(store, parse_path_appointment_id(appointment_id))
    return to_public_appointment(record, store)


@router.post("/appointments/{appointment_id}/cancel")
def cancel_appointment_endpoint(
    appointment_id: str,
    payload: CancelRequest | None = None,
    store: BookingRepository = Depends(get_repository),
) -> dict:
    record = cancel_appointment(store, parse_path_appointment_id(appointment_id))
    public = to_public_appointment(record, store)
    if payload and payload.reason.strip():
        public["cancel_reason"] = payload.reason.strip()
    return public


@router.get("/dashboard/statistics")
def statistics(
    store: BookingRepository = Depends(get_repository),
    clock: Clock = Depends(get_clock),
) -> dict:
    return dashboard_statistics(store, today=clock().date())

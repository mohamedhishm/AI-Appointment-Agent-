from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from backend.deps import get_repository
from backend.presenters import to_public_appointment
from backend.repository import BookingRepository
from backend.services.validation import require_customer

router = APIRouter(tags=["customers"])


@router.get("/customers/{customer_id}/appointments")
def list_customer_appointments(
    customer_id: int,
    include_cancelled: bool = Query(default=True),
    store: BookingRepository = Depends(get_repository),
) -> dict:
    """Return every appointment for one customer, newest first."""
    require_customer(store, customer_id)
    records = store.get_customer_history(customer_id, include_cancelled=include_cancelled)
    return {"appointments": [to_public_appointment(item, store) for item in records]}

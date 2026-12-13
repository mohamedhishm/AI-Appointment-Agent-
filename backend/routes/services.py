from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.deps import get_repository
from backend.repository import BookingRepository

router = APIRouter(tags=["services"])


@router.get("/services")
def list_services(store: BookingRepository = Depends(get_repository)) -> list[dict]:
    """Return the service catalogue (id, name, duration in minutes, price)."""
    return store.get_services()

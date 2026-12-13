"""FastAPI dependencies: one repository per request, injectable clock for tests."""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

from fastapi import Request

from backend.config import Clock, SalonConfig, DEFAULT_SALON
from backend.repository import BookingRepository, SqliteBookingRepository


@lru_cache
def salon_config() -> SalonConfig:
    return DEFAULT_SALON


def default_clock() -> datetime:
    return datetime.now(salon_config().tz)


def db_path_from_app(request: Request) -> Optional[Path]:
    return getattr(request.app.state, "db_path", None)


def get_repository(request: Request) -> BookingRepository:
    override = getattr(request.app.state, "repository", None)
    if override is not None:
        return override
    return SqliteBookingRepository(db_path_from_app(request))


def get_clock(request: Request) -> Clock:
    return getattr(request.app.state, "clock", default_clock)


def get_salon(request: Request) -> SalonConfig:
    return getattr(request.app.state, "salon", salon_config())

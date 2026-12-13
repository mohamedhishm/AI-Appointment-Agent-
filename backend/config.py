"""Salon opening hours and booking limits used by the business rules.

Staff working hours still come from the database. These values are the
salon-wide envelope that no booking may leave.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

Clock = Callable[[], datetime]


class SalonConfig(BaseModel):
    """Shared booking rules. Change here rather than scattering magic numbers."""

    timezone: str = "Africa/Cairo"
    open_time: str = "09:00"
    close_time: str = "18:00"
    slot_minutes: int = 30
    # Weekdays the salon is closed (Monday=0). Empty: open every day.
    # The AI agent mock closes Friday; the Streamlit demo does not. Keep
    # this empty so the backend matches the seeded calendar.
    closed_weekdays: list[int] = Field(default_factory=list)
    max_days_ahead: int = 90
    alternative_limit: int = 3

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    def now(self, clock: Clock | None = None) -> datetime:
        if clock is not None:
            return clock()
        return datetime.now(self.tz)

    def slot_grid(self) -> list[str]:
        start = datetime.strptime(self.open_time, "%H:%M")
        end = datetime.strptime(self.close_time, "%H:%M")
        out: list[str] = []
        current = start
        while current < end:
            out.append(current.strftime("%H:%M"))
            current += timedelta(minutes=self.slot_minutes)
        return out


DEFAULT_SALON = SalonConfig()

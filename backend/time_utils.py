"""Time helpers shared by availability, validation and the mock repository."""

from __future__ import annotations

from datetime import datetime, timedelta

from database.models import add_minutes, normalize_time


def minutes(hhmm: str) -> int:
    hour, minute = normalize_time(hhmm).split(":")
    return int(hour) * 60 + int(minute)


def ranges_overlap(start_a: str, end_a: str, start_b: str, end_b: str) -> bool:
    """True when two half-open time ranges on the same day overlap.

    Booking A 15:00–16:00 and booking B 15:30–16:30 overlap.
    Back-to-back slots (15:00–15:30 and 15:30–16:00) do not.
    """
    return minutes(start_a) < minutes(end_b) and minutes(start_b) < minutes(end_a)


def end_time_for(start_time: str, duration_minutes: int) -> str:
    return add_minutes(start_time, duration_minutes)


def parse_hours(working_hours: str) -> tuple[str, str]:
    parts = working_hours.replace(" ", "").split("-")
    if len(parts) != 2:
        raise ValueError("working_hours must look like '09:00-17:00'.")
    return normalize_time(parts[0]), normalize_time(parts[1])


def covers_range(window_start: str, window_end: str, start: str, end: str) -> bool:
    return minutes(window_start) <= minutes(start) and minutes(end) <= minutes(window_end)


def add_days_iso(iso_date: str, days: int) -> str:
    day = datetime.strptime(iso_date, "%Y-%m-%d").date()
    return (day + timedelta(days=days)).isoformat()

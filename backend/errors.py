"""Domain errors raised by booking logic and mapped to HTTP status codes."""

from __future__ import annotations


class BookingError(Exception):
    """Base class for booking-rule failures."""

    def __init__(self, message: str, fields: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.fields = fields or {}


class ValidationFailed(BookingError):
    """The request breaks a business rule (past date, missing customer, ...)."""


class SlotUnavailable(BookingError):
    """The requested slot cannot be booked. ``alternatives`` are other open times."""

    def __init__(
        self,
        message: str,
        alternatives: list[str] | None = None,
        fields: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message, fields=fields)
        self.alternatives = list(alternatives or [])


class NotFound(BookingError):
    """A referenced record does not exist."""

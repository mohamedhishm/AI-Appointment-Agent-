from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, Callable, Literal, Optional, Protocol
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, ValidationError

DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"
TIME_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d$"


class BusinessConfig(BaseModel):
    timezone: str = "Africa/Cairo"
    open_time: str = "09:00"
    close_time: str = "18:00"
    slot_minutes: int = 30
    closed_weekdays: list[int] = Field(default_factory=lambda: [4])
    max_days_ahead: int = 90

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    def slot_grid(self) -> list[str]:
        start = datetime.strptime(self.open_time, "%H:%M")
        end = datetime.strptime(self.close_time, "%H:%M")
        out, cur = [], start
        while cur < end:
            out.append(cur.strftime("%H:%M"))
            cur += timedelta(minutes=self.slot_minutes)
        return out


class CheckAvailabilityInput(BaseModel):
    service: str
    date: str = Field(pattern=DATE_PATTERN)
    time: Optional[str] = Field(default=None, pattern=TIME_PATTERN)


class BookAppointmentInput(BaseModel):
    customer_id: str
    service: str
    date: str = Field(pattern=DATE_PATTERN)
    time: str = Field(pattern=TIME_PATTERN)


class RescheduleAppointmentInput(BaseModel):
    customer_id: str
    booking_id: str
    new_date: str = Field(pattern=DATE_PATTERN)
    new_time: str = Field(pattern=TIME_PATTERN)


class CancelAppointmentInput(BaseModel):
    customer_id: str
    booking_id: str


class GetServicesInput(BaseModel):
    service: Optional[str] = None


class GetCustomerBookingsInput(BaseModel):
    customer_id: str
    status: Literal["upcoming", "past", "all"] = "upcoming"


class ToolError(BaseModel):
    code: str
    message: str
    retryable: bool = False
    details: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    success: bool
    data: dict[str, Any] = Field(default_factory=dict)
    error: Optional[ToolError] = None

    @classmethod
    def ok(cls, **data: Any) -> "ToolResult":
        return cls(success=True, data=data)

    @classmethod
    def fail(cls, code: str, message: str, retryable: bool = False, **details: Any) -> "ToolResult":
        return cls(success=False, error=ToolError(code=code, message=message, retryable=retryable, details=details))


TOOL_INPUT_MODELS: dict[str, type[BaseModel]] = {
    "check_availability": CheckAvailabilityInput,
    "book_appointment": BookAppointmentInput,
    "reschedule_appointment": RescheduleAppointmentInput,
    "cancel_appointment": CancelAppointmentInput,
    "get_services": GetServicesInput,
    "get_customer_bookings": GetCustomerBookingsInput,
}


TOOL_DESCRIPTIONS: dict[str, str] = {
    "check_availability": (
        "Check whether a service is free on a date (and optionally at a time). ALWAYS call this "
        "before book_appointment and before reschedule_appointment. Returns available, the free "
        "slots of the day, and alternative slots when the requested one is taken."
    ),
    "book_appointment": (
        "Create a booking. Call ONLY after check_availability said the exact slot is available "
        "and service, date and time are all known."
    ),
    "reschedule_appointment": (
        "Move an existing booking to a new date/time. Call ONLY after the booking was verified "
        "with get_customer_bookings and the new slot was verified with check_availability."
    ),
    "cancel_appointment": (
        "Cancel an existing booking. Call ONLY after the booking was verified with "
        "get_customer_bookings AND the customer explicitly confirmed the cancellation."
    ),
    "get_services": "List the services (duration, price). Call for questions about services, prices or durations.",
    "get_customer_bookings": (
        "List the customer's bookings (upcoming/past/all). Call for booking history, and to "
        "identify/verify the booking before reschedule or cancel."
    ),
}

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {"name": name, "description": TOOL_DESCRIPTIONS[name], "input_schema": model.model_json_schema()}
    for name, model in TOOL_INPUT_MODELS.items()
]


class BookingBackend(Protocol):

    def check_availability(self, service: str, date: str, time: Optional[str] = None) -> ToolResult: ...
    def book_appointment(self, customer_id: str, service: str, date: str, time: str) -> ToolResult: ...
    def reschedule_appointment(self, customer_id: str, booking_id: str, new_date: str, new_time: str) -> ToolResult: ...
    def cancel_appointment(self, customer_id: str, booking_id: str) -> ToolResult: ...
    def get_services(self, service: Optional[str] = None) -> ToolResult: ...
    def get_customer_bookings(self, customer_id: str, status: str = "upcoming") -> ToolResult: ...


SERVICES_CATALOG = {
    "haircut": {"name": "haircut", "duration_minutes": 30, "price": 150, "currency": "EGP"},
    "hair_styling": {"name": "hair_styling", "duration_minutes": 60, "price": 40, "currency": "EGP"},
    "beard_trim": {"name": "beard_trim", "duration_minutes": 20, "price": 80, "currency": "EGP"},
    "massage": {"name": "massage", "duration_minutes": 60, "price": 400, "currency": "EGP"},
    "facial": {"name": "facial", "duration_minutes": 45, "price": 300, "currency": "EGP"},
    "consultation": {"name": "consultation", "duration_minutes": 30, "price": 100, "currency": "EGP"},
}


class MockBackend:

    def __init__(
        self,
        config: Optional[BusinessConfig] = None,
        clock: Optional[Callable[[], datetime]] = None,
        busy_slots: Optional[set[tuple[str, str]]] = None,
        force_availability: Optional[bool] = None,
        fail_next: Optional[dict[str, int]] = None,
        fail_always: Optional[set[str]] = None,
        seed: bool = True,
        customer_id: str = "cust_001",
    ):
        self.config = config or BusinessConfig()
        self.clock = clock or (lambda: datetime.now(self.config.tz))
        self.busy_slots = set(busy_slots or set())
        self.force_availability = force_availability
        self.fail_next = dict(fail_next or {})
        self.fail_always = set(fail_always or set())
        self.bookings: dict[str, dict[str, Any]] = {}
        self._counter = 1000
        self.calls: list[tuple[str, dict[str, Any]]] = []
        if seed:
            today = self.clock().date()
            self._insert(customer_id, "haircut", (today + timedelta(days=2)).isoformat(), "10:00")
            self._insert(customer_id, "massage", (today - timedelta(days=10)).isoformat(), "14:00", status="completed")


    def _insert(self, customer_id: str, service: str, d: str, t: str, status: str = "confirmed") -> dict[str, Any]:
        self._counter += 1
        booking = {"booking_id": f"BK-{self._counter}", "customer_id": customer_id, "service": service,
                   "date": d, "time": t, "status": status}
        self.bookings[booking["booking_id"]] = booking
        return booking

    def _injected_failure(self, tool: str) -> Optional[ToolResult]:
        if tool in self.fail_always:
            return ToolResult.fail("SERVICE_UNAVAILABLE", f"{tool} is temporarily down", retryable=True)
        if self.fail_next.get(tool, 0) > 0:
            self.fail_next[tool] -= 1
            return ToolResult.fail("TIMEOUT", f"{tool} timed out", retryable=True)
        return None

    def _is_free(self, d: str, t: str) -> bool:
        if self.force_availability is not None:
            return self.force_availability
        if (d, t) in self.busy_slots:
            return False
        if any(b["date"] == d and b["time"] == t and b["status"] == "confirmed" for b in self.bookings.values()):
            return False
        return True

    def _is_bookable_day(self, d: date) -> bool:
        now = self.clock()
        return (d >= now.date() and d.weekday() not in self.config.closed_weekdays
                and (d - now.date()).days <= self.config.max_days_ahead)

    def _free_slots(self, d: date) -> list[str]:
        if not self._is_bookable_day(d):
            return []
        now = self.clock()
        out = []
        for t in self.config.slot_grid():
            if d == now.date() and t <= now.strftime("%H:%M"):
                continue
            if self._is_free(d.isoformat(), t):
                out.append(t)
        return out

    def _alternatives(self, d: date, t: Optional[str], limit: int = 3) -> list[dict[str, str]]:
        def minutes(x: str) -> int:
            return int(x[:2]) * 60 + int(x[3:])
        target = minutes(t) if t else 9 * 60
        alts: list[dict[str, str]] = []
        for offset in range(0, 5):
            day = d + timedelta(days=offset)
            free = [s for s in self._free_slots(day) if not (offset == 0 and s == t)]
            free.sort(key=lambda s: abs(minutes(s) - target))
            for s in free[: limit - len(alts)]:
                alts.append({"date": day.isoformat(), "time": s})
            if len(alts) >= limit:
                break
        return sorted(alts, key=lambda a: (a["date"], a["time"]))


    def get_services(self, service: Optional[str] = None) -> ToolResult:
        if (f := self._injected_failure("get_services")):
            return f
        if service:
            if service not in SERVICES_CATALOG:
                return ToolResult.fail("SERVICE_NOT_FOUND", f"Unknown service '{service}'")
            return ToolResult.ok(services=[SERVICES_CATALOG[service]])
        return ToolResult.ok(services=list(SERVICES_CATALOG.values()))

    def check_availability(self, service: str, date: str, time: Optional[str] = None) -> ToolResult:
        if (f := self._injected_failure("check_availability")):
            return f
        if service not in SERVICES_CATALOG:
            return ToolResult.fail("SERVICE_NOT_FOUND", f"Unknown service '{service}'")
        d = datetime.strptime(date, "%Y-%m-%d").date()
        slots = self._free_slots(d)
        if self.force_availability is False:
            slots = []
        if time is None:
            return ToolResult.ok(available=bool(slots), service=service, date=date, time=None, slots=slots,
                                 alternatives=[] if slots else self._alternatives(d, None))
        available = (time in slots) if self.force_availability is None else self.force_availability
        return ToolResult.ok(available=available, service=service, date=date, time=time, slots=slots,
                             alternatives=[] if available else self._alternatives(d, time))

    def book_appointment(self, customer_id: str, service: str, date: str, time: str) -> ToolResult:
        if (f := self._injected_failure("book_appointment")):
            return f
        if service not in SERVICES_CATALOG:
            return ToolResult.fail("SERVICE_NOT_FOUND", f"Unknown service '{service}'")
        d = datetime.strptime(date, "%Y-%m-%d").date()
        if time not in self._free_slots(d) and self.force_availability is not True:
            return ToolResult.fail("SLOT_UNAVAILABLE", "That slot is no longer available",
                                   alternatives=self._alternatives(d, time))
        return ToolResult.ok(booking=self._insert(customer_id, service, date, time))

    def reschedule_appointment(self, customer_id: str, booking_id: str, new_date: str, new_time: str) -> ToolResult:
        if (f := self._injected_failure("reschedule_appointment")):
            return f
        b = self.bookings.get(booking_id)
        if not b or b["customer_id"] != customer_id or b["status"] != "confirmed":
            return ToolResult.fail("BOOKING_NOT_FOUND", f"No active booking {booking_id}")
        d = datetime.strptime(new_date, "%Y-%m-%d").date()
        if new_time not in self._free_slots(d) and self.force_availability is not True:
            return ToolResult.fail("SLOT_UNAVAILABLE", "That slot is no longer available",
                                   alternatives=self._alternatives(d, new_time))
        previous = {"date": b["date"], "time": b["time"]}
        b["date"], b["time"] = new_date, new_time
        return ToolResult.ok(booking=dict(b), previous=previous)

    def cancel_appointment(self, customer_id: str, booking_id: str) -> ToolResult:
        if (f := self._injected_failure("cancel_appointment")):
            return f
        b = self.bookings.get(booking_id)
        if not b or b["customer_id"] != customer_id:
            return ToolResult.fail("BOOKING_NOT_FOUND", f"No booking {booking_id}")
        if b["status"] != "confirmed":
            return ToolResult.fail("NOT_CANCELLABLE", f"Booking {booking_id} is {b['status']}")
        b["status"] = "cancelled"
        return ToolResult.ok(booking=dict(b))

    def get_customer_bookings(self, customer_id: str, status: str = "upcoming") -> ToolResult:
        if (f := self._injected_failure("get_customer_bookings")):
            return f
        now = self.clock()
        now_key = (now.date().isoformat(), now.strftime("%H:%M"))
        mine = [b for b in self.bookings.values() if b["customer_id"] == customer_id]
        if status == "upcoming":
            mine = [b for b in mine if b["status"] == "confirmed" and (b["date"], b["time"]) >= now_key]
        elif status == "past":
            mine = [b for b in mine if b["status"] != "confirmed" or (b["date"], b["time"]) < now_key]
        mine.sort(key=lambda b: (b["date"], b["time"]))
        return ToolResult.ok(bookings=[dict(b) for b in mine])


class ToolRegistry:

    def __init__(self, backend: BookingBackend, max_retries: int = 1):
        self.backend = backend
        self.max_retries = max_retries

    @property
    def definitions(self) -> list[dict[str, Any]]:
        return TOOL_DEFINITIONS

    def execute(self, name: str, args: dict[str, Any]) -> ToolResult:
        model = TOOL_INPUT_MODELS.get(name)
        if model is None:
            return ToolResult.fail("UNKNOWN_TOOL", f"Tool '{name}' does not exist")
        try:
            clean = model(**args).model_dump()
        except ValidationError as exc:
            return ToolResult.fail("INVALID_ARGUMENTS", str(exc.errors()[0]["msg"]), details={"errors": exc.errors(include_url=False, include_context=False)})
        result = self._call(name, clean)
        attempts = 0
        while not result.success and result.error and result.error.retryable and attempts < self.max_retries:
            attempts += 1
            result = self._call(name, clean)
        return result

    def _call(self, name: str, clean: dict[str, Any]) -> ToolResult:
        try:
            if hasattr(self.backend, "calls"):
                self.backend.calls.append((name, dict(clean)))
            return getattr(self.backend, name)(**clean)
        except Exception as exc:
            return ToolResult.fail("TOOL_EXCEPTION", f"{type(exc).__name__}: {exc}", retryable=True)

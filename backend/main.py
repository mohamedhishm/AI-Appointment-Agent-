"""FastAPI application: booking APIs and business-rule enforcement.

Run from the project root:

    uvicorn backend.main:app --reload

Interactive docs: http://localhost:8000/docs
"""

from __future__ import annotations

import os
from collections import OrderedDict
from pathlib import Path
from threading import RLock

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError as PydanticValidationError

from database.database import (
    AppointmentConflictError,
    DatabaseError,
    DuplicateRecordError,
    InvalidOperationError,
    RecordNotFoundError,
)

from backend.errors import NotFound, SlotUnavailable, ValidationFailed
from backend.routes import appointments, chat, customers, services

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def _error_body(status_code: int, detail: str, **extra) -> JSONResponse:
    payload = {"detail": detail}
    payload.update({key: value for key, value in extra.items() if value})
    return JSONResponse(status_code=status_code, content=payload)


def create_app() -> FastAPI:
    app = FastAPI(
        title="AI Appointment Booking Agent API",
        description=(
            "Backend for booking, rescheduling and cancelling appointments. "
            "Availability uses interval overlap (not start-time equality). "
            "Cancelled bookings do not block a slot. "
            "Writes run inside database transactions so two clients cannot "
            "take the same time."
        ),
        version="1.0.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(services.router)
    app.include_router(appointments.router)
    app.include_router(customers.router)
    app.include_router(chat.router)
    app.state.chat_sessions = OrderedDict()
    app.state.chat_lock = RLock()

    db_env = os.getenv("BOOKING_DB_PATH")
    if db_env:
        app.state.db_path = Path(db_env)

    @app.get("/", tags=["health"])
    def root() -> dict:
        return {"status": "ok", "docs": "/docs"}

    @app.get("/health", tags=["health"])
    def health() -> dict:
        return {"status": "ok"}

    @app.exception_handler(ValidationFailed)
    def validation_failed(_request: Request, exc: ValidationFailed) -> JSONResponse:
        return _error_body(400, exc.message, fields=exc.fields)

    @app.exception_handler(SlotUnavailable)
    def slot_unavailable(_request: Request, exc: SlotUnavailable) -> JSONResponse:
        return _error_body(409, exc.message, alternatives=exc.alternatives)

    @app.exception_handler(NotFound)
    def not_found(_request: Request, exc: NotFound) -> JSONResponse:
        return _error_body(404, exc.message)

    @app.exception_handler(RecordNotFoundError)
    def record_missing(_request: Request, exc: RecordNotFoundError) -> JSONResponse:
        return _error_body(404, str(exc))

    @app.exception_handler(AppointmentConflictError)
    def conflict(_request: Request, exc: AppointmentConflictError) -> JSONResponse:
        return _error_body(409, str(exc))

    @app.exception_handler(InvalidOperationError)
    def invalid_operation(_request: Request, exc: InvalidOperationError) -> JSONResponse:
        return _error_body(400, str(exc))

    @app.exception_handler(DuplicateRecordError)
    def duplicate(_request: Request, exc: DuplicateRecordError) -> JSONResponse:
        return _error_body(400, str(exc))

    @app.exception_handler(DatabaseError)
    def database_error(_request: Request, exc: DatabaseError) -> JSONResponse:
        return _error_body(500, str(exc))

    @app.exception_handler(ValueError)
    def value_error(_request: Request, exc: ValueError) -> JSONResponse:
        return _error_body(400, str(exc))

    @app.exception_handler(PydanticValidationError)
    def pydantic_error(_request: Request, exc: PydanticValidationError) -> JSONResponse:
        return _error_body(400, str(exc))

    @app.exception_handler(RequestValidationError)
    def request_invalid(_request: Request, exc: RequestValidationError) -> JSONResponse:
        fields: dict[str, str] = {}
        for error in exc.errors():
            location = ".".join(str(part) for part in error.get("loc", ()) if part != "body")
            fields[location or "body"] = error.get("msg", "Invalid value")
        return _error_body(400, "Invalid request.", fields=fields)

    return app


app = create_app()

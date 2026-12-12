"""Database & persistent-memory package of the AI Appointment Booking Agent.

Other modules can simply write:

    from database import add_customer, create_appointment, get_customer_preferences

or ``from database import repositories as repo``.

The optional translation layer for the frontend's appointment format lives in
``database.frontend_adapter`` (not re-exported here: its names would clash
with the repository functions of the same purpose).
"""

from database.database import (
    AppointmentConflictError,
    DatabaseError,
    DuplicateRecordError,
    InvalidOperationError,
    InvalidReferenceError,
    RecordNotFoundError,
    initialize_database,
)
from database.repositories import (
    add_customer,
    add_service,
    add_staff,
    cancel_appointment,
    create_appointment,
    delete_appointment,
    delete_customer,
    delete_service,
    delete_staff,
    get_appointment,
    get_appointments,
    get_customer,
    get_customer_by_phone,
    get_customer_history,
    get_customer_preferences,
    get_customers,
    get_service,
    get_services,
    get_staff,
    get_staff_member,
    infer_preferences_from_history,
    save_customer_preferences,
    update_appointment,
    update_customer,
    update_preferences_from_history,
    update_service,
    update_staff,
)

__all__ = [
    "AppointmentConflictError", "DatabaseError", "DuplicateRecordError",
    "InvalidOperationError", "InvalidReferenceError", "RecordNotFoundError",
    "initialize_database", "add_customer", "add_service", "add_staff",
    "cancel_appointment", "create_appointment", "get_appointment",
    "get_appointments", "get_customer", "get_customer_by_phone",
    "get_customer_history", "get_customer_preferences", "get_service",
    "get_services", "get_staff", "get_staff_member",
    "infer_preferences_from_history", "save_customer_preferences",
    "update_appointment", "update_customer", "update_preferences_from_history",
    # added during the frontend integration (all new, nothing renamed)
    "delete_appointment", "delete_customer", "delete_service", "delete_staff",
    "get_customers", "update_service", "update_staff",
]

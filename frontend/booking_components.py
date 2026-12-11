"""Appointment management and the manual booking form."""

from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

import api_client
from api_client import SlotUnavailableError
from services.mock_data import SERVICE_NAMES, SERVICES, STATUSES
from utils.helpers import (
    detail_grid,
    empty_state,
    format_currency,
    format_date,
    format_time,
    friendly_error,
    goto,
    page_header,
    render_flash,
    slot_chips,
    status_pill,
    to_date,
)

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
FILTER_KEYS = ("apt_filter_status", "apt_filter_service", "apt_filter_date")


# ---------------------------------------------------------------------------
# Shared pieces
# ---------------------------------------------------------------------------


def _table_rows(items: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "ID": item.get("id", ""),
                "Customer": item.get("customer_name", ""),
                "Service": item.get("service", ""),
                "Date": format_date(item.get("date")),
                "Time": format_time(item.get("time")),
                "Duration": f"{item.get('duration', 0)} min",
                "Status": item.get("status", ""),
                "Email": item.get("email", ""),
                "Phone": item.get("phone", ""),
            }
            for item in items
        ]
    )


def _management_order(items: list[dict]) -> list[dict]:
    """Show today and future appointments first, then earlier bookings."""
    today = date.today().isoformat()
    return sorted(
        items,
        key=lambda item: (
            str(item.get("date", "")) < today,
            str(item.get("date", "")),
            str(item.get("time", "")),
        ),
    )


def _safe(value) -> str:
    return html.escape(str(value if value not in (None, "") else "—"))


def _created_at(value) -> str:
    if not value:
        return "—"
    try:
        return datetime.fromisoformat(str(value)).strftime("%d %b %Y, %H:%M")
    except ValueError:
        return _safe(value)


def _field_error(errors: dict, key: str) -> None:
    message = errors.get(key)
    if message:
        st.markdown(f'<div class="field-error">{html.escape(message)}</div>', unsafe_allow_html=True)


def _service_option(name: str) -> str:
    info = SERVICES[name]
    return f"{name} · {info['duration']} min · {format_currency(info['price'])}"


def _render_details(appointment: dict) -> None:
    items = [
        ("Customer", _safe(appointment.get("customer_name"))),
        ("Service", _safe(appointment.get("service"))),
        ("Date", _safe(format_date(appointment.get("date")))),
        ("Time", _safe(format_time(appointment.get("time")))),
        ("Duration", _safe(f"{appointment.get('duration', 0)} min")),
        ("Price", _safe(format_currency(appointment.get("price")))),
        ("Email", _safe(appointment.get("email"))),
        ("Phone", _safe(appointment.get("phone"))),
        ("Notes", _safe(appointment.get("notes"))),
        ("Created", _safe(_created_at(appointment.get("created_at")))),
    ]
    st.markdown(
        '<div class="detail-card">'
        '<div class="detail-head">'
        f'<div><div class="detail-title">{_safe(appointment.get("service"))}</div>'
        f'<div class="detail-reference">{_safe(appointment.get("id"))}</div></div>'
        f'{status_pill(appointment.get("status", ""))}'
        "</div>"
        f"{detail_grid(items)}"
        "</div>",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Appointments page
# ---------------------------------------------------------------------------


def render_appointments_page() -> None:
    """List, filter, inspect, reschedule and cancel appointments."""
    render_flash()

    if st.session_state.pop("apt_clear_requested", False):
        for key in FILTER_KEYS:
            st.session_state.pop(key, None)

    header_col, action_col = st.columns([3, 1], vertical_alignment="bottom")
    with header_col:
        page_header(
            "Appointments",
            "Search, filter and manage every booking. Changes update the dashboard at once.",
            "Booking management",
        )
    with action_col:
        if st.button("New appointment", key="apt_new", use_container_width=True):
            goto("Book an Appointment")

    try:
        appointments = api_client.get_appointments()
    except Exception as exc:
        st.error(friendly_error(exc))
        return

    if not appointments:
        if empty_state(
            "No appointments yet",
            "There are no bookings in this session. Create the first one and it appears here and on the dashboard.",
            "Book an appointment",
            key="apt_empty",
        ):
            goto("Book an Appointment")
        return

    with st.container(border=True):
        status_col, service_col, date_col, clear_col = st.columns([1, 1, 1.1, 0.8], vertical_alignment="bottom")
        status_filter = status_col.selectbox(
            "Status", ["All"] + list(STATUSES), key="apt_filter_status"
        )
        service_filter = service_col.selectbox(
            "Service", ["All"] + SERVICE_NAMES, key="apt_filter_service"
        )
        date_filter = date_col.date_input(
            "Appointment date", value=None, key="apt_filter_date", format="DD/MM/YYYY"
        )
        if clear_col.button("Clear filters", key="apt_clear_filters", use_container_width=True):
            st.session_state["apt_clear_requested"] = True
            st.rerun()

    try:
        filtered = api_client.get_appointments(
            status=status_filter, service=service_filter, date_value=date_filter
        )
    except Exception as exc:
        st.error(friendly_error(exc))
        return

    if not filtered:
        st.info("No appointments match these filters. Change the filters or clear them.")
        return

    filtered = _management_order(filtered)
    st.caption(f"{len(filtered)} of {len(appointments)} appointments")
    st.dataframe(_table_rows(filtered), width="stretch", hide_index=True)

    options = {
        f'{item["id"]} · {item["customer_name"]} · {format_date(item["date"])} · {format_time(item["time"])}': item["id"]
        for item in filtered
    }
    selected_label = st.selectbox("Open an appointment", list(options.keys()))
    appointment = api_client.get_appointment(options[selected_label])
    if appointment is None:
        st.warning("That appointment no longer exists.")
        return

    _render_details(appointment)
    _render_alternatives(appointment)

    update_tab, cancel_tab = st.tabs(["Reschedule", "Cancel appointment"])
    with update_tab:
        _render_reschedule(appointment)
    with cancel_tab:
        _render_cancel(appointment)


def _render_alternatives(appointment: dict) -> None:
    """Offer other open times when the last reschedule attempt failed."""
    stored = st.session_state.get("apt_alternatives")
    if not isinstance(stored, dict) or stored.get("appointment_id") != appointment.get("id"):
        return

    times = stored.get("times") or []
    st.warning(f"{stored.get('message', 'That time is not available.')} These times are open:")
    if not times:
        st.info("No open times remain on that date. Choose another date below.")
        return

    columns = st.columns(min(len(times), 5))
    for column, slot in zip(columns, times[:15]):
        with column:
            if st.button(format_time(slot), key=f"alt_{appointment['id']}_{slot}"):
                try:
                    updated = api_client.update_appointment(
                        appointment["id"],
                        {
                            "service": stored.get("service") or appointment["service"],
                            "date": stored.get("date") or appointment["date"],
                            "time": slot,
                        },
                    )
                except Exception as exc:
                    st.error(friendly_error(exc))
                else:
                    st.session_state.pop("apt_alternatives", None)
                    st.session_state["flash"] = {
                        "kind": "success",
                        "message": (
                            f"Appointment {updated['id']} is updated to "
                            f"{format_date(updated['date'])} at {format_time(updated['time'])}."
                        ),
                    }
                    st.rerun()


def _render_reschedule(appointment: dict) -> None:
    st.caption("Only open times are listed. The appointment keeps its own slot as an option.")
    children = st.columns(2)
    current_day = to_date(appointment.get("date")) or date.today()
    # A past appointment can only move forward, so start at today at the earliest.
    initial_day = max(current_day, date.today())
    new_date = children[0].date_input(
        "New date",
        value=initial_day,
        min_value=date.today(),
        key=f"resched_date_{appointment['id']}",
        format="DD/MM/YYYY",
    )
    current_service_index = (
        SERVICE_NAMES.index(appointment["service"]) if appointment.get("service") in SERVICE_NAMES else 0
    )
    new_service = children[1].selectbox(
        "Service",
        SERVICE_NAMES,
        index=current_service_index,
        key=f"resched_service_{appointment['id']}",
        format_func=_service_option,
    )

    try:
        slots = api_client.get_available_slots(new_date, new_service, exclude_id=appointment["id"])
    except Exception as exc:
        st.error(friendly_error(exc))
        return

    if not slots:
        st.warning("No open slots for this service on that date. Choose another date.")
        return

    default_index = slots.index(appointment["time"]) if appointment.get("time") in slots else 0
    new_time = st.selectbox(
        "New time",
        slots,
        index=default_index,
        key=f"resched_time_{appointment['id']}_{new_date}_{new_service}",
        format_func=format_time,
    )

    if st.button("Update appointment", key=f"resched_btn_{appointment['id']}"):
        if (
            new_date.isoformat() == str(appointment.get("date"))
            and new_time == appointment.get("time")
            and new_service == appointment.get("service")
        ):
            st.info("That is the current booking. Change the date, time or service first.")
            return
        with st.spinner("Checking the new slot…"):
            try:
                updated = api_client.update_appointment(
                    appointment["id"],
                    {"service": new_service, "date": new_date.isoformat(), "time": new_time},
                )
            except SlotUnavailableError as exc:
                st.session_state["apt_alternatives"] = {
                    "appointment_id": appointment["id"],
                    "date": new_date.isoformat(),
                    "service": new_service,
                    "times": exc.alternatives,
                    "message": str(exc),
                }
                st.rerun()
            except Exception as exc:
                st.error(friendly_error(exc))
            else:
                st.session_state.pop("apt_alternatives", None)
                st.session_state["flash"] = {
                    "kind": "success",
                    "message": (
                        f"Appointment {updated['id']} is updated to "
                        f"{format_date(updated['date'])} at {format_time(updated['time'])}."
                    ),
                }
                st.rerun()


def _render_cancel(appointment: dict) -> None:
    if appointment.get("status") == "Cancelled":
        st.info("This appointment is already cancelled.")
        return

    st.write(
        "The appointment stays in the system with the status Cancelled. "
        "The customer must book a new time."
    )
    reason = st.text_input(
        "Reason (optional)", key=f"cancel_reason_{appointment['id']}", placeholder="Customer request"
    )
    confirmed = st.checkbox(
        "I understand this appointment will be cancelled.",
        key=f"cancel_confirm_{appointment['id']}",
    )
    if st.button("Cancel appointment", key=f"cancel_btn_{appointment['id']}", disabled=not confirmed):
        with st.spinner("Cancelling the appointment…"):
            try:
                cancelled = api_client.cancel_appointment(appointment["id"], reason)
            except Exception as exc:
                st.error(friendly_error(exc))
            else:
                st.session_state["flash"] = {
                    "kind": "success",
                    "message": f"Appointment {cancelled['id']} is cancelled.",
                }
                st.rerun()


# ---------------------------------------------------------------------------
# Booking page
# ---------------------------------------------------------------------------


def _form_suffix() -> str:
    """Widget keys get a version, so a new booking starts with empty fields."""
    return f"_{st.session_state.get('booking_form_version', 0)}"


def _validate_booking(values: dict) -> dict:
    errors: dict[str, str] = {}
    if len(values["customer_name"].strip()) < 2:
        errors["customer_name"] = "Enter the customer name."
    if not EMAIL_PATTERN.match(values["email"].strip()):
        errors["email"] = "Enter a valid email, for example name@example.com."
    if len(re.sub(r"\D", "", values["phone"])) < 7:
        errors["phone"] = "Enter a phone number with at least 7 digits."
    if values["date"] < date.today():
        errors["date"] = "Choose today or a later date."
    if not values["time"]:
        errors["time"] = "Choose an available time slot."
    return errors


def render_booking_page() -> None:
    """Manual booking form with availability check and clear feedback."""
    render_flash()
    suffix = _form_suffix()

    page_header(
        "Book an appointment",
        "Pick a service and an open time. The form checks availability before it confirms.",
        "New booking",
    )

    errors = st.session_state.get("booking_errors", {})
    preferred_time = st.session_state.pop("book_preferred_time", None)
    alternatives = st.session_state.get("booking_alternatives")

    form_col, summary_col = st.columns([1.6, 1], gap="large")

    with form_col:
        with st.container(border=True):
            st.markdown('<div class="panel-title">Appointment details</div>', unsafe_allow_html=True)
            st.markdown(
                '<div class="panel-note">All fields except notes are required.</div>',
                unsafe_allow_html=True,
            )

            customer_name = st.text_input(
                "Customer name", key=f"book_name{suffix}", placeholder="Sarah Johnson"
            )
            _field_error(errors, "customer_name")

            email = st.text_input("Email", key=f"book_email{suffix}", placeholder="name@example.com")
            _field_error(errors, "email")

            phone = st.text_input(
                "Phone number", key=f"book_phone{suffix}", placeholder="+20 100 123 4567"
            )
            _field_error(errors, "phone")

            service = st.selectbox(
                "Service", SERVICE_NAMES, key=f"book_service{suffix}", format_func=_service_option
            )
            _field_error(errors, "service")

            booking_date = st.date_input(
                "Appointment date",
                value=date.today() + timedelta(days=1),
                min_value=date.today(),
                key=f"book_date{suffix}",
                format="DD/MM/YYYY",
            )
            _field_error(errors, "date")

            try:
                slots = api_client.get_available_slots(booking_date, service)
            except Exception as exc:
                st.error(friendly_error(exc))
                slots = []

            if slots:
                default_index = slots.index(preferred_time) if preferred_time in slots else 0
                chosen_time = st.radio(
                    "Available time slot",
                    slots,
                    index=default_index,
                    horizontal=True,
                    format_func=format_time,
                )
            else:
                chosen_time = None
                st.warning("No open slots for this service on this date. Choose another date.")
            _field_error(errors, "time")

            notes = st.text_area(
                "Additional notes",
                key=f"book_notes{suffix}",
                placeholder="Access needs, preferences, or anything the team should know.",
            )

            submitted = st.button("Confirm booking", key="book_submit", use_container_width=True)

            if submitted:
                values = {
                    "customer_name": customer_name,
                    "email": email,
                    "phone": phone,
                    "service": service,
                    "date": booking_date,
                    "time": chosen_time,
                    "notes": notes,
                }
                found_errors = _validate_booking(values)
                if found_errors:
                    st.session_state["booking_errors"] = found_errors
                    st.rerun()

                st.session_state["booking_errors"] = {}
                with st.spinner("Checking the slot and saving the booking…"):
                    try:
                        created = api_client.create_appointment(
                            {**values, "date": booking_date.isoformat()}
                        )
                    except SlotUnavailableError as exc:
                        st.session_state["booking_alternatives"] = {
                            "date": booking_date.isoformat(),
                            "service": service,
                            "times": exc.alternatives,
                            "message": str(exc),
                        }
                        st.rerun()
                    except Exception as exc:
                        st.session_state["booking_alternatives"] = None
                        st.session_state["booking_error"] = friendly_error(exc)
                        st.rerun()
                    else:
                        st.session_state.pop("booking_alternatives", None)
                        st.session_state.pop("booking_error", None)
                        st.session_state["booking_form_version"] = (
                            st.session_state.get("booking_form_version", 0) + 1
                        )
                        st.session_state["last_created"] = created["id"]
                        st.session_state["flash"] = {
                            "kind": "success",
                            "message": (
                                f"Appointment {created['id']} is confirmed for "
                                f"{created['customer_name']} on {format_date(created['date'])} "
                                f"at {format_time(created['time'])}."
                            ),
                        }
                        st.rerun()

    with summary_col:
        _render_booking_summary(
            service=service,
            booking_date=booking_date,
            chosen_time=chosen_time,
            slots=slots,
            alternatives=alternatives,
        )


def _render_booking_summary(
    service: str,
    booking_date: date,
    chosen_time: str | None,
    slots: list[str],
    alternatives: dict | None,
) -> None:
    with st.container(border=True):
        st.markdown('<div class="panel-title">Booking summary</div>', unsafe_allow_html=True)
        st.markdown('<div class="panel-note">Updates as you change the form</div>', unsafe_allow_html=True)

        info = SERVICES.get(service, {})
        items = [
            ("Service", _safe(service)),
            ("Duration", _safe(f"{info.get('duration', 0)} min")),
            ("Price", _safe(format_currency(info.get("price", 0)))),
            ("Date", _safe(format_date(booking_date))),
            ("Time", _safe(format_time(chosen_time) if chosen_time else "Not selected")),
        ]
        if chosen_time:
            try:
                end_time = datetime.strptime(chosen_time[:5], "%H:%M") + timedelta(
                    minutes=info.get("duration", 0)
                )
                ends_label = format_time(end_time.strftime("%H:%M"))
            except ValueError:
                ends_label = "—"
            items.append(("Ends", _safe(ends_label)))
        st.markdown(detail_grid(items), unsafe_allow_html=True)

        if chosen_time:
            st.markdown(
                f'<div class="slot-row" style="margin-top:.75rem;">'
                f'<span class="slot-chip">Open slot held until you confirm</span></div>',
                unsafe_allow_html=True,
            )

        st.markdown('<div class="panel-note" style="margin-top:1rem;">Open slots on this date</div>', unsafe_allow_html=True)
        st.markdown(slot_chips(slots, limit=8), unsafe_allow_html=True)

    if alternatives:
        with st.container(border=True):
            st.markdown('<div class="panel-title">Other open times</div>', unsafe_allow_html=True)
            st.warning(alternatives.get("message", "That time is not available."))
            times = alternatives.get("times") or []
            if times:
                columns = st.columns(min(len(times), 3))
                for index, slot in enumerate(times[:9]):
                    with columns[index % len(columns)]:
                        if st.button(
                            format_time(slot),
                            key=f"book_alt_{slot}_{alternatives.get('date')}",
                            use_container_width=True,
                        ):
                            st.session_state["book_preferred_time"] = slot
                            st.session_state.pop("booking_alternatives", None)
                            st.rerun()
            else:
                st.info("This date has no open times left. Choose another date in the form.")

    booking_error = st.session_state.pop("booking_error", None)
    if booking_error:
        st.error(booking_error)

    last_created = st.session_state.get("last_created")
    if last_created:
        created = api_client.get_appointment(last_created)
        if created:
            with st.container(border=True):
                st.markdown('<div class="panel-title">Latest booking</div>', unsafe_allow_html=True)
                st.markdown(
                    f'<div class="list-row"><div><div class="list-main">'
                    f'{_safe(created["service"])} · {_safe(created["customer_name"])}</div>'
                    f'<div class="list-sub">{_safe(format_date(created["date"]))} · '
                    f'{_safe(format_time(created["time"]))} · {_safe(created["id"])}</div></div>'
                    f'{status_pill(created["status"])}</div>',
                    unsafe_allow_html=True,
                )
                if st.button("View in appointments", key="view_last_created", use_container_width=True):
                    goto("Appointments")

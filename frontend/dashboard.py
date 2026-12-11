"""Dashboard screen: live statistics calculated from the appointment data."""

from __future__ import annotations

import html
from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

import api_client
from utils.helpers import (
    STATUS_ORDER,
    format_date,
    format_time,
    friendly_error,
    goto,
    empty_state,
    page_header,
    render_flash,
    render_kpi_cards,
    slot_chips,
    status_pill,
)

STATUS_COLORS = ["#800020", "#A64D62", "#8C7B6E", "#C9B9A8"]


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
                "Contact": item.get("email", ""),
            }
            for item in items
        ]
    )


def _list_rows(items: list[dict], empty_text: str) -> str:
    if not items:
        return f'<div class="muted-text">{html.escape(empty_text)}</div>'
    rows = []
    for item in items:
        rows.append(
            '<div class="list-row">'
            "<div>"
            f'<div class="list-main">{html.escape(str(item.get("service", "")))} · '
            f'{html.escape(str(item.get("customer_name", "")))}</div>'
            f'<div class="list-sub">{html.escape(format_date(item.get("date")))} · '
            f'{html.escape(format_time(item.get("time")))} · {html.escape(str(item.get("id", "")))}</div>'
            "</div>"
            f'{status_pill(item.get("status", ""))}'
            "</div>"
        )
    return "".join(rows)


def _status_chart(counts: dict) -> alt.Chart:
    data = pd.DataFrame(
        {
            "Status": list(counts.keys()),
            "Appointments": list(counts.values()),
        }
    )
    return (
        alt.Chart(data)
        .mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5, size=34)
        .encode(
            x=alt.X("Status:N", sort=STATUS_ORDER, axis=alt.Axis(labelAngle=0, title=None)),
            y=alt.Y(
                "Appointments:Q",
                axis=alt.Axis(title=None, tickMinStep=1, grid=False, domain=False),
            ),
            color=alt.Color(
                "Status:N",
                scale=alt.Scale(domain=STATUS_ORDER, range=STATUS_COLORS),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip("Status:N"),
                alt.Tooltip("Appointments:Q", title="Appointments"),
            ],
        )
        .properties(height=205)
        .configure_view(stroke=None)
        .configure_axis(labelColor="#756B64", labelFontSize=11)
    )


def render() -> None:
    """Draw the dashboard page."""
    render_flash()
    page_header(
        "Dashboard",
        "A live view of bookings, availability and status. Every number is calculated from the appointment data.",
        "Overview",
    )

    try:
        stats = api_client.get_dashboard_statistics()
    except Exception as exc:
        st.error(friendly_error(exc))
        st.info("You can keep working in Mock Mode. Set MOCK_MODE=true in the .env file.")
        return

    render_kpi_cards(
        [
            ("Total appointments", stats.get("total", 0), "All bookings in the system"),
            ("Upcoming", stats.get("upcoming", 0), "Confirmed or pending, from now"),
            ("Confirmed", stats.get("confirmed", 0), "Ready to serve"),
            ("Cancelled", stats.get("cancelled", 0), "Not counted as upcoming"),
        ]
    )

    if stats.get("total", 0) == 0:
        st.write("")
        if empty_state(
            "No appointments yet",
            "Book the first appointment. The dashboard and the table fill up automatically.",
            "Book an appointment",
            key="dashboard_empty",
        ):
            goto("Book an Appointment")
        return

    st.write("")
    left, right = st.columns([1.5, 1], gap="large")

    with left:
        with st.container(border=True):
            st.markdown('<div class="panel-title">Appointment status</div>', unsafe_allow_html=True)
            st.markdown(
                '<div class="panel-note">Distribution of all appointments by status</div>',
                unsafe_allow_html=True,
            )
            st.altair_chart(_status_chart(stats.get("status_counts", {})), width="stretch")

    with right:
        with st.container(border=True):
            st.markdown('<div class="panel-title">Available time slots</div>', unsafe_allow_html=True)
            st.markdown(
                f'<div class="panel-note">{format_date(date.today().isoformat())} · '
                f'{stats.get("available_slot_count", 0)} open slots</div>',
                unsafe_allow_html=True,
            )
            st.markdown(
                slot_chips(stats.get("available_slots_today", []), limit=8),
                unsafe_allow_html=True,
            )
            st.caption("Opening hours 9:00 AM – 6:00 PM. A slot is open when no booking overlaps it.")

    st.write("")
    upcoming_col, recent_col = st.columns(2, gap="large")

    with upcoming_col:
        with st.container(border=True):
            st.markdown('<div class="panel-title">Upcoming appointments</div>', unsafe_allow_html=True)
            st.markdown(
                _list_rows(stats.get("upcoming_list", []), "No upcoming appointments."),
                unsafe_allow_html=True,
            )

    with recent_col:
        with st.container(border=True):
            st.markdown('<div class="panel-title">Recent bookings</div>', unsafe_allow_html=True)
            st.markdown(
                _list_rows(stats.get("recent", []), "No bookings yet."),
                unsafe_allow_html=True,
            )

    st.write("")
    with st.container(border=True):
        st.markdown('<div class="panel-title">Appointment details</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="panel-note">Every appointment currently in the system</div>',
            unsafe_allow_html=True,
        )
        all_items = api_client.get_appointments()
        st.dataframe(
            _table_rows(all_items),
            width="stretch",
            hide_index=True,
            column_config={
                "ID": st.column_config.TextColumn("ID", width="small"),
                "Contact": st.column_config.TextColumn("Contact", width="medium"),
            },
        )

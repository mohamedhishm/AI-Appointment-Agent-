"""Small formatting and HTML helpers shared by all pages."""

from __future__ import annotations

import html
from datetime import date, datetime, timedelta

import streamlit as st

STATUS_ORDER = ["Confirmed", "Pending", "Completed", "Cancelled"]


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------


def to_date(value) -> date | None:
    """Convert an ISO string or date to a date, or None."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def format_date(value, with_weekday: bool = True) -> str:
    parsed = to_date(value)
    if parsed is None:
        return str(value)
    return parsed.strftime("%a, %d %b %Y" if with_weekday else "%d %b %Y")


def format_time(value) -> str:
    raw = str(value or "")[:5]
    try:
        hour, minute = raw.split(":")
        hour, minute = int(hour), int(minute)
    except ValueError:
        return raw or "—"
    suffix = "AM" if hour < 12 else "PM"
    return f"{hour % 12 or 12}:{minute:02d} {suffix}"


def format_time_range(start, duration: int) -> str:
    try:
        beginning = datetime.strptime(str(start)[:5], "%H:%M") + timedelta(
            minutes=int(duration or 0)
        )
        return f"{format_time(start)} – {beginning.strftime('%I:%M %p').lstrip('0')}"
    except ValueError:
        return format_time(start)


def format_currency(value) -> str:
    try:
        return f"${float(value):.0f}"
    except (TypeError, ValueError):
        return "$0"


def status_class(status: str) -> str:
    return str(status or "").strip().lower() or "pending"


def status_pill(status: str) -> str:
    label = html.escape(str(status or "Unknown"))
    return f'<span class="pill pill-{status_class(status)}">{label}</span>'


# ---------------------------------------------------------------------------
# Page building blocks
# ---------------------------------------------------------------------------


def page_header(title: str, subtitle: str = "", eyebrow: str = "") -> None:
    eyebrow_html = (
        f'<div class="app-header-eyebrow">{html.escape(eyebrow)}</div>' if eyebrow else ""
    )
    subtitle_html = (
        f"<p>{html.escape(subtitle)}</p>" if subtitle else ""
    )
    st.markdown(
        f'<div class="app-header">{eyebrow_html}<h1>{html.escape(title)}</h1>'
        f"{subtitle_html}</div>",
        unsafe_allow_html=True,
    )


def kpi_card(label: str, value, hint: str = "") -> str:
    hint_html = f'<div class="kpi-hint">{html.escape(hint)}</div>' if hint else ""
    return (
        '<div class="kpi-card">'
        f'<div class="kpi-label">{html.escape(label)}</div>'
        f'<div class="kpi-value">{html.escape(str(value))}</div>'
        f"{hint_html}</div>"
    )


def render_kpi_cards(cards: list[tuple]) -> None:
    """Draw KPI cards. Each card is (label, value, hint)."""
    if not cards:
        return
    columns = st.columns(len(cards), gap="medium")
    for column, card in zip(columns, cards):
        label, value = card[0], card[1]
        hint = card[2] if len(card) > 2 else ""
        with column:
            st.markdown(kpi_card(label, value, hint), unsafe_allow_html=True)


def slot_chips(times: list[str], limit: int = 10) -> str:
    if not times:
        return '<span class="muted-text">No open slots.</span>'
    shown = "".join(f'<span class="slot-chip">{format_time(item)}</span>' for item in times[:limit])
    extra = ""
    if len(times) > limit:
        extra = f'<span class="muted-text">+{len(times) - limit} more</span>'
    return f'<div class="slot-row">{shown}{extra}</div>'


def empty_state(title: str, message: str, action_label: str, key: str) -> bool:
    """Draw an empty state and return True when its action button is pressed."""
    st.markdown(
        '<div class="empty-state">'
        f'<div class="empty-state-title">{html.escape(title)}</div>'
        f'<p>{html.escape(message)}</p>'
        "</div>",
        unsafe_allow_html=True,
    )
    return st.button(action_label, key=key)


def flash(kind: str, message: str) -> None:
    """Store a message for the next run (survives st.rerun)."""
    st.session_state["flash"] = {"kind": kind, "message": message}


def render_flash() -> None:
    stored = st.session_state.pop("flash", None) if "flash" in st.session_state else None
    if not stored:
        return
    message = stored.get("message", "")
    renderer = {
        "success": st.success,
        "error": st.error,
        "warning": st.warning,
        "info": st.info,
    }.get(stored.get("kind"), st.info)
    renderer(message)


def goto(section: str) -> None:
    """Switch to another section on the next run."""
    st.session_state["pending_nav"] = section
    st.rerun()


def friendly_error(exc: Exception) -> str:
    """Return a customer-safe message. Never expose raw exceptions."""
    from api_client import ApiError

    if isinstance(exc, ApiError):
        return str(exc)
    return "Something went wrong. Please try again."


def detail_grid(items: list[tuple[str, str]]) -> str:
    """Render a two-column key/value panel."""
    cells = "".join(
        f'<div class="detail-item"><div class="detail-label">{html.escape(label)}</div>'
        f'<div class="detail-value">{value}</div></div>'
        for label, value in items
    )
    return f'<div class="detail-grid">{cells}</div>'

"""AI Appointment Booking Agent — Streamlit entry point.

Run from the project root:

    streamlit run frontend/app.py

The app works fully in Mock Mode. Set MOCK_MODE=false and API_BASE_URL in the
.env file to talk to the backend instead.
"""

from __future__ import annotations

import sys
from pathlib import Path

FRONTEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = FRONTEND_DIR.parent
for _path in (str(PROJECT_ROOT), str(FRONTEND_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import streamlit as st

import booking_components
import chat_interface
import dashboard
from api_client import api_config
from styles import inject_styles
from utils.session_state import init_session_state, reset_demo_data

SECTIONS = ["Chat Assistant", "Dashboard", "Appointments", "Book an Appointment"]

st.set_page_config(
    page_title="Appointments · Booking assistant",
    page_icon="🗓️",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_styles()
init_session_state()

# A page can ask for a different section with helpers.goto().
_pending_section = st.session_state.pop("pending_nav", None)
if _pending_section in SECTIONS:
    st.session_state["nav_section"] = _pending_section
if st.session_state.get("nav_section") not in SECTIONS:
    st.session_state["nav_section"] = SECTIONS[0]


def _sidebar() -> str:
    cfg = api_config()
    with st.sidebar:
        st.markdown(
            '<div class="brand">'
            '<div class="brand-name">Appointments</div>'
            '<div class="brand-sub">AI booking assistant</div>'
            "</div>",
            unsafe_allow_html=True,
        )
        st.markdown('<p class="sidebar-label">Workspace</p>', unsafe_allow_html=True)
        section = st.radio(
            "Workspace",
            SECTIONS,
            key="nav_section",
            label_visibility="collapsed",
        )

        st.markdown('<div class="sidebar-divider"></div>', unsafe_allow_html=True)
        st.markdown('<p class="sidebar-label">Data source</p>', unsafe_allow_html=True)
        if cfg["mock_mode"]:
            st.markdown(
                '<span class="mode-badge"><span class="mode-dot"></span>Mock mode</span>',
                unsafe_allow_html=True,
            )
            st.markdown(
                '<p class="sidebar-note" style="margin-top:.55rem;">Sample data only. '
                "No backend or API key is needed.</p>",
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<span class="mode-badge"><span class="mode-dot api"></span>API mode</span>',
                unsafe_allow_html=True,
            )
            st.markdown(
                f'<p class="sidebar-note" style="margin-top:.55rem;">{cfg["base_url"]}</p>',
                unsafe_allow_html=True,
            )

        st.markdown('<div class="sidebar-divider"></div>', unsafe_allow_html=True)
        if st.button("Reset demo data", key="reset_demo", use_container_width=True):
            reset_demo_data()
            st.rerun()

        storage_note = (
            "Mock appointments are kept in this browser session."
            if cfg["mock_mode"]
            else "Appointments and chat bookings are stored by the backend."
        )
        st.markdown(
            f'<p class="sidebar-note" style="margin-top:.9rem;">{storage_note}</p>',
            unsafe_allow_html=True,
        )
    return section


section = _sidebar()

if section == "Chat Assistant":
    chat_interface.render()
elif section == "Dashboard":
    dashboard.render()
elif section == "Appointments":
    booking_components.render_appointments_page()
else:
    booking_components.render_booking_page()

"""Shared setup for the standalone page scripts in this folder.

Streamlit skips files that start with an underscore, so this file is not a page.
The main entry point stays frontend/app.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

FRONTEND_DIR = Path(__file__).resolve().parent.parent
if str(FRONTEND_DIR) not in sys.path:
    sys.path.insert(0, str(FRONTEND_DIR))


def setup_page(title: str) -> None:
    """Configure, style and initialise one standalone page."""
    import streamlit as st

    st.set_page_config(
        page_title=f"{title} · Appointments",
        page_icon="🗓️",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    from styles import inject_styles
    from utils.session_state import init_session_state

    inject_styles()
    init_session_state()
    st.session_state["nav_section"] = title
    st.sidebar.caption("Open frontend/app.py for the full application with navigation.")

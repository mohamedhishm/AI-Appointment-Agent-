"""Appointments page.

The full application starts at frontend/app.py. This file lets the section run
on its own.
"""

import _bootstrap

_bootstrap.setup_page("Appointments")

from booking_components import render_appointments_page  # noqa: E402

render_appointments_page()

"""Book an Appointment page.

The full application starts at frontend/app.py. This file lets the section run
on its own.
"""

import _bootstrap

_bootstrap.setup_page("Book an Appointment")

from booking_components import render_booking_page  # noqa: E402

render_booking_page()

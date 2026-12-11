"""Dashboard page.

The full application starts at frontend/app.py. This file lets the section run
on its own.
"""

import _bootstrap

_bootstrap.setup_page("Dashboard")

from dashboard import render  # noqa: E402  (import after the page setup)

render()

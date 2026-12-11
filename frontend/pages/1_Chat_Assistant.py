"""Chat Assistant page.

The full application starts at frontend/app.py. This file lets the section run
on its own.
"""

import _bootstrap

_bootstrap.setup_page("Chat Assistant")

from chat_interface import render  # noqa: E402  (import after the page setup)

render()

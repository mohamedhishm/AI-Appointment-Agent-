import datetime as dt
from zoneinfo import ZoneInfo

import pytest

from agent import BookingAgent, MockBackend, RuleBasedExtractor

NOW = dt.datetime(2026, 12, 12, 12, 52, tzinfo=ZoneInfo("Africa/Cairo"))
TOMORROW = "2026-12-13"


@pytest.fixture
def now():
    return NOW


@pytest.fixture
def make_agent():
    def factory(backend=None, preferences=None, **mock_kwargs):
        backend = backend or MockBackend(clock=lambda: NOW, **mock_kwargs)
        agent = BookingAgent(backend, extractor=RuleBasedExtractor(), clock=lambda: NOW, preferences=preferences)
        return agent, backend
    return factory

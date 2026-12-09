"""Isolate tool tests: temp data dir, no SerpAPI/Brave keys, no per-domain waits, no retry sleeps."""

from __future__ import annotations

import pytest

from agents.core import get_settings
from tools import _util, http


@pytest.fixture(autouse=True)
def isolated_tools(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SERPAPI_API_KEY", "")
    monkeypatch.setenv("BRAVE_API_KEY", "")
    monkeypatch.setenv("PER_DOMAIN_MIN_INTERVAL_S", "0")
    monkeypatch.setenv("HTTP_TIMEOUT_S", "15")
    get_settings.cache_clear()
    monkeypatch.setattr(_util, "RETRY_BACKOFF_S", 0)
    monkeypatch.setattr(http, "RETRY_BACKOFF_S", 0)
    yield
    get_settings.cache_clear()

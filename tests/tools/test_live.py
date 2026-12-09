"""Live smoke tests. Run with `-m network`. No SerpAPI or Brave calls here."""

from __future__ import annotations

import pytest

from tools.crtsh import cert_names
from tools.dns import resolve
from tools.http import fetch

pytestmark = pytest.mark.network


async def test_resolve_nic_in_has_address_or_name_servers():
    info = await resolve("nic.in")
    assert info.error is None
    assert info.a or info.aaaa or info.ns


async def test_cert_names_for_nic_in_are_not_empty():
    names = await cert_names("nic.in")
    assert names
    assert all(n.name.endswith("nic.in") for n in names)


async def test_fetch_india_gov_homepage_returns_html_title():
    result = await fetch("https://www.india.gov.in")
    assert result.error is None
    assert result.status is not None and result.status < 400
    assert result.title

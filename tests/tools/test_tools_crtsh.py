"""tools.crtsh: row parsing, wildcard/newline splitting, retries on 502, one-day cache. Offline."""

from __future__ import annotations

import httpx
import respx

import tools.crtsh as crtsh
from tools.crtsh import cert_names, parse_rows

CRT = "https://crt.sh/"


def test_parse_rows_splits_newlines_strips_wildcards_and_dedupes():
    rows = [
        {
            "issuer_name": "C=US, O=Let's Encrypt",
            "not_before": "2026-01-01T00:00:00",
            "entry_timestamp": "2026-01-02T00:00:00",
            "name_value": "*.satta.example.gov.in\nwww.example.gov.in\nexample.gov.in",
        },
        {
            "issuer_name": "C=US, O=Other",
            "not_before": "2026-03-01T00:00:00",
            "entry_timestamp": "2026-03-02T00:00:00",
            "name_value": "satta.example.gov.in\nother-site.com",
        },
    ]
    names = parse_rows(rows, "example.gov.in")
    assert [n.name for n in names] == ["example.gov.in", "satta.example.gov.in", "www.example.gov.in"]
    satta = next(n for n in names if n.name == "satta.example.gov.in")
    assert satta.first_seen == "2026-01-02T00:00:00"
    assert satta.issuer == "C=US, O=Let's Encrypt"


async def test_cert_names_queries_crtsh_and_caches_for_a_day():
    rows = [{"name_value": "*.dpboss.nic.in\nmail.nic.in", "issuer_name": "CA", "not_before": "2026-02-01"}]
    with respx.mock(assert_all_mocked=True) as rx:
        route = rx.get(CRT, params={"q": "%.nic.in", "output": "json"}).mock(
            return_value=httpx.Response(200, json=rows)
        )
        first = await cert_names("nic.in")
        second = await cert_names("nic.in")
    assert route.call_count == 1
    assert [n.name for n in first] == ["dpboss.nic.in", "mail.nic.in"]
    assert [n.name for n in second] == ["dpboss.nic.in", "mail.nic.in"]


async def test_cert_names_retries_once_on_502_then_succeeds():
    rows = [{"name_value": "casino.example.gov.in", "issuer_name": "CA"}]
    with respx.mock(assert_all_mocked=True) as rx:
        route = rx.get(CRT).mock(side_effect=[httpx.Response(502), httpx.Response(200, json=rows)])
        names = await cert_names("example.gov.in")
    assert route.call_count == 2
    assert [n.name for n in names] == ["casino.example.gov.in"]


async def test_cert_names_gives_up_after_one_retry_and_does_not_cache():
    with respx.mock(assert_all_mocked=True) as rx:
        route = rx.get(CRT).mock(return_value=httpx.Response(502))
        assert await cert_names("example.gov.in") == []
    assert route.call_count == 2  # one request, one retry
    assert crtsh.TIMEOUT_S == 20.0
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(CRT).mock(return_value=httpx.Response(200, json=[]))
        assert await cert_names("example.gov.in") == []


async def test_empty_body_means_no_certificates():
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(CRT).mock(return_value=httpx.Response(200, text=""))
        assert await cert_names("quiet.gov.in") == []

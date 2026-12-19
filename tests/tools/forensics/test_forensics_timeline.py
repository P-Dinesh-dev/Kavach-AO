"""tools.forensics.timeline: spam prefixes, Wayback CDX parsing, cert and index dates, history(). Offline."""

from __future__ import annotations

import asyncio
from datetime import date

import httpx
import respx

import tools.crtsh as crtsh
from tools.forensics import timeline
from tools.forensics.timeline import (
    cert_sightings,
    history,
    index_sightings,
    spam_path_prefixes,
    wayback_first,
)
from tools.models import CertName

CDX = "https://web.archive.org/cdx/search/cdx"
HOST = "ciet.ncert.gov.in"
SPAM_URLS = [
    "https://ciet.ncert.gov.in/betting/maxwin",
    "https://ciet.ncert.gov.in/aviator/maxwin-day",
    "https://ciet.ncert.gov.in/betting/trust-score",
    "https://www.ciet.ncert.gov.in/betting/maxwin?ref=1",
    "https://ciet.ncert.gov.in/slots/free-spin",
    "https://ciet.ncert.gov.in/aviator/predictor",
    "https://ciet.ncert.gov.in/rummy",
    "https://ciet.ncert.gov.in/",
]
HEADER = ["timestamp", "original", "statuscode"]


def test_prefixes_count_segments_seen_twice_most_frequent_first():
    assert spam_path_prefixes(SPAM_URLS) == ["ciet.ncert.gov.in/betting/", "ciet.ncert.gov.in/aviator/"]


def test_prefixes_limit_and_ties_by_first_appearance():
    urls = [
        "https://a.gov.in/x/1",
        "https://a.gov.in/y/1",
        "https://a.gov.in/y/2",
        "https://a.gov.in/x/2",
        "https://a.gov.in/z/1",
    ]
    assert spam_path_prefixes(urls) == ["a.gov.in/x/", "a.gov.in/y/"]  # tie: x appeared first
    assert spam_path_prefixes(urls, limit=1) == ["a.gov.in/x/"]


def test_prefixes_ignore_single_hits_and_root_urls():
    assert spam_path_prefixes(["https://a.gov.in/only", "https://a.gov.in/"]) == []


def _cdx_rows(timestamp: str, original: str) -> list[list[str]]:
    return [HEADER, [timestamp, original, "200"]]


async def test_wayback_prefix_target_uses_prefix_match_and_parses_oldest_capture():
    original = "https://ciet.ncert.gov.in/betting/maxwin"
    with respx.mock(assert_all_mocked=True) as rx:
        route = rx.get(CDX).mock(return_value=httpx.Response(200, json=_cdx_rows("20230115120000", original)))
        sighting, error = await wayback_first("https://ciet.ncert.gov.in/betting/")
    assert error is None
    assert sighting is not None
    assert sighting.source == "wayback"
    assert sighting.first_seen == "2023-01-15"
    assert sighting.url_or_name == original
    assert sighting.detail == f"first archived {original}"
    params = route.calls.last.request.url.params
    assert params["matchType"] == "prefix"
    assert params["limit"] == "1"
    assert params["filter"] == "statuscode:200"
    assert params["fl"] == "timestamp,original,statuscode"


async def test_wayback_exact_target_uses_exact_match():
    with respx.mock(assert_all_mocked=True) as rx:
        route = rx.get(CDX).mock(
            return_value=httpx.Response(200, json=_cdx_rows("20240301000000", "https://x.gov.in/a"))
        )
        sighting, _ = await wayback_first("https://x.gov.in/a")
    assert sighting is not None and sighting.first_seen == "2024-03-01"
    assert route.calls.last.request.url.params["matchType"] == "exact"


async def test_wayback_empty_and_header_only_mean_no_capture():
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(CDX).mock(return_value=httpx.Response(200, json=[]))
        assert await wayback_first("https://a.gov.in/one") == (None, None)
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(CDX).mock(return_value=httpx.Response(200, json=[HEADER]))
        assert await wayback_first("https://a.gov.in/two") == (None, None)


async def test_wayback_503_retries_once_then_returns_error_without_raising():
    with respx.mock(assert_all_mocked=True) as rx:
        route = rx.get(CDX).mock(return_value=httpx.Response(503))
        sighting, error = await wayback_first("https://a.gov.in/three")
    assert sighting is None
    assert error is not None and "503" in error
    assert route.call_count == 2  # one retry


async def test_wayback_timeout_is_an_error_not_an_exception():
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(CDX).mock(side_effect=httpx.ReadTimeout("slow"))
        sighting, error = await wayback_first("https://a.gov.in/four")
    assert sighting is None
    assert error is not None and "timeout" in error


async def test_wayback_caches_a_hit_for_three_days():
    with respx.mock(assert_all_mocked=True) as rx:
        route = rx.get(CDX).mock(
            return_value=httpx.Response(200, json=_cdx_rows("20220101000000", "https://a/x"))
        )
        first, _ = await wayback_first("https://a.gov.in/cached")
        second, _ = await wayback_first("https://a.gov.in/cached")
    assert route.call_count == 1
    assert first == second
    assert second is not None and second.first_seen == "2022-01-01"


def test_cert_sightings_use_earliest_date_for_spam_hosts_only():
    names = [
        CertName(
            name="ciet.ncert.gov.in", not_before="2026-02-01T00:00:00", first_seen="2026-03-01T00:00:00"
        ),
        CertName(name="www.ciet.ncert.gov.in", not_before="2026-01-20T00:00:00"),
        CertName(name="ncert.gov.in", not_before="2019-01-01T00:00:00"),  # not a spam host
        CertName(name="slots.ciet.ncert.gov.in", not_before=""),  # spam host without any date
    ]
    found = cert_sightings(names, ["https://ciet.ncert.gov.in/betting", "www.ciet.ncert.gov.in"])
    assert [(s.url_or_name, s.first_seen) for s in found] == [
        ("ciet.ncert.gov.in", "2026-02-01"),
        ("ciet.ncert.gov.in", "2026-01-20"),
    ]
    assert found[0].source == "cert_log"
    assert found[0].detail == "first certificate for ciet.ncert.gov.in"


def test_index_sightings_parse_all_date_formats_and_skip_undated():
    pages: list[dict[str, object]] = [
        {"url": "https://a/1", "date": "2026-03-14"},
        {"url": "https://a/2", "first_seen": "Mar 14, 2026"},
        {"url": "https://a/3", "published": "14 Mar 2026"},
        {"url": "https://a/4", "date": "March 14, 2026"},
        {"url": "https://a/5", "date": "someday"},
        {"url": "https://a/6"},
        {"url": "https://a/7", "published": "2026-03-14T10:00:00"},
    ]
    found = index_sightings(pages)
    assert [s.url_or_name for s in found] == [
        "https://a/1",
        "https://a/2",
        "https://a/3",
        "https://a/4",
        "https://a/7",
    ]
    assert {s.first_seen for s in found} == {"2026-03-14"}
    assert {s.source for s in found} == {"google_index"}
    assert found[0].detail == "date shown in Google results"


async def test_history_end_to_end_uses_earliest_evidence_and_days_hidden(monkeypatch):
    cert_calls: list[str] = []

    async def fake_certs(domain: str) -> tuple[list[CertName], str | None]:
        cert_calls.append(domain)
        return [CertName(name="ciet.ncert.gov.in", not_before="2025-06-10T00:00:00")], None

    monkeypatch.setattr(crtsh, "cert_names_checked", fake_certs)
    fixtures = {
        "https://ciet.ncert.gov.in/betting/": _cdx_rows(
            "20250901000000", "https://ciet.ncert.gov.in/betting/maxwin"
        ),
        "https://ciet.ncert.gov.in/aviator/": [HEADER],
        "https://ciet.ncert.gov.in/betting/maxwin": _cdx_rows(
            "20251101000000", "https://ciet.ncert.gov.in/betting/maxwin"
        ),
    }

    def cdx_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=fixtures.get(request.url.params["url"], []))

    index_pages: list[dict[str, object]] = [{"url": "https://ciet.ncert.gov.in/rummy", "date": "Jan 2, 2026"}]
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(CDX).mock(side_effect=cdx_handler)
        timeline_result = await history(
            HOST,
            SPAM_URLS,
            ["ciet.ncert.gov.in"],
            index_pages,
            today=date(2026, 12, 19),
        )
    assert cert_calls == ["ncert.gov.in"]  # spam host is a subdomain of ncert.gov.in
    assert timeline_result.host == HOST
    assert timeline_result.first_seen == "2025-06-10"
    assert timeline_result.days_hidden == (date(2026, 12, 19) - date(2025, 6, 10)).days
    sources = [s.source for s in timeline_result.sightings]
    assert sources.count("wayback") == 2  # the betting/ prefix and the betting/maxwin exact URL
    assert sources.count("cert_log") == 1
    assert sources.count("google_index") == 1
    assert timeline_result.errors == []


async def test_history_skips_cert_lookup_when_no_spam_host_is_a_subdomain(monkeypatch):
    calls: list[str] = []

    async def fake_certs(domain: str) -> tuple[list[CertName], str | None]:
        calls.append(domain)
        return [], None

    monkeypatch.setattr(crtsh, "cert_names_checked", fake_certs)
    with respx.mock(assert_all_mocked=True):  # no spam URLs, so no Wayback calls are expected
        result = await history("nic.in", [], ["nic.in"], [{"url": "https://nic.in/x", "date": "2026-02-02"}])
    assert calls == []
    assert result.first_seen == "2026-02-02"


async def test_history_reports_crtsh_failure_and_keeps_other_evidence(monkeypatch):
    async def failing_certs(domain: str) -> tuple[list[CertName], str | None]:
        return [], "crt.sh: HTTP 502; Cert Spotter: timeout"

    monkeypatch.setattr(crtsh, "cert_names_checked", failing_certs)
    with respx.mock(assert_all_mocked=True):  # no spam URLs, so no Wayback calls are expected
        result = await history(
            HOST, [], ["ciet.ncert.gov.in"], [{"url": "https://x", "published": "2026-05-05"}]
        )
    assert result.first_seen == "2026-05-05"
    assert any("certificate log" in e and "Cert Spotter" in e for e in result.errors)


async def test_history_with_no_evidence_returns_empty_timeline(monkeypatch):
    async def no_certs(domain: str) -> tuple[list[CertName], str | None]:
        return [], None

    monkeypatch.setattr(crtsh, "cert_names_checked", no_certs)
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(CDX).mock(return_value=httpx.Response(200, json=[]))
        result = await history(HOST, ["https://ciet.ncert.gov.in/rummy"], [], [], today=date(2026, 12, 19))
    assert result.first_seen is None
    assert result.days_hidden is None
    assert result.sightings == []
    assert result.errors == []


async def test_history_budget_cut_returns_partial_result_and_error(monkeypatch):
    async def slow_wayback(target: str) -> tuple[timeline.Sighting | None, str | None]:
        await asyncio.sleep(5)
        return None, None

    monkeypatch.setattr(timeline, "wayback_first", slow_wayback)
    result = await history(
        HOST,
        ["https://ciet.ncert.gov.in/rummy"],
        [],
        [{"url": "https://ciet.ncert.gov.in/x", "date": "2026-01-01"}],
        today=date(2026, 12, 19),
        budget_s=0.05,
    )
    assert result.first_seen == "2026-01-01"  # index evidence survives the cut
    assert result.days_hidden == (date(2026, 12, 19) - date(2026, 1, 1)).days
    assert any("budget cut" in e for e in result.errors)

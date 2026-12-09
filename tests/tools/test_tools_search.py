"""tools.search: SerpAPI mapping, rich snippets, disk cache, quota guard, no-key path. Offline."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
import respx

from agents.core import get_settings
from tools import search as search_tool
from tools._util import cache_file
from tools.search import SERPAPI_MONTHLY_CAP, search, serp_search, site_search

SERP_URL = "https://serpapi.com/search.json"

ORGANIC = {
    "organic_results": [
        {
            "position": 1,
            "title": "Teen Patti Real Money APK - Free · Android · Game",
            "link": "https://health.wb.gov.in/apps/teen-patti",
            "snippet": "Download the latest version.",
            "rich_snippet": {"top": {"extensions": ["Free", "Android", "Game"]}},
            "rating": 4.5,
        },
        {
            "position": 2,
            "title": "Annual report 2024 | Department of Health",
            "link": "https://health.wb.gov.in/annual-report-2024",
            "snippet": "Annual report of the department.",
        },
    ]
}


def _enable_serpapi(monkeypatch, key: str = "test-key") -> None:
    monkeypatch.setenv("SERPAPI_API_KEY", key)
    get_settings.cache_clear()


async def test_no_key_returns_empty_without_any_request():
    with respx.mock(assert_all_mocked=True) as rx:
        assert await serp_search("teen patti") == []
        assert rx.calls.call_count == 0


async def test_maps_organic_results_and_keeps_rich_snippet_in_extra(monkeypatch):
    _enable_serpapi(monkeypatch)
    with respx.mock(assert_all_mocked=True) as rx:
        route = rx.get(SERP_URL).mock(return_value=httpx.Response(200, json=ORGANIC))
        results = await serp_search("teen patti site:gov.in", num=10)
    assert route.call_count == 1
    params = route.calls[0].request.url.params
    assert params["gl"] == "in" and params["engine"] == "google" and params["num"] == "10"
    assert len(results) == 2
    first = results[0]
    assert first.source == "serpapi"
    assert first.rank == 1
    assert first.url == "https://health.wb.gov.in/apps/teen-patti"
    assert first.extra["rich_line"] == "Free · Android · Game"
    assert first.extra["rating"] == 4.5
    assert first.extra["rich_snippet"]["top"]["extensions"] == ["Free", "Android", "Game"]
    assert "rich_line" not in results[1].extra


async def test_results_are_cached_for_seven_days(monkeypatch):
    _enable_serpapi(monkeypatch)
    with respx.mock(assert_all_mocked=True) as rx:
        route = rx.get(SERP_URL).mock(return_value=httpx.Response(200, json=ORGANIC))
        first = await serp_search("rummy site:nic.in")
        second = await serp_search("rummy site:nic.in")
    assert route.call_count == 1
    assert [r.url for r in first] == [r.url for r in second]
    assert second[0].extra["rich_line"] == "Free · Android · Game"


async def test_quota_guard_refuses_once_the_monthly_cap_is_reached(monkeypatch):
    _enable_serpapi(monkeypatch)
    month = datetime.now(UTC).strftime("%Y-%m")
    usage = cache_file("serpapi", "usage")
    usage.write_text(json.dumps({"month": month, "calls": SERPAPI_MONTHLY_CAP}), encoding="utf-8")
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as rx:
        route = rx.get(SERP_URL).mock(return_value=httpx.Response(200, json=ORGANIC))
        assert await serp_search("brand new query") == []
        assert route.call_count == 0


async def test_quota_counter_increments_per_live_call_and_resets_monthly(monkeypatch):
    _enable_serpapi(monkeypatch)
    usage = cache_file("serpapi", "usage")
    usage.write_text(json.dumps({"month": "2001-01", "calls": 999}), encoding="utf-8")
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(SERP_URL).mock(return_value=httpx.Response(200, json=ORGANIC))
        await serp_search("query one")
    stored = json.loads(usage.read_text(encoding="utf-8"))
    assert stored["month"] == datetime.now(UTC).strftime("%Y-%m")
    assert stored["calls"] == 1


async def test_serpapi_failure_returns_empty_and_is_not_cached(monkeypatch):
    _enable_serpapi(monkeypatch)
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(SERP_URL).mock(return_value=httpx.Response(401, json={"error": "Invalid API key"}))
        assert await serp_search("anything") == []
    assert not cache_file("serpapi", _key_for("anything")).exists()


def _key_for(query: str) -> str:
    return search_tool._cache_key(query, 0, 10)


async def test_site_search_builds_site_query_with_quoted_phrases(monkeypatch):
    captured: list[str] = []

    async def fake_search(query, num=10):
        captured.append(query)
        return []

    monkeypatch.setattr(search_tool, "search", fake_search)
    await site_search("https://health.wb.gov.in/", ["teen patti", "rummy", "  "])
    assert captured == ['site:health.wb.gov.in ("teen patti" OR rummy)']


async def test_search_merges_sources_and_dedupes_by_url(monkeypatch):
    async def fake_serp(query, num=10, *, page=0):
        from tools.models import SearchResult

        return [
            SearchResult(query=query, title="A", url="https://www.a.gov.in/page/", source="serpapi"),
            SearchResult(query=query, title="B", url="https://b.gov.in/x", source="serpapi"),
        ]

    async def fake_brave(query, num=10):
        from tools.models import SearchResult

        return [
            SearchResult(query=query, title="A again", url="https://a.gov.in/page", source="brave"),
            SearchResult(query=query, title="C", url="https://c.gov.in/", source="brave"),
        ]

    monkeypatch.setattr(search_tool, "serp_search", fake_serp)
    monkeypatch.setattr(search_tool, "brave_search", fake_brave)
    merged = await search("q")
    assert [r.title for r in merged] == ["A", "B", "C"]

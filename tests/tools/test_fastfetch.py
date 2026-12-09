"""tools.fastfetch: batch client for the Go fetcher, with fallback to tools.http. Offline (respx)."""

from __future__ import annotations

import json

import httpx
import respx

from agents.core import get_settings
from tools import fastfetch
from tools import http as http_tool
from tools.models import FetchResult

BASE = "http://fastfetch.test:8090"


def _wire_result(url: str, profile: str, title: str = "Remote title") -> dict:
    return {
        "url": url,
        "profile": profile,
        "final_url": url,
        "status": 200,
        "headers": {"content-type": "text/html"},
        "content_type": "text/html",
        "html": f"<title>{title}</title>",
        "title": title,
        "redirect_chain": [{"url": url, "status": 302, "location": url + "x", "via": "http"}],
        "elapsed_ms": 7,
        "error": None,
        "timed_out": False,
        "blocked_download": False,
    }


def _echo_handler(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    return httpx.Response(200, json={"results": [_wire_result(u, body["profile"]) for u in body["urls"]]})


def _use_remote(monkeypatch) -> None:
    monkeypatch.setenv("FASTFETCH_URL", BASE)
    get_settings.cache_clear()


def _fake_fetch(monkeypatch, calls: list[str]) -> None:
    async def fake(url: str, profile: str = "desktop", **_: object) -> FetchResult:
        calls.append(url)
        return FetchResult(url=url, profile=profile, final_url=url, title="python fallback")

    monkeypatch.setattr(http_tool, "fetch", fake)


async def test_posts_batch_and_parses_results(monkeypatch):
    _use_remote(monkeypatch)
    with respx.mock:
        route = respx.post(f"{BASE}/fetch-batch").mock(side_effect=_echo_handler)
        results = await fastfetch.fetch_batch(["https://a.gov.in/", "https://b.gov.in/"], "mobile_google")

    sent = json.loads(route.calls.last.request.content)
    assert sent["profile"] == "mobile_google"
    assert sent["urls"] == ["https://a.gov.in/", "https://b.gov.in/"]
    assert sent["max_body"] == 3 * 1024 * 1024
    assert [r.url for r in results] == ["https://a.gov.in/", "https://b.gov.in/"]
    assert all(isinstance(r, FetchResult) for r in results)
    assert results[0].title == "Remote title"
    assert results[0].redirect_chain[0].status == 302
    assert results[0].profile == "mobile_google"


async def test_large_input_is_chunked(monkeypatch):
    _use_remote(monkeypatch)
    urls = [f"https://site{i}.gov.in/" for i in range(30)]
    with respx.mock:
        route = respx.post(f"{BASE}/fetch-batch").mock(side_effect=_echo_handler)
        results = await fastfetch.fetch_batch(urls)

    assert route.call_count == 2
    assert [len(json.loads(c.request.content)["urls"]) for c in route.calls] == [25, 5]
    assert [r.url for r in results] == urls


async def test_empty_setting_uses_python_fetcher(monkeypatch):
    monkeypatch.setenv("FASTFETCH_URL", "")
    get_settings.cache_clear()
    calls: list[str] = []
    _fake_fetch(monkeypatch, calls)

    results = await fastfetch.fetch_batch(["https://a.gov.in/", "https://b.gov.in/"], "desktop")

    assert sorted(calls) == ["https://a.gov.in/", "https://b.gov.in/"]
    assert [r.url for r in results] == ["https://a.gov.in/", "https://b.gov.in/"]
    assert results[0].profile == "desktop"


async def test_unreachable_service_falls_back(monkeypatch):
    _use_remote(monkeypatch)
    calls: list[str] = []
    _fake_fetch(monkeypatch, calls)
    with respx.mock:
        respx.post(f"{BASE}/fetch-batch").mock(side_effect=httpx.ConnectError("connection refused"))
        results = await fastfetch.fetch_batch(["https://a.gov.in/"])

    assert calls == ["https://a.gov.in/"]
    assert results[0].title == "python fallback"


async def test_error_status_falls_back(monkeypatch):
    _use_remote(monkeypatch)
    calls: list[str] = []
    _fake_fetch(monkeypatch, calls)
    with respx.mock:
        respx.post(f"{BASE}/fetch-batch").mock(return_value=httpx.Response(503, json={"detail": "busy"}))
        results = await fastfetch.fetch_batch(["https://a.gov.in/", "https://b.gov.in/"])

    assert sorted(calls) == ["https://a.gov.in/", "https://b.gov.in/"]
    assert len(results) == 2


async def test_failure_mid_way_keeps_finished_chunks(monkeypatch):
    _use_remote(monkeypatch)
    calls: list[str] = []
    _fake_fetch(monkeypatch, calls)
    urls = [f"https://site{i}.gov.in/" for i in range(30)]
    state = {"n": 0}

    def flaky(request: httpx.Request) -> httpx.Response:
        state["n"] += 1
        if state["n"] == 1:
            return _echo_handler(request)
        raise httpx.ReadTimeout("read timed out")

    with respx.mock:
        respx.post(f"{BASE}/fetch-batch").mock(side_effect=flaky)
        results = await fastfetch.fetch_batch(urls)

    assert calls == urls[25:]
    assert [r.url for r in results] == urls
    assert results[0].title == "Remote title"
    assert results[-1].title == "python fallback"


async def test_empty_input_makes_no_request(monkeypatch):
    _use_remote(monkeypatch)
    with respx.mock(assert_all_called=False) as mock:
        route = mock.post(f"{BASE}/fetch-batch")
        assert await fastfetch.fetch_batch([]) == []
    assert route.call_count == 0

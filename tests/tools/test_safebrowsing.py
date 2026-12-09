"""Safe Browsing v4 client, offline: respx mocks the API, no key or a bad key never reaches the network."""

from __future__ import annotations

import json

import httpx
import respx

from agents.core import Settings
from tools import safebrowsing
from tools.safebrowsing import ENDPOINT, SafeBrowsingResult, check_urls

KEY = "test-key-not-real"


def _settings(key: str) -> Settings:
    return Settings(_env_file=None, google_safe_browsing_api_key=key)


def _use_key(monkeypatch, key: str) -> None:
    monkeypatch.setattr(safebrowsing, "get_settings", lambda: _settings(key))


async def test_no_key_means_not_checked_and_no_network(monkeypatch) -> None:
    _use_key(monkeypatch, "")
    with respx.mock(assert_all_called=False) as router:
        route = router.post(ENDPOINT).mock(return_value=httpx.Response(200, json={}))
        result = await check_urls(["https://example.gov.in/"])
    assert result == SafeBrowsingResult(checked=False, threats={}, error=None)
    assert route.call_count == 0


async def test_matches_are_grouped_by_url_and_request_is_well_formed(monkeypatch) -> None:
    _use_key(monkeypatch, KEY)
    url = "https://bad.example.in/page"
    reply = {
        "matches": [
            {"threatType": "MALWARE", "threat": {"url": url}},
            {"threatType": "SOCIAL_ENGINEERING", "threat": {"url": url}},
            {"threatType": "MALWARE", "threat": {"url": url}},  # duplicate type, kept once
        ]
    }
    with respx.mock(assert_all_called=True) as router:
        route = router.post(ENDPOINT).mock(return_value=httpx.Response(200, json=reply))
        result = await check_urls([url, url, "  "])
    assert result.checked is True
    assert result.error is None
    assert result.threats == {url: ["MALWARE", "SOCIAL_ENGINEERING"]}
    sent = route.calls.last.request
    assert sent.url.params["key"] == KEY
    body = json.loads(sent.content)
    assert set(body["threatInfo"]["threatTypes"]) == {
        "MALWARE", "SOCIAL_ENGINEERING", "UNWANTED_SOFTWARE", "POTENTIALLY_HARMFUL_APPLICATION",
    }
    assert body["threatInfo"]["threatEntries"] == [{"url": url}]  # de-duplicated, blank dropped


async def test_clean_answer_is_checked_with_no_threats(monkeypatch) -> None:
    _use_key(monkeypatch, KEY)
    with respx.mock:
        respx.post(ENDPOINT).mock(return_value=httpx.Response(200, json={}))
        result = await check_urls(["https://incometax.gov.in/"])
    assert result.checked is True
    assert result.threats == {}


async def test_api_error_is_reported_and_key_never_appears(monkeypatch) -> None:
    _use_key(monkeypatch, KEY)
    monkeypatch.setattr(safebrowsing, "ATTEMPTS", 1)
    with respx.mock:
        respx.post(ENDPOINT).mock(return_value=httpx.Response(400, json={"error": "bad request"}))
        result = await check_urls(["https://x.gov.in/"])
    assert result.checked is False
    assert result.error == "HTTP 400"
    assert KEY not in json.dumps(result.model_dump())


async def test_network_error_is_reported_without_the_url(monkeypatch) -> None:
    _use_key(monkeypatch, KEY)
    monkeypatch.setattr(safebrowsing, "ATTEMPTS", 2)
    monkeypatch.setattr(safebrowsing.asyncio, "sleep", _no_sleep)
    with respx.mock:
        respx.post(ENDPOINT).mock(side_effect=httpx.ConnectError(f"boom {KEY}"))
        result = await check_urls(["https://x.gov.in/"])
    assert result.checked is False
    assert result.error == "ConnectError"
    assert KEY not in json.dumps(result.model_dump())


async def test_retry_then_success(monkeypatch) -> None:
    _use_key(monkeypatch, KEY)
    monkeypatch.setattr(safebrowsing.asyncio, "sleep", _no_sleep)
    with respx.mock:
        respx.post(ENDPOINT).mock(
            side_effect=[httpx.Response(503), httpx.Response(200, json={"matches": []})]
        )
        result = await check_urls(["https://x.gov.in/"])
    assert result.checked is True


async def test_no_urls_returns_checked_without_calls(monkeypatch) -> None:
    _use_key(monkeypatch, KEY)
    with respx.mock(assert_all_called=False) as router:
        route = router.post(ENDPOINT).mock(return_value=httpx.Response(200, json={}))
        result = await check_urls([])
    assert result.checked is True
    assert route.call_count == 0


async def _no_sleep(_seconds: float) -> None:
    return None

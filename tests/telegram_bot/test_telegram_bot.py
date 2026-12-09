"""Telegram bot, offline: the Bot API is mocked with respx, the check logic is faked, nothing reaches the network."""

from __future__ import annotations

import json
import logging

import httpx
import pytest
import respx

from agents.core import Settings
from apps.api.kavach_api.check import RateLimiter
from apps.api.kavach_api.store import MemoryStore
from apps.telegram_bot import bot as tbot

TOKEN = "123456:TEST-TOKEN-NOT-REAL"
API = f"https://api.telegram.org/bot{TOKEN}"
CHAT = 4242


def _settings(token: str = TOKEN) -> Settings:
    return Settings(_env_file=None, telegram_bot_token=token, telegram_chat_id="")


def _update(text: str, update_id: int = 1) -> dict:
    return {"update_id": update_id, "message": {"message_id": 9, "chat": {"id": CHAT, "type": "private"}, "text": text}}


async def _handle(text: str, *, limiter: RateLimiter | None = None, client: httpx.AsyncClient) -> None:
    await tbot.handle_update(
        _update(text), tbot.BotApi(TOKEN, client), store=MemoryStore(), settings=_settings(),
        limiter=limiter or RateLimiter(limit=100, window_s=60),
    )


def _sent_texts(route) -> list[str]:
    return [json.loads(call.request.content)["text"] for call in route.calls]


def _fake_result(verdict: str = "lookalike", host: str = "incometax-refund.in") -> dict:
    return {
        "url": f"https://{host}/", "host": host, "verdict": verdict,
        "reasons": ["This is not an official government domain. It imitates incometax.gov.in."],
        "official": False, "on_watchlist": False, "lookalike_of": "incometax.gov.in",
        "safe_browsing": {"checked": True, "threats": []},
        "quick": {"status": 200, "final_url": f"https://{host}/", "redirect_chain": [], "spam_terms": [],
                  "title": "x", "error": None},
        "checked_at": "2026-12-10T00:00:00+00:00",
    }


async def test_start_explains_kavach_and_says_it_is_passive() -> None:
    with respx.mock(assert_all_called=True) as router:
        route = router.post(f"{API}/sendMessage").mock(return_value=httpx.Response(200, json={"ok": True, "result": {}}))
        async with httpx.AsyncClient() as client:
            await _handle("/start", client=client)
    text = _sent_texts(route)[0]
    assert "Kavach" in text
    assert "never logs in" in text
    assert json.loads(route.calls.last.request.content)["chat_id"] == CHAT


async def test_check_command_replies_with_verdict_and_reasons(monkeypatch) -> None:
    seen: list[str] = []

    async def fake_check(url, *, store, settings=None):
        seen.append(url)
        return _fake_result()

    monkeypatch.setattr(tbot, "check_link", fake_check)
    with respx.mock(assert_all_called=True) as router:
        route = router.post(f"{API}/sendMessage").mock(return_value=httpx.Response(200, json={"ok": True, "result": {}}))
        async with httpx.AsyncClient() as client:
            await _handle("/check https://incometax-refund.in/apply", client=client)
    assert seen == ["https://incometax-refund.in/apply"]
    text = _sent_texts(route)[0]
    assert text.startswith("incometax-refund.in")
    assert "FAKE COPY" in text
    assert "imitates incometax.gov.in" in text


async def test_check_command_accepts_bot_mention_and_bare_domain(monkeypatch) -> None:
    seen: list[str] = []

    async def fake_check(url, *, store, settings=None):
        seen.append(url)
        return _fake_result("official", "incometax.gov.in")

    monkeypatch.setattr(tbot, "check_link", fake_check)
    with respx.mock:
        router = respx.post(f"{API}/sendMessage").mock(return_value=httpx.Response(200, json={"ok": True}))
        async with httpx.AsyncClient() as client:
            await _handle("/check@KavachBot incometax.gov.in", client=client)
    assert seen == ["incometax.gov.in"]
    assert router.call_count == 1


async def test_pasted_link_in_free_text_gets_the_same_check(monkeypatch) -> None:
    seen: list[str] = []

    async def fake_check(url, *, store, settings=None):
        seen.append(url)
        return _fake_result()

    monkeypatch.setattr(tbot, "check_link", fake_check)
    with respx.mock:
        respx.post(f"{API}/sendMessage").mock(return_value=httpx.Response(200, json={"ok": True}))
        async with httpx.AsyncClient() as client:
            await _handle("is this right? https://incometax-refund.in/apply.", client=client)
    assert seen == ["https://incometax-refund.in/apply"]


async def test_plain_chat_without_link_is_ignored(monkeypatch) -> None:
    called: list[str] = []

    async def fake_check(url, *, store, settings=None):
        called.append(url)
        return _fake_result()

    monkeypatch.setattr(tbot, "check_link", fake_check)
    with respx.mock(assert_all_called=False) as router:
        route = router.post(f"{API}/sendMessage").mock(return_value=httpx.Response(200, json={"ok": True}))
        async with httpx.AsyncClient() as client:
            await _handle("good morning everyone", client=client)
    assert called == []
    assert route.call_count == 0


async def test_check_without_link_asks_for_one() -> None:
    with respx.mock:
        route = respx.post(f"{API}/sendMessage").mock(return_value=httpx.Response(200, json={"ok": True}))
        async with httpx.AsyncClient() as client:
            await _handle("/check", client=client)
    assert "Send /check followed by the link" in _sent_texts(route)[0]


async def test_refused_link_gets_the_plain_english_reason() -> None:
    with respx.mock:
        route = respx.post(f"{API}/sendMessage").mock(return_value=httpx.Response(200, json={"ok": True}))
        async with httpx.AsyncClient() as client:
            await _handle("/check ftp://files.gov.in/", client=client)
    assert "Only http and https links can be checked." in _sent_texts(route)[0]


async def test_rate_limit_replies_with_wait_message(monkeypatch) -> None:
    calls: list[str] = []

    async def fake_check(url, *, store, settings=None):
        calls.append(url)
        return _fake_result()

    monkeypatch.setattr(tbot, "check_link", fake_check)
    limiter = RateLimiter(limit=1, window_s=60)
    with respx.mock:
        route = respx.post(f"{API}/sendMessage").mock(return_value=httpx.Response(200, json={"ok": True}))
        async with httpx.AsyncClient() as client:
            await _handle("/check https://a.gov.in/", limiter=limiter, client=client)
            await _handle("/check https://b.gov.in/", limiter=limiter, client=client)
    assert len(calls) == 1
    assert _sent_texts(route)[1] == tbot.WAIT_TEXT


async def test_message_text_is_not_logged_beyond_the_host(monkeypatch, caplog) -> None:
    async def fake_check(url, *, store, settings=None):
        return _fake_result()

    monkeypatch.setattr(tbot, "check_link", fake_check)
    caplog.set_level(logging.DEBUG)
    secret_text = "/check https://incometax-refund.in/apply?token=SECRET123 and my phone is 9999"
    with respx.mock:
        respx.post(f"{API}/sendMessage").mock(return_value=httpx.Response(200, json={"ok": True}))
        async with httpx.AsyncClient() as client:
            await _handle(secret_text, client=client)
    logged = caplog.text
    assert "SECRET123" not in logged
    assert "9999" not in logged
    assert "verdict=lookalike" in logged


async def test_polling_advances_offset_and_stops_on_a_rejected_token(monkeypatch, capsys) -> None:
    offsets: list[int] = []

    def updates(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        offsets.append(body["offset"])
        if len(offsets) == 1:
            return httpx.Response(200, json={"ok": True, "result": [_update("/start", update_id=77)]})
        return httpx.Response(401, json={"ok": False, "description": "Unauthorized"})

    with respx.mock:
        respx.post(f"{API}/getUpdates").mock(side_effect=updates)
        respx.post(f"{API}/sendMessage").mock(return_value=httpx.Response(200, json={"ok": True}))
        code = await tbot.run(_settings())
    assert code == 1
    assert offsets == [0, 78]
    assert "token rejected" in capsys.readouterr().out


async def test_missing_token_prints_a_note_and_exits_zero(capsys) -> None:
    code = await tbot.run(_settings(token=""))
    assert code == 0
    assert "TELEGRAM_BOT_TOKEN is not set" in capsys.readouterr().out


def test_module_entry_point_exists() -> None:
    import importlib.util

    assert importlib.util.find_spec("apps.telegram_bot.__main__") is not None
    assert callable(tbot.main)


@pytest.mark.parametrize("verdict", ["compromised", "dangerous", "lookalike", "official", "unknown", "no_known_issues"])
def test_every_verdict_has_a_plain_headline(verdict: str) -> None:
    assert tbot.HEADLINES[verdict]
    text = tbot.format_reply(_fake_result(verdict))
    assert tbot.HEADLINES[verdict] in text

"""fetch_seen: the Googlebot view, or a phone visitor's view when the site blocks fake Googlebots."""

from __future__ import annotations

import tools.http as http
from tools.models import FetchResult


def _install(monkeypatch, pages):
    calls = []

    async def fake(url, profile="desktop", **kw):
        calls.append(profile)
        return pages[profile](url, profile)

    monkeypatch.setattr(http, "fetch", fake)
    return calls


def ok(html):
    return lambda url, p: FetchResult(url=url, profile=p, status=200, title="NSS", html=html)


async def test_googlebot_view_is_used_when_served(monkeypatch):
    calls = _install(monkeypatch, {"googlebot": ok("<p>bot</p>"), "mobile_google": ok("<p>phone</p>")})
    r = await http.fetch_seen("https://x.edu.in/")
    assert r.profile == "googlebot" and calls == ["googlebot"]


async def test_403_for_googlebot_falls_back_to_phone_view(monkeypatch):
    blocked = lambda url, p: FetchResult(url=url, profile=p, status=403, title="403 Forbidden", html="x")  # noqa: E731
    calls = _install(monkeypatch, {"googlebot": blocked, "mobile_google": ok("<p>Togel Online</p>")})
    r = await http.fetch_seen("https://x.edu.in/nss/")
    assert r.profile == "mobile_google" and "Togel" in r.html and calls == ["googlebot", "mobile_google"]


async def test_cloudflare_challenge_counts_as_blocked(monkeypatch):
    challenge = lambda url, p: FetchResult(url=url, profile=p, status=200, title="Just a moment...", html="cf")  # noqa: E731
    _install(monkeypatch, {"googlebot": challenge, "mobile_google": ok("<p>home</p>")})
    assert (await http.fetch_seen("https://x.edu.in/")).profile == "mobile_google"


async def test_both_blocked_returns_the_googlebot_result(monkeypatch):
    blocked = lambda url, p: FetchResult(url=url, profile=p, status=403, title="Forbidden", html="x")  # noqa: E731
    _install(monkeypatch, {"googlebot": blocked, "mobile_google": blocked})
    r = await http.fetch_seen("https://x.edu.in/")
    assert r.profile == "googlebot" and r.status == 403

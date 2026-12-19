"""SSRF guard: every fetch refuses private or internal addresses by default (lab mode excepted)."""

import tools.http as http


async def test_fetch_refuses_a_private_address_by_default(monkeypatch):
    async def private(url: str) -> bool:
        return True

    async def never(*a, **k):
        raise AssertionError("no request may be sent to a private address")

    monkeypatch.setattr(http, "_resolves_private", private)
    monkeypatch.setattr(http, "_request", never)
    result = await http.fetch("https://internal.example.gov.in/")
    assert result.error == "blocked: address is private or reserved"


async def test_lab_mode_allows_the_local_test_site(monkeypatch):
    from agents.core.settings import Settings

    checked: list[str] = []

    async def private(url: str) -> bool:
        checked.append(url)
        return True

    monkeypatch.setattr(http, "get_settings", lambda: Settings(allow_lab_targets=True))
    monkeypatch.setattr(http, "_resolves_private", private)

    async def fake_request(profile, url, timeout):  # noqa: ASYNC109 - mirrors _request's signature
        raise RuntimeError("stop after the guard")

    monkeypatch.setattr(http, "_request", fake_request)
    try:
        await http.fetch("http://127.0.0.1:8088/")
    except RuntimeError:
        pass
    assert checked == []  # the guard is off in lab mode

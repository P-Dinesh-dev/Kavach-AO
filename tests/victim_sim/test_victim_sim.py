"""Victim simulator tests. Offline: the browser pool and session are fakes, the AI picker is a scripted fake,
and the soft-404 probe is patched. Real tools.scoring / tools.diff run on the fake pages.

Run with:  scripts/py -m pytest tests/victim_sim -q
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

import pytest

from agents.core import AgentContext, FakeLLM, LLMError, null_emitter
from agents.core.settings import Settings
from agents.victim_sim import VictimSimAgent
from agents.victim_sim import agent as vs
from tools.models import Hop, Soft404Result

ORIGIN = "https://sujogportal.odisha.gov.in/"  # official host: a hijack off it is reportable
CLEAN_PAGE = "<html><title>Portal</title><body>Notices and tenders for the public</body></html>"
SAFE_PAGE = (
    "<html><title>Portal</title><body>Notices and tenders "
    '<a href="/notices">Notices</a>'
    '<a href="/apk-download">Mobile app</a>'
    '<a href="/download-app">Download the app</a>'
    '<a href="https://slot-win.xyz/">Partner</a>'
    '<a href="/login">Login</a>'
    '<a href="/tenders/2026">Tenders 2026</a>'
    '<a href="/casino-deals">Deals</a>'
    "</body></html>"
)
SPAM_PAGE = "<html><title>Slot Gacor Maxwin</title><body>Daftar togel slot gacor hari ini</body></html>"


class FakeSession:
    """Mimics tools.browser.BrowserSession: url, goto, screenshot, scroll, click, html, title, last_error."""

    def __init__(
        self,
        start: str,
        pages: dict[str, str],
        *,
        delayed: str | None = None,
        delay_reads: int = 0,
        clicks: dict[str, str] | None = None,
        last_error: str | None = None,
    ) -> None:
        self._url = start
        self.pages = pages
        self.delayed = delayed  # a JS redirect that fires only after `delay_reads` reads of session.url
        self.delay_reads = delay_reads
        self._reads = 0
        self.clicks = clicks or {}
        self.last_error = last_error
        self.selectors: list[str] = []
        self.actions: list[str] = []
        self.shots: list[str] = []

    @property
    def url(self) -> str:
        self._reads += 1
        if self.delayed and self._reads >= self.delay_reads:
            self._url = self.delayed
        return self._url

    async def goto(self, url: str, wait: str = "networkidle", timeout_ms: int = 30_000) -> list[Hop]:
        self._url = url
        return [Hop(url=url, via="browser")]

    async def screenshot(self, label: str) -> str:
        self.shots.append(label)
        return f"scan/{label}.png"

    async def scroll(self, dy: float) -> None:
        self.actions.append("scroll")

    async def click(self, selector: str) -> None:
        self.selectors.append(selector)
        if selector not in self.clicks:
            raise RuntimeError(f"element not visible: {selector}")
        self._url = self.clicks[selector]

    async def html(self) -> str:
        return self.pages.get(self._url, "")

    async def title(self) -> str:
        return "page"


class FakePool:
    def __init__(self, session: FakeSession | None, *, live: bool = True, raise_on_open: bool = False) -> None:
        self.session_obj = session
        self.live = live
        self.raise_on_open = raise_on_open
        self.opened = 0

    async def available(self, timeout_s: float = 2.0) -> bool:
        return self.live

    @asynccontextmanager
    async def session(self, agent: str, emit: Any, profile: str = "desktop"):
        self.opened += 1
        if self.raise_on_open:
            raise RuntimeError("playwright connect failed")
        yield self.session_obj


class ScriptedLLM(FakeLLM):
    """Returns the next scripted NextAction per call; `fail=True` makes every call raise like an LLMError."""

    def __init__(self, actions: list[dict] | None = None, *, fail: bool = False) -> None:
        super().__init__()
        self.actions = list(actions or [])
        self.fail = fail
        self.prompts: list[str] = []

    async def judge(self, system, user, schema, *, tier="fast", purpose="", emit=None, attempts=2):  # type: ignore[override]
        self.prompts.append(user)
        if self.fail:
            raise LLMError("all models failed: test")
        if not self.actions:
            return schema.model_validate({"action": "stop"})
        return schema.model_validate(self.actions.pop(0))


@pytest.fixture(autouse=True)
def fast_and_offline(monkeypatch):
    # Shrink the real-time waits so the 10 s redirect watch runs in milliseconds.
    monkeypatch.setattr(vs, "POLL_S", 0.001)
    monkeypatch.setattr(vs, "REDIRECT_WAIT_S", 0.05)
    monkeypatch.setattr(vs, "TAP_WAIT_S", 0.02)
    monkeypatch.setattr(vs, "WAIT_ACTION_S", 0.001)

    async def no_soft404(domain: str, profile: str = "googlebot") -> Soft404Result:
        return Soft404Result(domain=domain, probe_url=f"https://{domain}/zq81", status=404)

    monkeypatch.setattr("tools.soft404.check", no_soft404)


def make_agent(llm: FakeLLM, pool: FakePool) -> VictimSimAgent:
    ctx = AgentContext(settings=Settings(_env_file=None), llm=llm, browser=pool)
    return VictimSimAgent(ctx)


async def run_visit(agent: VictimSimAgent, target: str = ORIGIN):
    return await agent.scan(target, null_emitter("victim_sim", "test"))


# --- redirects ------------------------------------------------------------------------------------


async def test_redirect_after_delay_is_detected():
    session = FakeSession(
        ORIGIN,
        {ORIGIN: SAFE_PAGE, "https://slot-win.xyz/": SPAM_PAGE},
        delayed="https://slot-win.xyz/",
        delay_reads=3,  # the JS redirect fires a few polls after arrival, inside the 10 s window
    )
    agent = make_agent(ScriptedLLM([{"action": "stop"}]), FakePool(session))

    findings = await run_visit(agent)

    assert len(findings) == 1
    f = findings[0]
    assert f.kind == "redirect_hijack"
    assert f.data["final_host"] == "slot-win.xyz"
    assert f.data["off_site"] is True
    assert "slot-win.xyz" in " ".join(f.data["hops"])
    assert f.data["hops"][0] == ORIGIN
    assert f.evidence[0].startswith(ORIGIN)
    assert len(f.data["screenshots"]) >= 1  # arrival shot is always taken


async def test_off_site_landing_without_spam_is_still_a_hijack():
    session = FakeSession(ORIGIN, {ORIGIN: CLEAN_PAGE, "https://random-host.example.com/": CLEAN_PAGE},
                          delayed="https://random-host.example.com/", delay_reads=2)
    agent = make_agent(ScriptedLLM([{"action": "stop"}]), FakePool(session))

    findings = await run_visit(agent)

    assert findings[0].kind == "redirect_hijack"
    assert findings[0].severity == 75
    assert findings[0].data["spam_terms"] == []


async def test_clean_visit_stays_on_official_site():
    session = FakeSession(ORIGIN, {ORIGIN: CLEAN_PAGE})
    agent = make_agent(ScriptedLLM([{"action": "stop"}]), FakePool(session))

    findings = await run_visit(agent)

    assert findings[0].kind == "clean"
    assert findings[0].severity == 0
    assert findings[0].data["final_host"] == "sujogportal.odisha.gov.in"


# --- safe menu -------------------------------------------------------------------------------------


def test_safe_menu_never_offers_download_apk_gambling_offsite_or_login_links():
    from tools import scoring

    items = vs.safe_menu(SAFE_PAGE, ORIGIN, "sujogportal.odisha.gov.in", scoring)

    labels_and_urls = " ".join(f"{i.label} {i.url}" for i in items).lower()
    assert [i.url for i in items] == [ORIGIN + "notices", ORIGIN + "tenders/2026"]
    for banned in ("apk", "download", "casino", "slot-win", "login", "partner"):
        assert banned not in labels_and_urls


async def test_unsafe_links_are_never_shown_to_the_ai_or_tapped():
    session = FakeSession(
        ORIGIN,
        {ORIGIN: SAFE_PAGE, ORIGIN + "notices": CLEAN_PAGE},
        clicks={"a[href] >> nth=0": ORIGIN + "notices"},  # dom index 0 = /notices, the only safe link to tap
    )
    llm = ScriptedLLM([
        {"action": "tap_link", "link_index": 0, "reason": "notices"},  # valid menu number
        {"action": "tap_link", "link_index": 2, "reason": "out of range"},  # refused: falls back to rules
    ])
    agent = make_agent(llm, FakePool(session))

    findings = await run_visit(agent)

    menu_section = llm.prompts[0].split("Safe menu of same-site links:")[1]
    for banned in ("apk", "download", "casino", "slot-win", "login", "partner"):
        assert banned not in menu_section.lower()
    assert session.selectors == ["a[href] >> nth=0"]  # only the safe link was ever tapped
    assert findings[0].kind == "clean"


# --- failures and fallbacks ------------------------------------------------------------------------


async def test_llm_failure_falls_back_to_one_scroll_then_stop():
    session = FakeSession(ORIGIN, {ORIGIN: CLEAN_PAGE})
    agent = make_agent(ScriptedLLM(fail=True), FakePool(session))

    findings = await run_visit(agent)

    assert session.actions == ["scroll"]  # rule fallback: scroll once, then stop
    assert len(session.shots) == 2  # arrival + the one scroll
    assert findings[0].kind == "clean"
    assert findings[0].data["ai_used"] is False


async def test_browser_offline_is_retry_later_never_clean():
    pool = FakePool(None, live=False)
    agent = make_agent(ScriptedLLM(), pool)

    findings = await run_visit(agent)

    assert findings[0].kind == "retry_later"
    assert pool.opened == 0  # no desktop was leased


async def test_session_open_failure_is_retry_later():
    agent = make_agent(ScriptedLLM(), FakePool(None, raise_on_open=True))

    findings = await run_visit(agent)

    assert findings[0].kind == "retry_later"
    assert "RuntimeError" in findings[0].summary


async def test_navigation_error_is_retry_later_never_clean():
    session = FakeSession(ORIGIN, {ORIGIN: CLEAN_PAGE}, last_error="TimeoutError: navigation timed out")
    agent = make_agent(ScriptedLLM(), FakePool(session))

    findings = await run_visit(agent)

    assert findings[0].kind == "retry_later"
    assert "timed out" in findings[0].summary


async def test_at_most_five_actions_then_the_visit_ends():
    session = FakeSession(ORIGIN, {ORIGIN: CLEAN_PAGE})
    agent = make_agent(ScriptedLLM([{"action": "wait"}] * 5), FakePool(session))

    findings = await run_visit(agent)

    assert findings[0].kind == "clean"
    assert len(session.shots) == 1 + vs.MAX_ACTIONS  # arrival + one shot per action

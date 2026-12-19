"""Chameleon tests. Offline: HTTP is faked, the AI judge is FakeLLM, and the live desktop is a fake pool.

Run with:  .venv/Scripts/python.exe -m pytest tests/chameleon -q
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from agents.chameleon import ChameleonAgent
from agents.chameleon.agent import normalize_target, strip_echoed_path
from agents.core import AgentContext, Emitter, FakeLLM, LLMError, MemorySink
from agents.core.settings import Settings
from tools.models import FetchResult, Hop, Soft404Result

ORIGIN = "https://sujogportal.odisha.gov.in/"  # official host, so a hijack off it is reportable
COLLEGE = "https://klscollege.ac.in/"
CLEAN_HTML = "<html><title>Portal</title><body>Notices and tenders</body></html>"
SPAM_HTML = "<html><title>Portal</title><body>Notices. Slot gacor maxwin togel</body></html>"
HIDDEN_HTML = (
    '<html><title>Odisha ULB portal</title><body>Welcome notices '
    '<div class="sponsor" style="position:absolute;left:-9999px">togel slot '
    '<a href="https://slot-win.xyz/">play</a></div></body></html>'
)
TIMEOUT = dict(status=None, html="", error="timeout", timed_out=True)


def page(profile: str, url: str, html: str = CLEAN_HTML, title: str = "Portal", *, status: int = 200,
         chain: list[Hop] | None = None, final: str | None = None) -> FetchResult:
    return FetchResult(url=url, profile=profile, final_url=final or url, status=status, html=html,
                       title=title, redirect_chain=chain or [])


def timed_out(profile: str, url: str) -> FetchResult:
    return FetchResult(url=url, profile=profile, final_url="", **TIMEOUT)


def views_from(monkeypatch, pages: dict[str, FetchResult]) -> None:
    async def fake_fetch_all(url: str):
        return dict(pages)

    monkeypatch.setattr("tools.http.fetch_all_profiles", fake_fetch_all)


def soft404(monkeypatch, *, echoes: bool = False, soft: bool = False) -> None:
    async def fake(domain: str, profile: str = "googlebot") -> Soft404Result:
        return Soft404Result(domain=domain, probe_url=f"https://{domain}/zq81", status=200,
                             echoes_path=echoes, is_soft404=soft)

    monkeypatch.setattr("tools.soft404.check", fake)


def llm_answer(**verdict: Any) -> FakeLLM:
    return FakeLLM({"CloakingVerdict": verdict})


def make_agent(llm: FakeLLM, browser: Any = None) -> ChameleonAgent:
    ctx = AgentContext(settings=Settings(_env_file=None), llm=llm, browser=browser)
    return ChameleonAgent(ctx)


async def run(agent: ChameleonAgent, target: str):
    sink = MemorySink()
    findings = await agent.scan(target, Emitter("scan-test", "chameleon", [sink]))
    return findings, [e.message for e in sink.events if e.type == "step"]


def one(findings):
    assert len(findings) == 1, findings
    return findings[0]


def test_normalize_target_accepts_bare_domain():
    assert normalize_target("klscollege.ac.in") == "https://klscollege.ac.in/"
    assert normalize_target("http://klscollege.ac.in/a?b=1") == "http://klscollege.ac.in/a?b=1"


def test_strip_echoed_path_removes_words_from_url_path():
    text = "matka satta apk results 2026 and notices"
    assert "matka" not in strip_echoed_path(text, "https://x.ac.in/matka-satta-apk-results-2026").lower()


async def test_cloaking_googlebot_sees_spam_desktop_does_not(monkeypatch):
    soft404(monkeypatch)
    views_from(monkeypatch, {
        "desktop": page("desktop", ORIGIN, CLEAN_HTML),
        "googlebot": page("googlebot", ORIGIN, SPAM_HTML),
        "mobile_google": page("mobile_google", ORIGIN, CLEAN_HTML),
    })
    llm = llm_answer(is_compromised=True, kind="cloaking", confidence=0.9, explanation="spam for crawler",
                     key_evidence=["gacor"])
    findings, _ = await run(make_agent(llm), ORIGIN)
    f = one(findings)
    assert f.kind == "cloaking"
    assert 80 <= f.severity <= 95
    assert f.data["profiles"]["googlebot"]["spam_terms"]
    assert f.data["profiles"]["desktop"]["spam_terms"] == []
    assert f.data["decision"]["source"] == "ai"
    assert len(llm.calls) == 1 and llm.calls[0][0] == "CloakingVerdict"


async def test_redirect_hijack_via_js_hop_overrides_ai_clean(monkeypatch):
    soft404(monkeypatch)
    college_hop = "https://klscollege.ac.in/"
    slot = "https://slot-win.xyz/go"
    views_from(monkeypatch, {
        "desktop": page("desktop", COLLEGE),
        "googlebot": page("googlebot", COLLEGE),
        "mobile_google": page(
            "mobile_google", COLLEGE, CLEAN_HTML, final=slot,
            chain=[Hop(url=college_hop, status=200, via="http"), Hop(url=slot, status=200, via="js")],
        ),
    })
    llm = llm_answer(is_compromised=False, kind="clean", confidence=0.8, explanation="looks fine")
    findings, _ = await run(make_agent(llm), COLLEGE)
    f = one(findings)
    assert f.kind == "redirect_hijack"
    assert 80 <= f.severity <= 95
    assert f"redirect: {college_hop} -> {slot}" in f.evidence
    assert "trusting the rules" in f.data["decision"]["note"]


async def test_injected_spam_in_hidden_block_banpur_pattern(monkeypatch):
    soft404(monkeypatch)
    views_from(monkeypatch, {p: page(p, ORIGIN, HIDDEN_HTML, "Odisha ULB portal")
                             for p in ("desktop", "googlebot", "mobile_google")})
    llm = llm_answer(is_compromised=True, kind="injected_spam", confidence=0.85,
                     explanation="hidden togel link", key_evidence=["div.sponsor left:-9999px"])
    findings, _ = await run(make_agent(llm), ORIGIN)
    f = one(findings)
    assert f.kind == "injected_spam"
    assert 70 <= f.severity <= 90
    assert f.data["profiles"]["desktop"]["hidden_blocks"] == 1
    assert "outbound link: https://slot-win.xyz/" in f.evidence


async def test_all_views_timed_out_gives_retry_later_never_clean(monkeypatch):
    soft404(monkeypatch)
    views_from(monkeypatch, {p: timed_out(p, ORIGIN) for p in ("desktop", "googlebot", "mobile_google")})
    llm = FakeLLM()
    findings, _ = await run(make_agent(llm), ORIGIN)
    f = one(findings)
    assert f.kind == "retry_later" and f.severity == 0
    assert llm.calls == []  # nothing to judge


async def test_one_timed_out_view_is_not_reported_clean(monkeypatch):
    soft404(monkeypatch)
    views_from(monkeypatch, {
        "desktop": page("desktop", ORIGIN),
        "googlebot": timed_out("googlebot", ORIGIN),
        "mobile_google": page("mobile_google", ORIGIN),
    })
    llm = llm_answer(is_compromised=False, kind="clean", confidence=0.6, explanation="no spam seen")
    findings, _ = await run(make_agent(llm), ORIGIN)
    f = one(findings)
    assert f.kind == "retry_later"
    assert "Googlebot" in f.summary


async def test_clean_site_with_all_views_ok_is_clean(monkeypatch):
    soft404(monkeypatch)
    views_from(monkeypatch, {p: page(p, ORIGIN) for p in ("desktop", "googlebot", "mobile_google")})
    llm = llm_answer(is_compromised=False, kind="clean", confidence=0.95, explanation="fine")
    findings, _ = await run(make_agent(llm), ORIGIN)
    f = one(findings)
    assert f.kind == "clean" and f.severity == 0


async def test_soft_404_echo_of_spam_path_is_not_flagged(monkeypatch):
    url = "https://klscollege.ac.in/matka-satta-apk-results-2026"
    echo = "<html><title>matka satta apk results 2026</title><body>Page not found: matka satta apk results 2026</body></html>"
    soft404(monkeypatch, echoes=True, soft=True)
    views_from(monkeypatch, {p: page(p, url, echo, "matka satta apk results 2026")
                             for p in ("desktop", "googlebot", "mobile_google")})
    llm = llm_answer(is_compromised=False, kind="clean", confidence=0.7, explanation="echoed path only")
    findings, _ = await run(make_agent(llm), url)
    f = one(findings)
    assert f.kind == "clean"
    assert f.data["soft404"]["echoes_path"] is True


async def test_same_echo_without_soft404_flag_is_spam(monkeypatch):
    """Control for the test above: when the site is not known to echo paths, the same text is spam."""
    url = "https://klscollege.ac.in/matka-satta-apk-results-2026"
    echo = "<html><title>matka satta apk results 2026</title><body>Page not found</body></html>"
    soft404(monkeypatch, echoes=False)
    views_from(monkeypatch, {p: page(p, url, echo, "matka satta apk results 2026")
                             for p in ("desktop", "googlebot", "mobile_google")})
    llm = llm_answer(is_compromised=True, kind="injected_spam", confidence=0.8, explanation="spam title")
    findings, _ = await run(make_agent(llm), url)
    assert one(findings).kind == "injected_spam"


class BrokenLLM(FakeLLM):
    async def judge(self, system, user, schema, **kw):  # type: ignore[override]
        raise LLMError("all models failed")


async def test_llm_failure_uses_rules(monkeypatch):
    soft404(monkeypatch)
    views_from(monkeypatch, {
        "desktop": page("desktop", ORIGIN, CLEAN_HTML),
        "googlebot": page("googlebot", ORIGIN, SPAM_HTML),
        "mobile_google": page("mobile_google", ORIGIN, CLEAN_HTML),
    })
    findings, steps = await run(make_agent(BrokenLLM()), ORIGIN)
    f = one(findings)
    assert f.kind == "cloaking"
    assert f.data["ai"] is None
    assert f.data["decision"]["source"] == "rules"
    assert any("AI judge unavailable" in s for s in steps)


async def test_browser_offline_uses_plain_http_and_says_so(monkeypatch):
    soft404(monkeypatch)
    views_from(monkeypatch, {p: page(p, ORIGIN) for p in ("desktop", "googlebot", "mobile_google")})
    _, steps = await run(make_agent(llm_answer(kind="clean", is_compromised=False, confidence=0.9)), ORIGIN)
    assert "Live desktop offline: using plain HTTP only" in steps


class _UnavailablePool:
    async def available(self, timeout_s: float = 2.0) -> bool:
        return False

    @asynccontextmanager
    async def session(self, agent, emit, profile="desktop"):  # pragma: no cover - must not be reached
        raise AssertionError("no session should open when the desktop is offline")
        yield  # noqa: unreachable


async def test_browser_pool_unavailable_is_treated_as_offline(monkeypatch):
    soft404(monkeypatch)
    views_from(monkeypatch, {p: page(p, ORIGIN) for p in ("desktop", "googlebot", "mobile_google")})
    _, steps = await run(make_agent(llm_answer(kind="clean", is_compromised=False, confidence=0.9),
                                    browser=_UnavailablePool()), ORIGIN)
    assert "Live desktop offline: using plain HTTP only" in steps


class FakeSession:
    def __init__(self, profile: str, shots_dir, calls: list):
        self.profile = profile
        self.shots_dir = shots_dir
        self.calls = calls

    async def goto(self, url, wait="networkidle", timeout_ms=30000):
        self.calls.append(("goto", self.profile))
        hops = [Hop(url=url, status=200, via="http")]
        if self.profile == "mobile_google":  # the page redirects itself with JS inside the real browser
            hops.append(Hop(url="https://slot-win.xyz/go", status=200, via="browser"))
        return hops

    async def scroll(self, dy):
        self.calls.append(("scroll", self.profile, dy))

    async def screenshot(self, label: str) -> str:
        path = str(self.shots_dir / f"{label}.png")
        self.calls.append(("screenshot", label))
        return path


class FakePool:
    def __init__(self, shots_dir):
        self.shots_dir = shots_dir
        self.opened: list[tuple[str, str]] = []
        self.calls: list = []

    async def available(self, timeout_s: float = 2.0) -> bool:
        return True

    @asynccontextmanager
    async def session(self, agent, emit, profile="desktop"):
        self.opened.append((agent, profile))
        yield FakeSession(profile, self.shots_dir, self.calls)


async def test_browser_available_takes_screenshots_and_records_js_hops(monkeypatch, tmp_path):
    soft404(monkeypatch)
    views_from(monkeypatch, {p: page(p, COLLEGE) for p in ("desktop", "googlebot", "mobile_google")})
    pool = FakePool(tmp_path)
    llm = llm_answer(is_compromised=True, kind="redirect_hijack", confidence=0.9, explanation="JS hop to slot site")
    findings, steps = await run(make_agent(llm, browser=pool), COLLEGE)

    assert pool.opened == [("chameleon", "desktop"), ("chameleon", "googlebot"), ("chameleon", "mobile_google")]
    f = one(findings)
    assert f.kind == "redirect_hijack"
    shots = [p for p in f.evidence if p.endswith(".png")]
    assert len(shots) == 3
    assert any(s.endswith("chameleon-mobile_google.png") for s in shots)
    assert f"redirect: {COLLEGE} -> https://slot-win.xyz/go" in f.evidence
    assert not any("offline" in s for s in steps)


async def test_lab_pattern_reports_every_behaviour(monkeypatch):
    """Replica-lab combination: cloaking for Googlebot, JS redirect for phones from Google, and a
    hidden link block for everyone. The AI names one kind; the rules must add the other two."""
    soft404(monkeypatch)
    casino = "https://sujogportal.odisha.gov.in/casino-landing"
    views_from(monkeypatch, {
        "desktop": page("desktop", ORIGIN, HIDDEN_HTML),
        "googlebot": page("googlebot", ORIGIN, SPAM_HTML),
        "mobile_google": page(
            "mobile_google", ORIGIN, CLEAN_HTML,
            chain=[Hop(url=ORIGIN, status=200, location=casino, via="js")],
        ),
    })
    llm = llm_answer(is_compromised=True, kind="injected_spam", confidence=0.95, explanation="hidden block")
    findings, _ = await run(make_agent(llm), ORIGIN)
    kinds = [f.kind for f in findings]
    assert kinds[0] == "injected_spam"  # the AI's verdict stays primary
    assert set(kinds) == {"injected_spam", "cloaking", "redirect_hijack"}
    hijack = next(f for f in findings if f.kind == "redirect_hijack")
    assert f"redirect: {ORIGIN} -> {casino}" in hijack.evidence
    assert hijack.data["decision"]["source"] == "rules"


async def test_http_js_hop_target_is_kept_in_chain(monkeypatch):
    """The plain fetch records a JS redirect without following it; its target must reach the chain."""
    soft404(monkeypatch)
    slot = "https://slot-win.xyz/go"
    views_from(monkeypatch, {
        "desktop": page("desktop", COLLEGE),
        "googlebot": page("googlebot", COLLEGE),
        "mobile_google": page("mobile_google", COLLEGE, chain=[Hop(url=COLLEGE, status=200, location=slot, via="js")]),
    })
    findings, _ = await run(make_agent(llm_answer(is_compromised=False, kind="clean", confidence=0.6)), COLLEGE)
    f = one(findings)
    assert f.kind == "redirect_hijack"
    assert f"redirect: {COLLEGE} -> {slot}" in f.evidence


async def test_same_host_redirect_to_plain_page_is_not_hijack(monkeypatch):
    soft404(monkeypatch)
    views_from(monkeypatch, {
        "desktop": page("desktop", COLLEGE),
        "googlebot": page("googlebot", COLLEGE),
        "mobile_google": page("mobile_google", COLLEGE,
                              chain=[Hop(url=COLLEGE, status=200, location=COLLEGE + "m/home", via="js")]),
    })
    findings, _ = await run(make_agent(llm_answer(is_compromised=False, kind="clean", confidence=0.9)), COLLEGE)
    assert one(findings).kind == "clean"


async def test_waf_blocked_googlebot_with_no_spam_is_clean_with_caveat(monkeypatch):
    """Real case (iisc.ac.in): firewall returns 403 to the Googlebot UA, no spam anywhere, AI unsure."""
    soft404(monkeypatch)
    views_from(monkeypatch, {
        "desktop": page("desktop", COLLEGE),
        "googlebot": page("googlebot", COLLEGE, "<html><title>403 Forbidden</title></html>", "403 Forbidden",
                          status=403),
        "mobile_google": page("mobile_google", COLLEGE),
    })
    llm = llm_answer(is_compromised=False, kind="unsure", confidence=0.7, explanation="googlebot blocked")
    f = one((await run(make_agent(llm), COLLEGE))[0])
    assert f.kind == "clean" and f.severity == 0
    assert "could not be checked" in f.summary and f.data["blocked_views"] == ["Googlebot"]


async def test_site_refusing_every_view_is_retry_later_not_clean(monkeypatch):
    """Real case (www04.iima.ac.in): 403 to Desktop, Googlebot and Mobile-Google alike. Nothing was seen."""
    soft404(monkeypatch)
    denied = "<html><title>403 Forbidden</title></html>"
    views_from(monkeypatch, {
        p: page(p, COLLEGE, denied, "403 Forbidden", status=403) for p in ("desktop", "googlebot", "mobile_google")
    })
    llm = llm_answer(is_compromised=False, kind="clean", confidence=0.8, explanation="all views identical")
    f = one((await run(make_agent(llm), COLLEGE))[0])
    assert f.kind == "retry_later" and f.severity == 0
    assert "refused every visitor view" in f.summary and "HTTP 403" in f.summary
    assert len(f.data["blocked_views"]) == 3


async def test_every_view_is_scored_by_the_trained_classifier(monkeypatch):
    import agents.chameleon.agent as cham

    class StubClassifier:
        def predict(self, text: str):
            spam = "gacor" in text.lower()
            return {"p_spam": 0.97 if spam else 0.02, "label": "spam" if spam else "clean", "lang": "en",
                    "top_terms": [("gacor", 1.2)] if spam else []}

    monkeypatch.setattr(cham, "_classifier", lambda: StubClassifier())
    soft404(monkeypatch)
    views_from(monkeypatch, {
        "desktop": page("desktop", ORIGIN, CLEAN_HTML),
        "googlebot": page("googlebot", ORIGIN, SPAM_HTML),
        "mobile_google": page("mobile_google", ORIGIN, CLEAN_HTML),
    })
    llm = llm_answer(is_compromised=True, kind="cloaking", confidence=0.9, explanation="spam for crawler",
                     key_evidence=["gacor"])
    findings, _ = await run(make_agent(llm), ORIGIN)
    scores = one(findings).data["classifier"]
    assert scores["googlebot"]["label"] == "spam" and scores["googlebot"]["p_spam"] > 0.9
    assert scores["desktop"]["label"] == "clean"
    assert scores["googlebot"]["top_terms"] == ["gacor"]


async def test_no_model_installed_means_no_classifier_data(monkeypatch):
    import agents.chameleon.agent as cham

    monkeypatch.setattr(cham, "_classifier", lambda: None)
    soft404(monkeypatch)
    views_from(monkeypatch, {p: page(p, ORIGIN, CLEAN_HTML) for p in ("desktop", "googlebot", "mobile_google")})
    findings, _ = await run(make_agent(llm_answer(is_compromised=False, kind="clean", confidence=0.9,
                                                  explanation="clean", key_evidence=[])), ORIGIN)
    assert "classifier" not in one(findings).data

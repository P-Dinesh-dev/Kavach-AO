"""Librarian tests. Offline: search, DNS and HTTP are faked, and the AI judge is FakeLLM.

Run with:  .venv/Scripts/python.exe -m pytest tests/librarian -q
"""

from __future__ import annotations

from agents.core import AgentContext, Emitter, FakeLLM, LLMError, MemorySink
from agents.core.settings import Settings
from agents.librarian import LibrarianAgent
from agents.librarian.agent import normalize_domain
from tools.models import DnsInfo, FetchResult, SearchResult

DOMAIN = "klscollege.ac.in"
SPAM_PAGE = "https://klscollege.ac.in/kls_admin/studymaterial/caritogel/"
SPAM_PAGE_2 = "https://klscollege.ac.in/rummy-apk/"
SPAM_PAGE_3 = "https://klscollege.ac.in/betting-tips/"
NOTICE = "https://klscollege.ac.in/notice/admissions"

HITS = [
    SearchResult(query="q", title="Slot gacor togel maxwin", url=SPAM_PAGE,
                 snippet="situs slot gacor terbaru", rank=1),
    SearchResult(query="q", title="Admission notice 2026", url=NOTICE,
                 snippet="Last date for admissions", rank=2),
    SearchResult(query="q", title="Teen patti rummy APK download", url=SPAM_PAGE_2,
                 snippet="rummy apk free", rank=3),
    SearchResult(query="q", title="Off-domain page", url="https://spam.example.com/x",
                 snippet="slot gacor", rank=4),  # not on the domain: must be ignored
]


def fetch_result(url: str, html: str = "", status: int | None = 200, error: str | None = None,
                 timed_out: bool = False) -> FetchResult:
    return FetchResult(url=url, profile="googlebot", final_url=url, status=status, html=html,
                       error=error, timed_out=timed_out)


def make_agent(llm: FakeLLM, *, serp_key: str = "test-key") -> LibrarianAgent:
    settings = Settings(_env_file=None, serpapi_api_key=serp_key, brave_api_key="")
    return LibrarianAgent(AgentContext(settings=settings, llm=llm))


async def run(agent: LibrarianAgent, target: str):
    sink = MemorySink()
    findings = await agent.scan(target, Emitter("scan-test", "librarian", [sink]))
    return findings, [e.message for e in sink.events if e.type == "step"]


def site_search_returns(monkeypatch, hits: list[SearchResult]) -> None:
    async def fake(domain, terms, num=20):
        return hits if "gacor" in terms else []

    monkeypatch.setattr("tools.search.site_search", fake)


def ai_batch(**flags: bool) -> FakeLLM:
    items = [{"url": url, "is_spam": spam, "reason": "gambling page" if spam else "institution notice"}
             for url, spam in flags.items()]
    return FakeLLM({"IndexedBatch": {"items": items}})


def outbound_html(*hrefs: str) -> str:
    return "".join(f'<a href="{h}">link</a>' for h in hrefs)


def test_normalize_domain():
    assert normalize_domain("https://www.KLScollege.ac.in/path") == "klscollege.ac.in"
    assert normalize_domain("klscollege.ac.in") == "klscollege.ac.in"


async def test_spam_results_become_indexed_spam_with_next_victims(monkeypatch):
    site_search_returns(monkeypatch, HITS)
    pages = {
        SPAM_PAGE: outbound_html("https://www.iitg.ac.in/", "https://slot-win.xyz/"),
        SPAM_PAGE_2: outbound_html("https://slot-win.xyz/"),
    }

    async def fake_fetch(url, profile="desktop", **kw):
        return fetch_result(url, pages.get(url, ""))

    monkeypatch.setattr("tools.http.fetch", fake_fetch)
    llm = ai_batch(**{SPAM_PAGE: True, SPAM_PAGE_2: True, NOTICE: False})
    findings, _ = await run(make_agent(llm), DOMAIN)

    kinds = [f.kind for f in findings]
    assert kinds == ["indexed_spam"]
    f = findings[0]
    assert 60 <= f.severity <= 90
    assert f.data["next_victims"] == ["iitg.ac.in"]
    assert "slot-win.xyz" in f.data["outbound"] and "iitg.ac.in" in f.data["outbound"]
    urls = [p["url"] for p in f.data["pages"]]
    assert SPAM_PAGE in urls and SPAM_PAGE_2 in urls
    assert NOTICE not in urls
    assert "https://spam.example.com/x" not in urls  # off-domain result dropped
    assert all(e.endswith("[live]") for e in f.evidence)


async def test_stale_pages_are_marked_stale_or_unknown(monkeypatch):
    hits = [*HITS, SearchResult(query="q", title="Casino betting", url=SPAM_PAGE_3,
                                snippet="casino betting tips", rank=5)]
    site_search_returns(monkeypatch, hits)
    responses = {
        SPAM_PAGE: fetch_result(SPAM_PAGE, status=404),
        SPAM_PAGE_2: fetch_result(SPAM_PAGE_2, status=None, error="NXDOMAIN"),
        SPAM_PAGE_3: fetch_result(SPAM_PAGE_3, status=None, timed_out=True, error="timeout"),
    }

    async def fake_fetch(url, profile="desktop", **kw):
        return responses[url]

    monkeypatch.setattr("tools.http.fetch", fake_fetch)
    llm = ai_batch(**{SPAM_PAGE: True, SPAM_PAGE_2: True, SPAM_PAGE_3: True, NOTICE: False})
    findings, _ = await run(make_agent(llm), DOMAIN)
    f = next(x for x in findings if x.kind == "indexed_spam")
    live = {p["url"]: p["live"] for p in f.data["pages"]}
    assert live == {SPAM_PAGE: False, SPAM_PAGE_2: False, SPAM_PAGE_3: None}
    assert any(e.startswith(SPAM_PAGE) and e.endswith("[stale]") for e in f.evidence)
    assert any(e.startswith(SPAM_PAGE_3) and e.endswith("[unknown]") for e in f.evidence)


async def test_dns_txt_tokens_above_three_are_suspicious(monkeypatch):
    site_search_returns(monkeypatch, [])
    tokens = [f'"google-site-verification=token{i}abc"' for i in range(4)]

    async def fake_resolve(name):
        return DnsInfo(name=name, txt=tokens)

    monkeypatch.setattr("tools.dns.resolve", fake_resolve)
    findings, _ = await run(make_agent(FakeLLM()), DOMAIN)
    f = one_kind(findings, "ownership_token")
    assert 40 <= f.severity <= 70
    assert f.data["txt_tokens"] == 4
    assert not any(x.kind == "clean" for x in findings)


async def test_two_txt_tokens_are_not_suspicious(monkeypatch):
    site_search_returns(monkeypatch, [])

    async def fake_resolve(name):
        return DnsInfo(name=name, txt=['"google-site-verification=a"', '"google-site-verification=b"', "v=spf1 -all"])

    monkeypatch.setattr("tools.dns.resolve", fake_resolve)
    findings, _ = await run(make_agent(FakeLLM()), DOMAIN)
    assert [f.kind for f in findings] == ["clean"]


async def test_spam_token_file_is_flagged(monkeypatch):
    site_search_returns(monkeypatch, [])
    token_hit = SearchResult(query="q", title="Teen patti rummy", url=f"https://{DOMAIN}/google0123456789abcdef.html",
                             snippet="rummy apk download", rank=1)

    async def fake_serp(query, num=10, *, page=0):
        return [token_hit]

    monkeypatch.setattr("tools.search.serp_search", fake_serp)
    findings, _ = await run(make_agent(FakeLLM()), DOMAIN)
    f = one_kind(findings, "ownership_token")
    assert f.severity >= 60
    assert f.data["spam_token_pages"] == [token_hit.url]


async def test_empty_results_with_search_available_is_clean(monkeypatch):
    site_search_returns(monkeypatch, [])
    findings, _ = await run(make_agent(FakeLLM()), DOMAIN)
    assert len(findings) == 1
    assert findings[0].kind == "clean" and findings[0].severity == 0


async def test_no_search_key_and_no_results_is_retry_later(monkeypatch):
    site_search_returns(monkeypatch, [])
    findings, _ = await run(make_agent(FakeLLM(), serp_key=""), DOMAIN)
    assert len(findings) == 1
    f = findings[0]
    assert f.kind == "retry_later"
    assert "Search is unavailable" in f.summary


async def test_llm_failure_falls_back_to_rule_scores(monkeypatch):
    site_search_returns(monkeypatch, HITS)

    async def fake_fetch(url, profile="desktop", **kw):
        return fetch_result(url, "")

    monkeypatch.setattr("tools.http.fetch", fake_fetch)

    class BrokenLLM(FakeLLM):
        async def judge(self, system, user, schema, **kw):  # type: ignore[override]
            raise LLMError("all models failed")

    findings, steps = await run(make_agent(BrokenLLM()), DOMAIN)
    f = one_kind(findings, "indexed_spam")
    judged = {p["url"]: p["judged_by"] for p in f.data["pages"]}
    assert judged == {SPAM_PAGE: "rules", SPAM_PAGE_2: "rules"}  # "slot gacor togel" and "rummy apk" both score 50+
    assert any("AI judge unavailable" in s for s in steps)


def one_kind(findings, kind):
    matches = [f for f in findings if f.kind == kind]
    assert len(matches) == 1, [f.kind for f in findings]
    return matches[0]


async def test_non_public_host_skips_search_quota(monkeypatch):
    from agents.core import AgentContext, Emitter, FakeLLM, MemorySink
    from agents.core.settings import Settings
    from agents.librarian.agent import LibrarianAgent, is_public_host

    async def boom(*a, **k):
        raise AssertionError("search must not be called for a private host")

    monkeypatch.setattr("tools.search.site_search", boom)
    agent = LibrarianAgent(AgentContext(settings=Settings(_env_file=None), llm=FakeLLM()))
    out = await agent.scan("127.0.0.1", Emitter("s", "librarian", [MemorySink()]))
    assert [f.kind for f in out] == ["retry_later"]
    assert not is_public_host("lab.kavach.test") and is_public_host("klscollege.ac.in")


async def test_result_the_judge_passed_is_spam_when_live_text_has_planted_words(monkeypatch):
    """anits.org/NSS, Dec 2026: the snippet was clean, the live paragraph said "Togel Online"."""
    nss = "https://klscollege.ac.in/NSS"
    hits = [SearchResult(query="q", title="About NSS", url=nss, snippet="National Service Scheme", rank=1)]
    site_search_returns(monkeypatch, hits)
    planted = "<p>The motto of the National Service Scheme Togel Online is 'NOT ME BUT YOU'.</p>"

    async def fake_fetch(url, profile="desktop", **kw):
        return fetch_result(url, planted if url == nss else "")

    monkeypatch.setattr("tools.http.fetch", fake_fetch)
    findings, steps = await run(make_agent(ai_batch(**{nss: False})), DOMAIN)

    indexed = [f for f in findings if f.kind == "indexed_spam"]
    assert len(indexed) == 1, [f.kind for f in findings]
    row = indexed[0].data["pages"][0]
    assert row["url"] == nss and row["judged_by"] == "page" and row["live"] is True
    assert "togel" in row["reason"]
    assert any("Opening 1 more results" in s for s in steps)


async def test_result_with_only_honest_betting_news_stays_clean(monkeypatch):
    news = "https://klscollege.ac.in/news/awareness"
    hits = [SearchResult(query="q", title="Awareness talk", url=news, snippet="students", rank=1)]
    site_search_returns(monkeypatch, hits)

    async def fake_fetch(url, profile="desktop", **kw):
        return fetch_result(url, "<p>Police spoke on online betting and rummy app frauds.</p>")

    monkeypatch.setattr("tools.http.fetch", fake_fetch)
    findings, _ = await run(make_agent(ai_batch(**{news: False})), DOMAIN)
    assert [f.kind for f in findings] == ["clean"]



async def test_hijacked_title_found_by_plain_site_search(monkeypatch):
    """csemoodle.tint.edu.in, Dec 2026: keyword searches returned nothing; plain site: showed the spam title."""
    home = "https://klscollege.ac.in/"

    async def plain(query, num=10):
        assert query == f"site:{DOMAIN}"
        return [SearchResult(query=query, title="LORD CHAOS OF SLOT GACOR", url=home, snippet="togel", rank=1)]

    monkeypatch.setattr("tools.search.search", plain)

    async def fake_fetch(url, profile="desktop", **kw):
        return fetch_result(url, "<p>home</p>")

    monkeypatch.setattr("tools.http.fetch", fake_fetch)
    findings, steps = await run(make_agent(ai_batch(**{home: True})), DOMAIN)
    indexed = [f for f in findings if f.kind == "indexed_spam"]
    assert indexed and indexed[0].data["pages"][0]["url"] == home
    assert any("overall" in s for s in steps)

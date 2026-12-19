"""Locksmith tests. Offline: tools are monkeypatched, the LLM is FakeLLM."""

from __future__ import annotations

import asyncio

import pytest

import agents.locksmith.agent as lk
from agents.core import FakeLLM, LLMError, Settings, null_emitter
from agents.core.base import AgentContext
from agents.locksmith import outdated, signatures
from agents.locksmith.agent import LocksmithAgent
from tools.models import CertName, DnsInfo, FetchResult, Fingerprint

DOMAIN = "examplecollege.ac.in"
HOME = f"https://{DOMAIN}/"
SECURE_HEADERS = {
    "Strict-Transport-Security": "max-age=31536000",
    "Content-Security-Policy": "default-src 'self'",
    "X-Frame-Options": "SAMEORIGIN",
    "X-Content-Type-Options": "nosniff",
}


class World:
    """Scripted replacements for the passive tools. Records every HTTP fetch."""

    def __init__(self, names=(), dns=None, pages=None, home_headers=None, home_timeout=False, fp=None,
                 home_html="", block_googlebot=False):
        self.names = list(names)
        self.dns = dns or {}
        self.pages = pages or {}
        self.home_headers = SECURE_HEADERS if home_headers is None else home_headers
        self.home_timeout = home_timeout
        self.fp = fp or Fingerprint(url=HOME)
        self.home_html = home_html
        self.block_googlebot = block_googlebot
        self.fetched: list[str] = []
        self.profiles: list[tuple[str, str]] = []

    def install(self, monkeypatch):
        async def cert_names(domain):
            return [CertName(name=n) for n in self.names]

        async def cert_names_checked(domain):
            if getattr(self, "crt_error", None):
                return [], self.crt_error
            return await cert_names(domain), None

        async def resolve_many(names, concurrency=10):
            return [self.dns.get(n, DnsInfo(name=n, a=["192.0.2.1"])) for n in names]

        async def fetch(url, profile="desktop", **kw):
            self.fetched.append(url)
            self.profiles.append((url, profile))
            if self.block_googlebot and profile == "googlebot":
                return FetchResult(url=url, profile=profile, status=403, title="403 Forbidden", html="<h1>403</h1>")
            if url == HOME:
                return FetchResult(
                    url=url, profile=profile, status=None if self.home_timeout else 200,
                    headers=self.home_headers, html=self.home_html, timed_out=self.home_timeout,
                    error="timeout" if self.home_timeout else None,
                )
            host = url.removeprefix("https://").rstrip("/")
            if self.block_googlebot and profile == "googlebot":
                return FetchResult(url=url, profile=profile, status=403, title="403 Forbidden", html="<h1>403</h1>")
            return FetchResult(url=url, profile=profile, status=200, html=self.pages.get(host, ""))

        async def fingerprint(url):
            return self.fp

        monkeypatch.setattr("tools.crtsh.cert_names", cert_names)
        monkeypatch.setattr("tools.crtsh.cert_names_checked", cert_names_checked)
        monkeypatch.setattr("tools.dns.resolve_many", resolve_many)
        monkeypatch.setattr("tools.http.fetch", fetch)
        monkeypatch.setattr("tools.fingerprint.fingerprint", fingerprint)
        sitemap_urls = list(getattr(self, "sitemap_urls", []))
        spam_maps = list(getattr(self, "spam_sitemaps", []))

        async def read_site(domain, **kw):
            from tools.sitemap import SiteRead

            return SiteRead(host=domain, urls=sitemap_urls, sitemaps=["https://x/sitemap.xml"] if sitemap_urls else [],
                            suspicious_sitemaps=spam_maps, reachable=True)

        monkeypatch.setattr("tools.sitemap.read_site", read_site)


def make_agent(tmp_path, llm=None) -> LocksmithAgent:
    ctx = AgentContext(settings=Settings(data_dir=tmp_path), llm=llm or FakeLLM())
    return LocksmithAgent(ctx)


def kinds(findings):
    return [f.kind for f in findings]


def by_kind(findings, kind):
    return [f for f in findings if f.kind == kind]


@pytest.fixture(autouse=True)
def default_world(monkeypatch):
    World().install(monkeypatch)


async def test_gambling_subdomain_is_flagged_and_never_fetched(tmp_path, monkeypatch):
    world = World(
        names=[f"satta-matka.{DOMAIN}", f"www.{DOMAIN}"],
        dns={f"satta-matka.{DOMAIN}": DnsInfo(name=f"satta-matka.{DOMAIN}", a=["192.0.2.9"])},
    )
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())

    sus = by_kind(findings, "suspicious_subdomain")
    assert len(sus) == 1
    assert sus[0].severity == 75
    assert sus[0].data == {"name": f"satta-matka.{DOMAIN}", "term": "satta"}
    assert not any("satta" in u for u in world.fetched)
    assert kinds(findings)[-1] == "entry_point"


async def test_dangling_cname_via_nxdomain(tmp_path, monkeypatch):
    blog = f"blog.{DOMAIN}"
    world = World(
        names=[blog],
        dns={blog: DnsInfo(name=blog, cname=["old-site.github.io."], nxdomain=True)},
    )
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())

    dang = by_kind(findings, "dangling_subdomain")
    assert len(dang) == 1
    assert dang[0].severity == 85
    assert dang[0].data["method"] == "nxdomain"
    assert dang[0].data["provider"] == "GitHub Pages"
    assert blog not in " ".join(world.fetched)  # NXDOMAIN needs no GET


async def test_dangling_cname_via_fingerprint_text(tmp_path, monkeypatch):
    news = f"news.{DOMAIN}"
    world = World(
        names=[news],
        dns={news: DnsInfo(name=news, cname=["gone-app.azurewebsites.net."], a=["192.0.2.7"])},
        pages={news: "<h1>404 Web Site not found.</h1>"},
    )
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())

    dang = by_kind(findings, "dangling_subdomain")
    assert len(dang) == 1
    assert dang[0].data["method"] == "fingerprint"
    assert dang[0].data["provider"] == "Azure App Service"
    assert dang[0].severity == 85


async def test_live_third_party_host_is_not_dangling(tmp_path, monkeypatch):
    news = f"news.{DOMAIN}"
    world = World(
        names=[news],
        dns={news: DnsInfo(name=news, cname=["live-app.azurewebsites.net."], a=["192.0.2.7"])},
        pages={news: "<h1>Welcome to the news portal</h1>"},
    )
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())
    assert not by_kind(findings, "dangling_subdomain")
    assert kinds(findings) == ["clean"]


@pytest.mark.parametrize(
    ("version", "severity"),
    [("5.8.1", 70), ("6.3.2", 50), ("6.4.2", None)],
)
async def test_outdated_wordpress(tmp_path, monkeypatch, version, severity):
    world = World(fp=Fingerprint(url=HOME, cms="wordpress", cms_version=version))
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())

    old = by_kind(findings, "outdated_software")
    if severity is None:
        assert not old
        assert kinds(findings) == ["clean"]
    else:
        assert len(old) == 1
        assert old[0].severity == severity
        assert old[0].data == {"cms": "wordpress", "version": version, "min_safe": "6.4"}


def test_outdated_table_and_gambling_terms():
    assert outdated.assess("joomla", "4.3.9") is not None
    assert outdated.assess("drupal", "10.1") is None
    assert outdated.assess("laravel", "1.0") is None
    assert outdated.assess("wordpress", None) is None
    assert signatures.gambling_term("judiciary.examplecollege.ac.in") is None
    assert signatures.gambling_term("betaportal.examplecollege.ac.in") is None
    assert signatures.gambling_term("bet365.examplecollege.ac.in") == "bet"
    assert signatures.gambling_term("dpboss-live.examplecollege.ac.in") == "dpboss"


async def test_entry_point_ranking_falls_back_to_rules(tmp_path, monkeypatch):
    class DownLLM(FakeLLM):
        async def judge(self, *a, **kw):  # type: ignore[override]
            raise LLMError("all models failed")

    blog = f"blog.{DOMAIN}"
    world = World(
        names=[blog],
        dns={blog: DnsInfo(name=blog, cname=["old.github.io."], nxdomain=True)},
        fp=Fingerprint(url=HOME, cms="joomla", cms_version="3.9.0"),
        home_headers={},
    )
    world.install(monkeypatch)
    findings = await make_agent(tmp_path, llm=DownLLM()).run(DOMAIN, null_emitter())

    entry = by_kind(findings, "entry_point")
    assert len(entry) == 1
    assert entry[0].severity == 80  # top rule likelihood 0.9, capped at 80
    ranked = entry[0].data["ranked"]
    assert ranked[0]["vector"].startswith("Unclaimed host")
    likelihoods = [r["likelihood"] for r in ranked]
    assert likelihoods == sorted(likelihoods, reverse=True)
    assert entry[0].data["source"] == "rules"
    assert entry[0].data["header_gaps"] == [
        "strict-transport-security",
        "content-security-policy",
        "x-frame-options",
        "x-content-type-options",
    ]


async def test_entry_point_uses_ai_ranking_when_available(tmp_path, monkeypatch):
    world = World(fp=Fingerprint(url=HOME, cms="wordpress", cms_version="5.0"))
    world.install(monkeypatch)
    llm = FakeLLM(
        answers={
            "EntryPoints": {
                "ranked": [
                    {"vector": "Outdated WordPress plugins", "likelihood": 0.55, "why": "old", "fix": "update"},
                    {"vector": "Stale admin account", "likelihood": 0.3, "why": "x", "fix": "rotate"},
                ]
            }
        }
    )
    findings = await make_agent(tmp_path, llm=llm).run(DOMAIN, null_emitter())

    entry = by_kind(findings, "entry_point")[0]
    assert entry.severity == 55
    assert entry.data["source"] == "ai"
    assert entry.data["ranked"][0]["vector"] == "Outdated WordPress plugins"


async def test_timeout_is_retry_later_not_clean(tmp_path, monkeypatch):
    world = World(home_timeout=True)
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())
    assert kinds(findings) == ["retry_later"]


async def test_nothing_found_is_clean(tmp_path, monkeypatch):
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())
    assert kinds(findings) == ["clean"]
    assert findings[0].severity == 0


async def test_crtsh_outage_is_retry_later_not_clean(tmp_path, monkeypatch):
    """Real case (iisc.ac.in): crt.sh answered HTTP 502. An unchecked source must not become "clean"."""
    world = World()
    world.crt_error = "HTTP 502"
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())
    assert kinds(findings) == ["retry_later"]
    assert "certificate logs" in findings[0].summary


SPAM_PAGE = (
    "<html><body><h1>Placement cell</h1>"
    '<div style="display:none">bandar togel toto macau situs slot online gacor '
    '<a href="https://primatoto.example/">daftar</a></div></body></html>'
)
CLEAN_DEPT = "<html><body><h1>Mechanical</h1><p>Lab time slots and scatter plots for the course.</p></body></html>"


async def test_subdomain_with_injected_spam_is_reported(tmp_path, monkeypatch):
    world = World(
        names=[f"placements.{DOMAIN}", f"mech.{DOMAIN}"],
        pages={f"placements.{DOMAIN}": SPAM_PAGE, f"mech.{DOMAIN}": CLEAN_DEPT},
    )
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())

    spam = by_kind(findings, "injected_spam")
    assert len(spam) == 1, kinds(findings)
    assert spam[0].url == f"https://placements.{DOMAIN}/"
    assert spam[0].severity == 85
    assert "togel" in spam[0].data["terms"]
    assert spam[0].data["hidden_blocks"] == 1
    assert "clean" not in kinds(findings)
    assert kinds(findings)[-1] == "entry_point"


async def test_ordinary_slot_words_on_a_department_page_are_not_spam(tmp_path, monkeypatch):
    world = World(names=[f"mech.{DOMAIN}"], pages={f"mech.{DOMAIN}": CLEAN_DEPT})
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())
    assert kinds(findings) == ["clean"]


async def test_gambling_named_subdomain_is_not_swept(tmp_path, monkeypatch):
    world = World(names=[f"satta.{DOMAIN}"], pages={f"satta.{DOMAIN}": SPAM_PAGE})
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())
    assert not any("satta" in u for u in world.fetched)
    assert by_kind(findings, "injected_spam") == []


HOME_WITH_LINKS = (
    f'<a href="/NSS">NSS</a> <a href="https://www.{DOMAIN}/apssdc#top">APSSDC</a> <a href="/news">News</a> '
    '<a href="/brochure.pdf">PDF</a> <a href="/logout">Logout</a> <a href="https://other.example/x">x</a> '
    '<a href="/NSS/">dup</a>'
)
PLANTED = "<p>The motto of the National Service Scheme Togel Online is 'NOT ME BUT YOU'.</p>"
HONEST_NEWS = "<p>Police busted a cricket betting and satta matka racket near the campus.</p>"


def test_inner_links_keep_same_site_pages_only():
    from agents.locksmith.agent import inner_links

    links = inner_links(HOME_WITH_LINKS, HOME, DOMAIN)
    assert links == [f"https://{DOMAIN}/NSS", f"https://www.{DOMAIN}/apssdc", f"https://{DOMAIN}/news"]


async def test_planted_text_in_an_inner_page_is_reported(tmp_path, monkeypatch):
    """anits.org, Dec 2026: clean homepage, "Togel Online" slipped into the NSS page's paragraph."""
    world = World(
        home_html=HOME_WITH_LINKS,
        pages={f"{DOMAIN}/NSS": PLANTED, f"www.{DOMAIN}/apssdc": "<p>Skill development</p>",
               f"{DOMAIN}/news": HONEST_NEWS},
    )
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())

    spam = by_kind(findings, "injected_spam")
    assert len(spam) == 1, kinds(findings)
    assert spam[0].url == f"https://{DOMAIN}/NSS"
    assert spam[0].data["source"] == "page sweep"
    assert "togel" in spam[0].data["terms"]
    assert "Togel Online" in spam[0].data["excerpt"]
    assert not any(u.endswith((".pdf", "/logout")) or "other.example" in u for u in world.fetched)
    assert kinds(findings)[-1] == "entry_point"


async def test_honest_betting_news_on_an_inner_page_is_not_spam(tmp_path, monkeypatch):
    world = World(home_html='<a href="/news">News</a>', pages={f"{DOMAIN}/news": HONEST_NEWS})
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())
    assert kinds(findings) == ["clean"]


async def test_site_that_blocks_fake_googlebots_is_read_as_a_phone_visitor(tmp_path, monkeypatch):
    """svpec.edu.in, Dec 2026: 403 for a fake Googlebot, planted "Togel Online" for everyone else."""
    world = World(names=[f"nss.{DOMAIN}"], pages={f"nss.{DOMAIN}": PLANTED}, block_googlebot=True)
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())
    spam = by_kind(findings, "injected_spam")
    assert [f.url for f in spam] == [f"https://nss.{DOMAIN}/"]


async def test_hosts_serving_the_same_hacked_page_are_one_finding(tmp_path, monkeypatch):
    """atri.edu.in, Dec 2026: www., mail., webmail. and cpanel. all served one hacked homepage."""
    names = [f"mail.{DOMAIN}", f"www.{DOMAIN}", f"webmail.{DOMAIN}", f"placements.{DOMAIN}"]
    pages = {n: SPAM_PAGE for n in names[:3]}
    pages[f"placements.{DOMAIN}"] = SPAM_PAGE.replace("Placement cell", "Placements 2026")
    World(names=names, pages=pages).install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())

    spam = sorted(by_kind(findings, "injected_spam"), key=lambda f: f.url)
    assert [f.url for f in spam] == [f"https://placements.{DOMAIN}/", f"https://www.{DOMAIN}/"]
    www = spam[1]
    assert sorted(www.data["also_on"]) == [f"mail.{DOMAIN}", f"webmail.{DOMAIN}"]
    assert "2 more host(s)" in www.summary


async def test_slow_inner_pages_are_cut_off_and_listed_as_unchecked(tmp_path, monkeypatch):
    """A slow site must not use up the agent's whole time limit: unread pages are unchecked, not clean."""
    import asyncio

    import agents.locksmith.agent as lk

    monkeypatch.setattr(lk, "PAGE_SWEEP_BUDGET_S", 0.2)
    world = World(home_html='<a href="/slow">Slow</a> <a href="/NSS">NSS</a>', pages={f"{DOMAIN}/NSS": PLANTED})
    world.install(monkeypatch)
    real_fetch = lk.http_tool.fetch

    async def slow_fetch(url, profile="desktop", **kw):
        if url.endswith("/slow"):
            await asyncio.sleep(5)
        return await real_fetch(url, profile, **kw)

    monkeypatch.setattr("tools.http.fetch", slow_fetch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())
    assert [f.url for f in by_kind(findings, "injected_spam")] == [f"https://{DOMAIN}/NSS"]
    assert "clean" not in kinds(findings)


async def test_inner_pages_of_a_googlebot_blocking_site_are_read_once_as_a_phone(tmp_path, monkeypatch):
    world = World(home_html='<a href="/nss/">NSS</a>', pages={f"{DOMAIN}/nss": PLANTED}, block_googlebot=True)
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())
    assert [f.url for f in by_kind(findings, "injected_spam")] == [f"https://{DOMAIN}/nss/"]
    assert [p for u, p in world.profiles if u.endswith("/nss/")] == ["mobile_google"]


def _hang_on(monkeypatch, url_suffix: str, seconds: float = 5.0) -> None:
    """Make the fetch of one URL take `seconds` (the sweep budget cuts it off first)."""
    real_fetch = lk.http_tool.fetch

    async def fetch(url, profile="desktop", **kw):
        if url.endswith(url_suffix):
            await asyncio.sleep(seconds)
        return await real_fetch(url, profile, **kw)

    monkeypatch.setattr("tools.http.fetch", fetch)


async def test_hanging_subdomain_is_retry_later_not_clean(tmp_path, monkeypatch):
    """A subdomain that never answers inside the sweep budget is unchecked: retry later, never clean."""
    monkeypatch.setattr(lk, "SUB_SWEEP_BUDGET_S", 0.2)
    world = World(names=[f"mech.{DOMAIN}"], pages={f"mech.{DOMAIN}": CLEAN_DEPT})
    world.install(monkeypatch)
    _hang_on(monkeypatch, f"mech.{DOMAIN}/")
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())

    assert kinds(findings) == ["retry_later"]
    assert "retry later (not clean)" in findings[0].summary
    assert "time limit" in findings[0].summary


async def test_hanging_subdomain_beside_a_real_finding_is_still_reported_as_retry_later(tmp_path, monkeypatch):
    monkeypatch.setattr(lk, "SUB_SWEEP_BUDGET_S", 0.2)
    world = World(
        names=[f"placements.{DOMAIN}", f"mech.{DOMAIN}"],
        pages={f"placements.{DOMAIN}": SPAM_PAGE, f"mech.{DOMAIN}": CLEAN_DEPT},
    )
    world.install(monkeypatch)
    _hang_on(monkeypatch, f"mech.{DOMAIN}/")
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())

    assert kinds(findings) == ["injected_spam", "retry_later", "entry_point"]
    assert "clean" not in kinds(findings)
    assert "mech" in findings[1].summary or "could not finish" in findings[1].summary


async def test_read_budget_already_spent_leaves_the_sweeps_unchecked(tmp_path, monkeypatch):
    monkeypatch.setattr(lk, "READ_BUDGET_S", 0.0)
    world = World(names=[f"mech.{DOMAIN}"], pages={f"mech.{DOMAIN}": SPAM_PAGE})
    world.install(monkeypatch)
    _hang_on(monkeypatch, f"mech.{DOMAIN}/")
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())

    assert kinds(findings) == ["retry_later"]
    assert "clean" not in kinds(findings)


async def test_nineteen_subdomains_all_read_and_the_same_findings_come_out(tmp_path, monkeypatch):
    """Concurrent reads must not change what is reported: two planted subdomains, seventeen clean ones."""
    clean = [f"s{i:02d}.{DOMAIN}" for i in range(17)]
    spam_a = f"placements.{DOMAIN}"
    spam_b = f"admissions.{DOMAIN}"
    names = [*clean, spam_a, spam_b]
    pages = {spam_a: SPAM_PAGE, spam_b: SPAM_PAGE.replace("Placement cell", "Admissions 2026")}
    world = World(names=names, pages=pages)
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())

    spam = sorted(f.url for f in by_kind(findings, "injected_spam"))
    assert spam == [f"https://{spam_b}/", f"https://{spam_a}/"]
    assert not any(k in kinds(findings) for k in ("clean", "retry_later"))
    assert sum(1 for u, p in world.profiles if p == "googlebot" and u.startswith("https://s")) == 17


async def test_betting_like_subdomain_is_read_before_plain_ones(tmp_path, monkeypatch):
    world = World(names=[f"news.{DOMAIN}", f"mech.{DOMAIN}", f"betaportal.{DOMAIN}"])
    world.install(monkeypatch)
    await make_agent(tmp_path).run(DOMAIN, null_emitter())

    sub_reads = [u for u in world.fetched if u.startswith("https://") and DOMAIN in u and u != HOME]
    assert sub_reads[0] == f"https://betaportal.{DOMAIN}/"
    assert sub_reads[1:] == [f"https://mech.{DOMAIN}/", f"https://news.{DOMAIN}/"]


async def test_apex_homepage_is_read_once_for_both_sweeps(tmp_path, monkeypatch):
    """The apex host is a live subdomain and the homepage: one Googlebot read, not two."""
    world = World(names=[DOMAIN, f"mech.{DOMAIN}"], pages={DOMAIN: CLEAN_DEPT})
    world.install(monkeypatch)
    await make_agent(tmp_path).run(DOMAIN, null_emitter())

    assert [p for u, p in world.profiles if u == HOME].count("googlebot") == 1


async def test_third_party_host_is_fetched_once_for_the_takeover_check_and_the_spam_sweep(tmp_path, monkeypatch):
    news = f"news.{DOMAIN}"
    world = World(
        names=[news],
        dns={news: DnsInfo(name=news, cname=["gone-app.azurewebsites.net."], a=["192.0.2.7"])},
        pages={news: "<h1>404 Web Site not found.</h1>"},
    )
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())

    assert world.fetched.count(f"https://{news}/") == 1
    dang = by_kind(findings, "dangling_subdomain")
    assert len(dang) == 1 and dang[0].data["method"] == "fingerprint"


def test_inner_links_puts_spam_like_pages_first_and_keeps_page_order_otherwise():
    from agents.locksmith.agent import inner_links

    html = (
        '<a href="/about">About</a><a href="/admissions">Admissions</a>'
        '<a href="/news/rummy-game-apk-1bP2Nw.htm">x</a><a href="/contact-us">Contact</a>'
    )
    links = inner_links(html, "https://www.x.ac.in/", "x.ac.in", limit=3)
    assert links[0] == "https://www.x.ac.in/news/rummy-game-apk-1bP2Nw.htm"
    assert links[1:] == ["https://www.x.ac.in/about", "https://www.x.ac.in/admissions"]


async def test_sitemap_entries_are_swept_and_spam_named_sitemaps_are_signals(tmp_path, monkeypatch):
    world = World()
    world.sitemap_urls = [f"https://{DOMAIN}/about", f"https://{DOMAIN}/slot-gacor-maxwin"]
    world.spam_sitemaps = [f"https://{DOMAIN}/sitemap-casino.xml"]
    world.install(monkeypatch)
    findings = await make_agent(tmp_path).run(DOMAIN, null_emitter())
    assert f"https://{DOMAIN}/slot-gacor-maxwin" in world.fetched  # sitemap page read, spam-named first
    assert not any("sitemap-casino" in u for u in world.fetched)  # spam-named sitemap never fetched
    entry = by_kind(findings, "entry_point")
    assert entry and "sitemap" in str(entry[0].data).lower()

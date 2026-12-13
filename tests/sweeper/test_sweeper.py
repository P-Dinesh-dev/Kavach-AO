"""Sweeper tests: sitemap caps, spam flags, no fetch of gambling URLs, rotation, skips. Offline."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx

import tools._util as util
import tools.commoncrawl as commoncrawl
import tools.http as http
import tools.sitemap as sitemap
from agents.core import Emitter, FakeLLM, MemorySink, Settings, get_settings
from agents.core.base import AgentContext
from agents.sweeper import domains
from agents.sweeper.agent import SweeperAgent

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
XML = {"content-type": "application/xml"}
TEXT = {"content-type": "text/plain"}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PER_DOMAIN_MIN_INTERVAL_S", "0")
    monkeypatch.setenv("HTTP_TIMEOUT_S", "15")
    get_settings.cache_clear()
    monkeypatch.setattr(util, "RETRY_BACKOFF_S", 0)
    monkeypatch.setattr(http, "RETRY_BACKOFF_S", 0)
    yield
    get_settings.cache_clear()


def make_agent(tmp_path) -> tuple[SweeperAgent, Settings]:
    settings = Settings(data_dir=tmp_path / "data")
    return SweeperAgent(AgentContext(settings=settings, llm=FakeLLM())), settings


def urlset(base: str, *paths: str) -> str:
    return "<urlset>" + "".join(f"<url><loc>{base}{p}</loc></url>" for p in paths) + "</urlset>"


def sitemap_index(*locs: str) -> str:
    return "<sitemapindex>" + "".join(f"<sitemap><loc>{u}</loc></sitemap>" for u in locs) + "</sitemapindex>"


def write_frontier(settings: Settings, known: list[str], seen: list[str]) -> None:
    path = settings.cache_dir / "hunter" / "frontier.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"known_hosts": known, "seen_hosts": seen}), encoding="utf-8")


def sink_emitter() -> tuple[Emitter, MemorySink]:
    sink = MemorySink()
    return Emitter("scan-test", "sweeper", [sink]), sink


def step_messages(sink: MemorySink) -> list[str]:
    return [ev.message for ev in sink.events if ev.type == "step"]


# --- sitemap reader: nested index and caps ----------------------------------------------


async def test_nested_sitemap_index_is_followed_within_the_file_cap():
    base = "https://portal.odisha.gov.in"
    children = {f"{base}/sm-{i}.xml": urlset(base, f"/notice-{i}-a", f"/notice-{i}-b") for i in range(1, 8)}
    with respx.mock(assert_all_called=False) as rx:
        rx.get(f"{base}/robots.txt").mock(return_value=httpx.Response(200, text="", headers=TEXT))
        rx.get(f"{base}/sitemap.xml").mock(return_value=httpx.Response(404))
        rx.get(f"{base}/sitemap_index.xml").mock(return_value=httpx.Response(200, text=sitemap_index(*children), headers=XML))
        for url, body in children.items():
            rx.get(url).mock(return_value=httpx.Response(200, text=body, headers=XML))
        read = await sitemap.read_site("portal.odisha.gov.in")
        sitemap_requests = [c for c in rx.calls if c.request.url.path != "/robots.txt"]
    assert len(sitemap_requests) == sitemap.MAX_NESTED_SITEMAPS == 5
    assert f"{base}/notice-3-b" in read.urls
    assert f"{base}/notice-4-a" not in read.urls
    assert read.capped is True
    assert read.reachable is True


async def test_url_cap_keeps_at_most_5000_urls_per_site():
    base = "https://big.gov.in"
    body = urlset(base, *(f"/page-{i}" for i in range(5005)))
    with respx.mock(assert_all_called=False) as rx:
        rx.get(f"{base}/robots.txt").mock(return_value=httpx.Response(404))
        rx.get(f"{base}/sitemap.xml").mock(return_value=httpx.Response(200, text=body, headers=XML))
        rx.get(f"{base}/sitemap_index.xml").mock(return_value=httpx.Response(404))
        read = await sitemap.read_site("big.gov.in")
    assert len(read.urls) == sitemap.MAX_SITE_URLS == 5000
    assert read.capped is True


async def test_sitemap_entries_on_other_hosts_are_ignored():
    base = "https://portal.gov.in"
    body = urlset("https://spam.example.com", "/casino-bonus") + urlset(base, "/notices/a")
    with respx.mock(assert_all_called=False) as rx:
        rx.get(f"{base}/robots.txt").mock(return_value=httpx.Response(404))
        rx.get(f"{base}/sitemap.xml").mock(return_value=httpx.Response(200, text=body, headers=XML))
        rx.get(f"{base}/sitemap_index.xml").mock(return_value=httpx.Response(404))
        read = await sitemap.read_site("portal.gov.in")
    assert read.urls == [f"{base}/notices/a"]


# --- sweep: flags, normal pages, gambling URLs never requested ---------------------------


async def test_spam_paths_are_flagged_with_reason_and_normal_pages_are_not(tmp_path):
    agent, _ = make_agent(tmp_path)
    base = "https://portal.gov.in"
    spam = [
        "/lottery/Aviator-Hack-Apk-Daman.html",
        "/install/best-online-satta-matka-sites-1.html",
        "/update-satta-matka-r",
        "/slot-gacor-login",
    ]
    normal = ["/notices/admission-2026.html", "/about-us", "/departments/water/tenders"]
    emit, _ = sink_emitter()
    with respx.mock(assert_all_called=False) as rx:
        rx.get(f"{base}/robots.txt").mock(return_value=httpx.Response(404))
        rx.get(f"{base}/sitemap.xml").mock(
            return_value=httpx.Response(200, text=urlset(base, *spam, *normal), headers=XML)
        )
        rx.get(f"{base}/sitemap_index.xml").mock(return_value=httpx.Response(404))
        findings = await agent.sweep(["portal.gov.in"], emit, limit=5)

    assert {f.url for f in findings} == {f"{base}{p}" for p in spam}
    by_path = {f.data["reason"].split(" ")[2]: f for f in findings}
    lottery = by_path["/lottery/Aviator-Hack-Apk-Daman.html"]
    assert lottery.kind == "suspect_url" and lottery.agent == "sweeper"
    assert lottery.data["source"] == "sitemap"
    assert lottery.data["host"] == "portal.gov.in"
    assert "sitemap lists /lottery/Aviator-Hack-Apk-Daman.html with words:" in lottery.data["reason"]
    assert "aviator" in lottery.data["reason"]
    assert 0 < lottery.severity <= 100


async def test_at_most_five_findings_per_site(tmp_path):
    agent, _ = make_agent(tmp_path)
    base = "https://rich.gov.in"
    spam = [f"/casino-{i}" for i in range(7)]
    emit, _ = sink_emitter()
    with respx.mock(assert_all_called=False) as rx:
        rx.get(f"{base}/robots.txt").mock(return_value=httpx.Response(404))
        rx.get(f"{base}/sitemap.xml").mock(return_value=httpx.Response(200, text=urlset(base, *spam), headers=XML))
        rx.get(f"{base}/sitemap_index.xml").mock(return_value=httpx.Response(404))
        findings = await agent.sweep(["rich.gov.in"], emit, limit=1)
    assert len(findings) == 5


async def test_gambling_urls_are_never_requested(tmp_path):
    agent, _ = make_agent(tmp_path)
    base = "https://portal.gov.in"
    robots = f"User-agent: *\nDisallow: /lottery/\nSitemap: {base}/togel-sitemap.xml\nSitemap: {base}/sitemap.xml\n"
    spam_page = f"{base}/lottery/Aviator-Hack-Apk-Daman.html"
    emit, _ = sink_emitter()
    with respx.mock(assert_all_called=False) as rx:
        rx.get(f"{base}/robots.txt").mock(return_value=httpx.Response(200, text=robots, headers=TEXT))
        rx.get(f"{base}/sitemap.xml").mock(
            return_value=httpx.Response(200, text=urlset(base, "/lottery/Aviator-Hack-Apk-Daman.html", "/notice-1"), headers=XML)
        )
        rx.get(f"{base}/sitemap_index.xml").mock(return_value=httpx.Response(404))
        togel = rx.get(f"{base}/togel-sitemap.xml").mock(return_value=httpx.Response(200, text="", headers=XML))
        page = rx.get(spam_page).mock(return_value=httpx.Response(200, text="<title>x</title>"))
        findings = await agent.sweep(["portal.gov.in"], emit, limit=1)
        requested = {c.request.url.path for c in rx.calls}

    assert togel.call_count == 0
    assert page.call_count == 0
    assert "/robots.txt" in requested  # the mock did see traffic
    assert "/lottery/Aviator-Hack-Apk-Daman.html" not in requested
    assert requested <= {"/robots.txt", "/sitemap.xml", "/sitemap_index.xml"}
    # The spam-named sitemap is still listed as a lead, just not requested.
    assert f"{base}/togel-sitemap.xml" in {f.url for f in findings}
    assert f"{spam_page}" in {f.url for f in findings}


# --- new_site flag and failures ----------------------------------------------------------


async def test_new_site_is_false_only_for_hunter_known_hosts(tmp_path):
    agent, settings = make_agent(tmp_path)
    write_frontier(settings, known=["known.gov.in"], seen=["seen.gov.in"])
    emit, _ = sink_emitter()
    spam_body = urlset("https://{h}", "/casino-now")
    with respx.mock(assert_all_called=False) as rx:
        for host in ("known.gov.in", "seen.gov.in", "new.gov.in"):
            rx.get(f"https://{host}/robots.txt").mock(return_value=httpx.Response(404))
            rx.get(f"https://{host}/sitemap.xml").mock(
                return_value=httpx.Response(200, text=spam_body.replace("{h}", host), headers=XML)
            )
            rx.get(f"https://{host}/sitemap_index.xml").mock(return_value=httpx.Response(404))
        findings = await agent.sweep(["known.gov.in", "seen.gov.in", "new.gov.in"], emit, limit=3)
    flags = {f.data["host"]: f.data["new_site"] for f in findings}
    assert flags == {"known.gov.in": False, "seen.gov.in": True, "new.gov.in": True}


async def test_failing_domain_is_skipped_and_counted_never_reported_clean(tmp_path):
    agent, _ = make_agent(tmp_path)
    emit, sink = sink_emitter()
    with respx.mock(assert_all_called=False) as rx:
        rx.get("https://ok.gov.in/robots.txt").mock(return_value=httpx.Response(404))
        rx.get("https://ok.gov.in/sitemap.xml").mock(
            return_value=httpx.Response(200, text=urlset("https://ok.gov.in", "/casino-x"), headers=XML)
        )
        rx.get("https://ok.gov.in/sitemap_index.xml").mock(return_value=httpx.Response(404))
        for path in ("/robots.txt", "/sitemap.xml", "/sitemap_index.xml"):
            rx.get(f"https://down.gov.in{path}").mock(side_effect=httpx.ReadTimeout("slow"))
        findings = await agent.sweep(["ok.gov.in", "down.gov.in"], emit, limit=2)

    assert {f.data["host"] for f in findings} == {"ok.gov.in"}
    assert all(f.kind == "suspect_url" for f in findings)  # no clean or retry findings for the failed site
    messages = step_messages(sink)
    assert any("checked 1 sites" in m and "1 skipped" in m for m in messages)
    # Both hosts were attempted, so both are recorded as swept.
    state = domains.load_state(agent.settings)
    assert {"ok.gov.in", "down.gov.in"} <= set(state.last_swept)


async def test_run_sweeps_one_domain(tmp_path):
    agent, _ = make_agent(tmp_path)
    emit, _ = sink_emitter()
    with respx.mock(assert_all_called=False) as rx:
        rx.get("https://solo.gov.in/robots.txt").mock(return_value=httpx.Response(404))
        rx.get("https://solo.gov.in/sitemap.xml").mock(
            return_value=httpx.Response(200, text=urlset("https://solo.gov.in", "/update-satta-matka-r"), headers=XML)
        )
        rx.get("https://solo.gov.in/sitemap_index.xml").mock(return_value=httpx.Response(404))
        findings = await agent.run("https://www.solo.gov.in/", emit)
    assert [f.data["host"] for f in findings] == ["solo.gov.in"]


async def test_sweep_without_domains_uses_common_crawl_when_frontier_is_empty(tmp_path, monkeypatch):
    agent, _ = make_agent(tmp_path)
    emit, sink = sink_emitter()

    async def fake_cc(pattern, limit=300):
        return ["cc1.ac.in"] if pattern == "*.ac.in" else []

    monkeypatch.setattr(commoncrawl, "cc_hosts", fake_cc)
    with respx.mock(assert_all_called=False) as rx:
        rx.get("https://cc1.ac.in/robots.txt").mock(return_value=httpx.Response(404))
        rx.get("https://cc1.ac.in/sitemap.xml").mock(return_value=httpx.Response(404))
        rx.get("https://cc1.ac.in/sitemap_index.xml").mock(return_value=httpx.Response(404))
        findings = await agent.sweep([], emit, limit=3)
    assert findings == []
    assert any("checked 1 sites" in m for m in step_messages(sink))


# --- domain choice: priority, rotation, 7-day skip ---------------------------------------


def seen_hosts(n: int = 10) -> list[str]:
    return [f"h{i}.gov.in" for i in range(n)]


def test_pick_domains_priority_is_frontier_then_store_then_common_crawl(tmp_path):
    _, settings = make_agent(tmp_path)
    write_frontier(settings, known=[], seen=seen_hosts())
    picked = domains.pick_domains(
        settings,
        20,
        store_domains=["store.ac.in", "https://www.example.com/x", "odd.nic.in"],
        cc_hosts=["cc.edu.in", "store.ac.in", "gov.in"],
        now=NOW,
    )
    assert picked == [*seen_hosts(), "store.ac.in", "odd.nic.in", "cc.edu.in"]


def test_pick_domains_rotates_through_new_sites(tmp_path):
    _, settings = make_agent(tmp_path)
    write_frontier(settings, known=[], seen=seen_hosts())
    first = domains.pick_domains(settings, 4, now=NOW)
    assert first == ["h0.gov.in", "h1.gov.in", "h2.gov.in", "h3.gov.in"]
    domains.mark_swept(settings, first, now=NOW)
    second = domains.pick_domains(settings, 4, now=NOW)
    assert second == ["h4.gov.in", "h5.gov.in", "h6.gov.in", "h7.gov.in"]
    domains.mark_swept(settings, second, now=NOW)
    # Only the sites not swept in the last 7 days remain; the walk wraps past the end of the list.
    third = domains.pick_domains(settings, 4, now=NOW)
    assert third == ["h8.gov.in", "h9.gov.in"]
    domains.mark_swept(settings, third, now=NOW)
    later = domains.pick_domains(settings, 4, now=NOW + timedelta(days=8))
    assert later == ["h8.gov.in", "h9.gov.in", "h0.gov.in", "h1.gov.in"]


def test_pick_domains_skips_sites_swept_in_the_last_7_days(tmp_path):
    _, settings = make_agent(tmp_path)
    write_frontier(settings, known=[], seen=seen_hosts(5))
    domains.mark_swept(settings, ["h0.gov.in"], now=NOW)
    # Start the cursor at the swept site on purpose: it must be skipped.
    domains.save_state(settings, domains.SweepState(cursor=0, last_swept=domains.load_state(settings).last_swept))
    assert domains.pick_domains(settings, 3, now=NOW + timedelta(days=1)) == ["h1.gov.in", "h2.gov.in", "h3.gov.in"]
    # After 7 days the site is eligible again.
    domains.save_state(settings, domains.SweepState(cursor=0, last_swept=domains.load_state(settings).last_swept))
    assert domains.pick_domains(settings, 1, now=NOW + timedelta(days=8)) == ["h0.gov.in"]


# --- Common Crawl host lister ------------------------------------------------------------


async def test_cc_hosts_lists_distinct_official_hosts_and_caches_them():
    collinfo = [{"id": "CC-MAIN-2026-10", "cdx-api": "https://index.commoncrawl.org/CC-MAIN-2026-10-index"}]
    rows = [
        {"url": "https://www.iitb.ac.in/a"},
        {"url": "https://iitb.ac.in/b"},
        {"url": "https://kbpcoes.ac.in/c"},
        {"url": "https://evil.example.com/z"},
    ]
    body = "\n".join(json.dumps(r) for r in rows)
    with respx.mock(assert_all_called=False) as rx:
        rx.get("https://index.commoncrawl.org/collinfo.json").mock(return_value=httpx.Response(200, json=collinfo))
        route = rx.get("https://index.commoncrawl.org/CC-MAIN-2026-10-index").mock(
            return_value=httpx.Response(200, text=body)
        )
        hosts = await commoncrawl.cc_hosts("*.ac.in", limit=50)
        again = await commoncrawl.cc_hosts("*.ac.in", limit=50)
    assert hosts == ["iitb.ac.in", "kbpcoes.ac.in"]
    assert again == hosts
    assert route.call_count == 1
    assert route.calls[0].request.url.params["url"] == "*.ac.in/*"

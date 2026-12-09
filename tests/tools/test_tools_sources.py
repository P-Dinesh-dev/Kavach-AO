"""tools.dns, rdap, sitemap, fingerprint, commoncrawl: offline tests with fakes and respx."""

from __future__ import annotations

import json
from types import SimpleNamespace

import dns.exception
import dns.resolver
import httpx
import respx

from tools import dns as dns_tool
from tools.commoncrawl import cc_search
from tools.fingerprint import fingerprint
from tools.rdap import rdap
from tools.sitemap import parse_sitemap, robots_sitemaps, sweep

HTML = {"content-type": "text/html; charset=utf-8"}
XML = {"content-type": "application/xml"}


# --- dns ---------------------------------------------------------------------------


class FakeResolver:
    def __init__(self, table: dict[str, object]):
        self.table = table
        self.asked: list[tuple[str, str]] = []

    async def resolve(self, name, rdtype):
        self.asked.append((name, rdtype))
        outcome = self.table.get(rdtype, dns.resolver.NoAnswer())
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _rr(text: str):
    return SimpleNamespace(to_text=lambda: text)


async def test_resolve_maps_records_and_flags_nxdomain(monkeypatch):
    table = {
        "A": dns.resolver.NXDOMAIN(),
        "CNAME": [SimpleNamespace(target=SimpleNamespace(to_text=lambda: "bucket.s3.amazonaws.com."))],
        "TXT": [SimpleNamespace(strings=[b"google-site-verification=abc"])],
        "MX": [SimpleNamespace(preference=10, exchange=SimpleNamespace(to_text=lambda: "mx.example.in."))],
    }
    monkeypatch.setattr(dns_tool, "_make_resolver", lambda: FakeResolver(table))
    info = await dns_tool.resolve("Gone.Example.gov.in.")
    assert info.name == "gone.example.gov.in"
    assert info.nxdomain is True
    assert info.cname == ["bucket.s3.amazonaws.com"]
    assert info.txt == ["google-site-verification=abc"]
    assert info.mx == ["10 mx.example.in"]
    assert info.a == [] and info.error is None


async def test_resolve_reports_timeouts_as_error_only_when_everything_failed(monkeypatch):
    table = {t: dns.exception.Timeout() for t in dns_tool.RECORD_TYPES}
    monkeypatch.setattr(dns_tool, "_make_resolver", lambda: FakeResolver(table))
    info = await dns_tool.resolve("slow.example.in")
    assert info.error is not None and "timeout" in info.error
    assert info.nxdomain is False


async def test_resolve_partial_failure_is_not_an_error(monkeypatch):
    table = {"A": [_rr("203.0.113.7")], "TXT": dns.exception.Timeout()}
    monkeypatch.setattr(dns_tool, "_make_resolver", lambda: FakeResolver(table))
    info = await dns_tool.resolve("ok.example.in")
    assert info.a == ["203.0.113.7"]
    assert info.error is None


async def test_resolve_many_returns_one_result_per_name(monkeypatch):
    monkeypatch.setattr(dns_tool, "_make_resolver", lambda: FakeResolver({"A": [_rr("192.0.2.1")]}))
    results = await dns_tool.resolve_many(["a.example.in", "b.example.in"], concurrency=2)
    assert [r.name for r in results] == ["a.example.in", "b.example.in"]


# --- rdap --------------------------------------------------------------------------


RDAP_BODY = {
    "events": [
        {"eventAction": "last changed", "eventDate": "2025-01-01T00:00:00Z"},
        {"eventAction": "registration", "eventDate": "2010-05-04T10:00:00Z"},
    ],
    "entities": [
        {
            "roles": ["registrar"],
            "vcardArray": ["vcard", [["version", {}, "text", "4.0"], ["fn", {}, "text", "Example Registrar Ltd"]]],
        }
    ],
    "nameservers": [{"ldhName": "NS1.EXAMPLE.NET"}, {"ldhName": "ns2.example.net"}],
}


async def test_rdap_parses_registration_age_registrar_and_nameservers():
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get("https://rdap.org/domain/nic.in").mock(return_value=httpx.Response(200, json=RDAP_BODY))
        info = await rdap("www.nic.in")
    assert info.domain == "nic.in"
    assert info.registered == "2010-05-04"
    assert info.age_days is not None and info.age_days > 365 * 10
    assert info.registrar == "Example Registrar Ltd"
    assert info.nameservers == ["ns1.example.net", "ns2.example.net"]
    assert info.error is None


async def test_rdap_404_is_an_error_not_an_empty_success():
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get("https://rdap.org/domain/unknown.gov.in").mock(return_value=httpx.Response(404))
        info = await rdap("unknown.gov.in")
    assert info.error == "HTTP 404"
    assert info.age_days is None


# --- sitemap -----------------------------------------------------------------------


def test_robots_sitemaps_and_parse_sitemap_index_and_urlset():
    robots = "User-agent: *\nDisallow: /admin\nSitemap: https://x.gov.in/sm-index.xml\nsitemap: https://x.gov.in/other.xml\n"
    assert robots_sitemaps(robots) == ["https://x.gov.in/sm-index.xml", "https://x.gov.in/other.xml"]
    kind, locs = parse_sitemap(
        '<?xml version="1.0"?><sitemapindex><sitemap><loc>https://x.gov.in/s1.xml</loc></sitemap></sitemapindex>'
    )
    assert kind == "index" and locs == ["https://x.gov.in/s1.xml"]
    kind, locs = parse_sitemap(
        "<urlset><url><loc>https://x.gov.in/a</loc></url><url><loc>https://x.gov.in/apps-free-download</loc></url></urlset>"
    )
    assert kind == "urls" and len(locs) == 2


async def test_sweep_follows_index_and_flags_spam_urls():
    robots = "User-agent: *\nSitemap: https://x.gov.in/sm-index.xml\n"
    index = (
        '<sitemapindex><sitemap><loc>https://x.gov.in/s1.xml</loc></sitemap></sitemapindex>'
    )
    urlset = (
        "<urlset>"
        "<url><loc>https://x.gov.in/notices/2024</loc></url>"
        "<url><loc>https://x.gov.in/casino-bonus-apk-slot</loc></url>"
        "</urlset>"
    )
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get("https://x.gov.in/robots.txt").mock(
            return_value=httpx.Response(200, text=robots, headers={"content-type": "text/plain"})
        )
        rx.get("https://x.gov.in/sm-index.xml").mock(return_value=httpx.Response(200, text=index, headers=XML))
        rx.get("https://x.gov.in/s1.xml").mock(return_value=httpx.Response(200, text=urlset, headers=XML))
        result = await sweep("x.gov.in")
    assert result.error is None
    assert result.sitemaps == ["https://x.gov.in/sm-index.xml", "https://x.gov.in/s1.xml"]
    assert "https://x.gov.in/notices/2024" in result.urls
    assert result.suspicious_urls == ["https://x.gov.in/casino-bonus-apk-slot"]


async def test_sweep_reports_error_when_nothing_could_be_read():
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get("https://x.gov.in/robots.txt").mock(side_effect=httpx.ReadTimeout("slow"))
        rx.get("https://x.gov.in/sitemap.xml").mock(return_value=httpx.Response(404))
        result = await sweep("x.gov.in")
    assert result.urls == []
    assert result.error is not None and "timeout" in result.error


# --- fingerprint -------------------------------------------------------------------


async def test_fingerprint_reads_wordpress_generator_and_server_header():
    html = (
        '<html><head><meta name="generator" content="WordPress 6.4.2">'
        '<link href="/wp-content/themes/x/style.css?ver=6.4.2"></head><body></body></html>'
    )
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get("https://blog.gov.in/").mock(
            return_value=httpx.Response(
                200, text=html, headers={**HTML, "server": "Apache/2.4.58", "x-powered-by": "PHP/8.2"}
            )
        )
        fp = await fingerprint("https://blog.gov.in/")
    assert fp.server == "Apache/2.4.58"
    assert fp.powered_by == "PHP/8.2"
    assert fp.cms == "wordpress"
    assert fp.cms_version == "6.4.2"
    assert any("generator" in s for s in fp.signals)


async def test_fingerprint_joomla_asset_path_then_changelog_version():
    html = '<html><head><script src="/media/jui/js/jquery.min.js"></script></head><body></body></html>'
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get("https://college.ac.in/").mock(return_value=httpx.Response(200, text=html, headers=HTML))
        rx.get("https://college.ac.in/CHANGELOG.txt").mock(
            return_value=httpx.Response(200, text="Joomla! 4.4.1 Stable [Chilli]", headers={"content-type": "text/plain"})
        )
        fp = await fingerprint("https://college.ac.in/")
    assert fp.cms == "joomla"
    assert fp.cms_version == "4.4.1"


# --- commoncrawl -------------------------------------------------------------------


async def test_cc_search_uses_latest_collection_and_keeps_only_suspicious_urls():
    collinfo = [{"id": "CC-MAIN-2026-10", "cdx-api": "https://index.commoncrawl.org/CC-MAIN-2026-10-index"}]
    rows = [
        {"url": "https://kbpcoes.edu.in/about", "timestamp": "20260101", "status": "200", "mime": "text/html"},
        {"url": "https://kbpcoes.edu.in/amp/slot-gacor-togel", "timestamp": "20260102", "status": "200"},
        {"url": "https://kbpcoes.edu.in/news", "timestamp": "20260103", "status": "200"},
    ]
    body = "\n".join(json.dumps(r) for r in rows)
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get("https://index.commoncrawl.org/collinfo.json").mock(return_value=httpx.Response(200, json=collinfo))
        route = rx.get("https://index.commoncrawl.org/CC-MAIN-2026-10-index").mock(
            return_value=httpx.Response(200, text=body)
        )
        results = await cc_search("*.edu.in/*", limit=50)
    assert route.call_count == 1
    assert route.calls[0].request.url.params["url"] == "*.edu.in/*"
    assert [r.url for r in results] == ["https://kbpcoes.edu.in/amp/slot-gacor-togel"]
    assert results[0].source == "commoncrawl"
    assert results[0].extra["status"] == "200"
    assert results[0].rank == 1


async def test_cc_search_returns_empty_when_index_is_unreachable():
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get("https://index.commoncrawl.org/collinfo.json").mock(return_value=httpx.Response(503))
        assert await cc_search("*.gov.in/*") == []


async def test_fingerprint_ignores_plugin_asset_versions():
    """Real false alarm (iisc.ac.in): a plugin's ?ver=3.113.1 was read as the WordPress core version."""
    html = (
        '<html><head><link href="/wp-content/plugins/elementor/a.css?ver=3.113.1">'
        '<script src="/wp-includes/js/jquery/jquery.min.js?ver=3.7.1"></script>'
        '<link href="/wp-includes/css/dist/block-library/style.min.css?ver=6.5.2">'
        '<script src="/wp-includes/js/wp-emoji-release.min.js?ver=6.5.2"></script></head><body></body></html>'
    )
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as rx:
        rx.get("https://uni.ac.in/").mock(return_value=httpx.Response(200, text=html, headers=HTML))
        rx.get("https://uni.ac.in/readme.html").mock(return_value=httpx.Response(404, text="", headers=HTML))
        fp = await fingerprint("https://uni.ac.in/")
    assert fp.cms == "wordpress"
    assert fp.cms_version == "6.5.2"  # core assets; not the plugin's 3.113.1 nor bundled jQuery's 3.7.1


async def test_fingerprint_rejects_implausible_version():
    html = '<html><head><meta name="generator" content="WordPress 3113.1"></head></html>'
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as rx:
        rx.get("https://uni.ac.in/").mock(return_value=httpx.Response(200, text=html, headers=HTML))
        rx.get("https://uni.ac.in/readme.html").mock(return_value=httpx.Response(404, text="", headers=HTML))
        fp = await fingerprint("https://uni.ac.in/")
    assert fp.cms == "wordpress" and fp.cms_version is None


async def test_fingerprint_bundled_jquery_alone_gives_no_version():
    """Second real misread (iisc.ac.in): wp-includes/js/jquery/...?ver=3.7.1 is jQuery's version."""
    html = '<html><head><script src="/wp-includes/js/jquery/jquery.min.js?ver=3.7.1"></script></head></html>'
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get("https://uni.ac.in/").mock(return_value=httpx.Response(200, text=html, headers=HTML))
        rx.get("https://uni.ac.in/readme.html").mock(return_value=httpx.Response(404, text="", headers=HTML))
        fp = await fingerprint("https://uni.ac.in/")
    assert fp.cms == "wordpress" and fp.cms_version is None

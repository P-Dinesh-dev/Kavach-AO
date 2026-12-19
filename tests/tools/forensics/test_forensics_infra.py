"""tools.forensics.infra: host roles, vendor credits, campaign IDs, shared keys, hosting (DNS mocked). Offline."""

from __future__ import annotations

import base64

import dns.exception
import pytest

import tools.forensics.infra as infra
from tools.models import DnsInfo


@pytest.mark.parametrize(
    ("host", "site", "role"),
    [
        ("fbnc-staging.mohfw.gov.in", "mohfw.gov.in", "staging"),
        ("webmail.atri.edu.in", "atri.edu.in", "service_panel"),
        ("www.telangana.gov.in", "telangana.gov.in", "www"),
        ("lms.x.ac.in", "x.ac.in", "app"),
        ("telangana.gov.in", "telangana.gov.in", "main"),
        ("old-portal.x.gov.in", "x.gov.in", "legacy"),
        ("cpanel.x.gov.in", "x.gov.in", "service_panel"),
        ("uat.x.gov.in", "x.gov.in", "staging"),
        ("news.x.gov.in", "x.gov.in", "other"),
        # The site's own labels are never judged: "test-state" is not a staging marker here.
        ("lms.test-state.gov.in", "test-state.gov.in", "app"),
        # Whole tokens only: "latest" and "devices" do not count as "test" or "dev".
        ("latest.x.gov.in", "x.gov.in", "other"),
        ("devices.x.gov.in", "x.gov.in", "other"),
    ],
)
def test_host_role_table(host: str, site: str, role: str):
    result = infra.host_role(host, site)
    assert result.host == host
    assert result.role == role
    assert result.reason and "\n" not in result.reason


def test_host_role_www_is_never_main_and_a_www_site_argument_is_normalised():
    assert infra.host_role("www.telangana.gov.in", "telangana.gov.in").role == "www"
    assert infra.host_role("telangana.gov.in", "www.telangana.gov.in").role == "main"


FOOTER_CASES = [
    (
        "<footer>© 2025 State Portal. Designed by XYZ Infotech Pvt. Ltd. | All rights reserved</footer>",
        ["XYZ Infotech Pvt. Ltd"],
    ),
    ("<p>Developed &amp; Maintained by ABC Solutions.</p>", ["ABC Solutions"]),
    (
        "<div>Designed and developed by <a href='x'>Spark Web Pvt Ltd</a>, Hyderabad</div>",
        ["Spark Web Pvt Ltd"],
    ),
    ("<span>Website design: Kalyan Web Works</span>", ["Kalyan Web Works"]),
    ("<footer>Powered by WordPress</footer>", []),
    ("<footer>Powered by National Informatics Centre</footer>", ["National Informatics Centre"]),
    ("<script>var x = 'Designed by Hacker Inc';</script><p>Designed by Real Vendor</p>", ["Real Vendor"]),
    (
        "<p>Designed by Alpha Tech</p><p>designed by alpha tech</p><p>Developed by Beta Labs</p>"
        "<p>Website Design by Gamma Co</p><p>Designed by Delta Ltd</p>",
        ["Alpha Tech", "Beta Labs", "Gamma Co"],
    ),
    ("<p>Designed by Elementor Google Drupal</p>", []),
    ("<p>Nothing to see here.</p>", []),
]


@pytest.mark.parametrize(("html", "expected"), FOOTER_CASES)
def test_vendor_credits_footer_samples(html: str, expected: list[str]):
    assert infra.vendor_credits(html) == expected


def test_vendor_credits_clamps_length_and_stops_at_boundaries():
    names = infra.vendor_credits(f"<p>Designed by {'A' * 70}</p>")
    assert names == ["A" * 60]
    assert infra.vendor_credits("<p>Designed by Acme | Home | Contact</p>") == ["Acme"]


def test_campaign_ids_hex_base64_and_plain():
    hex_value = "6368616e6e656c2533446d656c6f303031"  # "channel%3Dmelo001"
    b64_value = base64.urlsafe_b64encode(b"partner%3Dabc%20123").decode()  # "cGFydG5lciUzRGFiYyUyMDEyMw=="
    urls = [
        f"https://www.Spam-Casino.example/landing?ref={hex_value}",
        f"https://spam-casino.example/landing?aff={b64_value}",
        "https://other.example/join?promo=WINTER%2024&utm_campaign=spring",
        "https://other.example/join?unrelated=1",
    ]
    result = infra.campaign_ids(urls)
    assert result == [
        {"host": "spam-casino.example", "param": "ref", "raw": hex_value, "decoded": "channel=melo001"},
        {"host": "spam-casino.example", "param": "aff", "raw": b64_value, "decoded": "partner=abc 123"},
        {"host": "other.example", "param": "promo", "raw": "WINTER%2024", "decoded": "WINTER 24"},
        {"host": "other.example", "param": "utm_campaign", "raw": "spring", "decoded": "spring"},
    ]


def test_campaign_ids_dedupes_by_host_and_decoded_value_and_ignores_non_hex_non_printable():
    hex_value = "6368616e6e656c2533446d656c6f303031"
    urls = [
        f"https://a.example/x?ref={hex_value}",
        "https://a.example/y?channel=channel%3Dmelo001",
        "https://a.example/z?ref=deadbeef",  # hex-shaped but not printable: kept as the plain value
    ]
    result = infra.campaign_ids(urls)
    assert [r["decoded"] for r in result] == ["channel=melo001", "deadbeef"]


def test_shared_groups_keeps_only_keys_on_two_or_more_sites():
    items = [
        ("site-a.gov.in", "UA-123"),
        ("site-b.gov.in", "UA-123"),
        ("site-b.gov.in", "UA-123"),  # duplicate pair does not count as a second site
        ("site-c.gov.in", "ns1.only.example"),
        ("site-a.gov.in", ""),
        ("site-b.gov.in", "   "),
        ("site-c.gov.in", "ns1.shared.example"),
        ("site-a.gov.in", "ns1.shared.example"),
    ]
    assert infra.shared_groups(items) == {
        "UA-123": ["site-a.gov.in", "site-b.gov.in"],
        "ns1.shared.example": ["site-a.gov.in", "site-c.gov.in"],
    }


def test_shared_groups_empty_input():
    assert infra.shared_groups([]) == {}


class _Rdata:
    def __init__(self, *parts: str) -> None:
        self.strings = [p.encode() for p in parts]


class _FakeResolver:
    """Stands in for dns.asyncresolver: answers TXT queries from a table, or raises the given exception."""

    def __init__(self, table: dict[str, list[str] | BaseException]) -> None:
        self.table = table
        self.queries: list[str] = []

    async def resolve(self, name: str, rdtype: str):
        assert rdtype == "TXT"
        self.queries.append(name)
        answer = self.table[name]
        if isinstance(answer, BaseException):
            raise answer
        return [_Rdata(text) for text in answer]


ORIGIN_NAME = "1.2.3.4"
ORIGIN_TXT = "13335 | 104.16.0.0/13 | US | arin | 2010-03-14"
ASN_TXT = "13335 | US | arin | 2010-03-14 | CLOUDFLARENET, US"


def _dns(**kwargs) -> DnsInfo:
    return DnsInfo(name="shop.example.gov.in", **kwargs)


async def test_hosting_resolves_asn_through_cymru_and_caches_for_a_day(monkeypatch):
    calls: list[str] = []

    async def fake_resolve(name: str) -> DnsInfo:
        calls.append(name)
        return _dns(a=["1.2.3.4", "5.6.7.8"], cname=["edge.cdn.example"])

    fake = _FakeResolver(
        {
            "4.3.2.1.origin.asn.cymru.com": [ORIGIN_TXT],
            "AS13335.asn.cymru.com": [ASN_TXT],
        }
    )
    monkeypatch.setattr(infra.dnstools, "resolve", fake_resolve)
    monkeypatch.setattr(infra.dnstools, "_make_resolver", lambda: fake)

    first = await infra.hosting("https://Shop.Example.gov.in/path")
    second = await infra.hosting("shop.example.gov.in")

    assert first.host == "shop.example.gov.in"
    assert first.ips == ["1.2.3.4", "5.6.7.8"]
    assert first.cname == ["edge.cdn.example"]
    assert first.asn == "AS13335"
    assert first.asn_org == "CLOUDFLARENET, US"
    assert first.country == "US"
    assert first.prefix == "104.16.0.0/13"
    assert first.error is None
    assert second == first
    assert calls == ["shop.example.gov.in"]  # second call served from the cache
    assert fake.queries == ["4.3.2.1.origin.asn.cymru.com", "AS13335.asn.cymru.com"]


async def test_hosting_never_raises_and_reports_a_dns_failure(monkeypatch):
    async def fake_resolve(name: str) -> DnsInfo:
        return _dns(error="timeout")

    monkeypatch.setattr(infra.dnstools, "resolve", fake_resolve)
    result = await infra.hosting("gone.example.gov.in")
    assert result.ips == []
    assert result.asn is None
    assert result.error == "dns: timeout"


async def test_hosting_reports_cymru_timeout_and_does_not_cache_the_failure(monkeypatch):
    async def fake_resolve(name: str) -> DnsInfo:
        return _dns(a=["1.2.3.4"])

    fake = _FakeResolver({"4.3.2.1.origin.asn.cymru.com": dns.exception.Timeout()})
    monkeypatch.setattr(infra.dnstools, "resolve", fake_resolve)
    monkeypatch.setattr(infra.dnstools, "_make_resolver", lambda: fake)

    result = await infra.hosting("shop.example.gov.in")
    assert result.error == "asn lookup for 1.2.3.4: timeout"
    assert result.asn is None
    assert result.ips == ["1.2.3.4"]
    # Not cached: the next call asks Cymru again.
    fake.table["4.3.2.1.origin.asn.cymru.com"] = [ORIGIN_TXT]
    fake.table["AS13335.asn.cymru.com"] = [ASN_TXT]
    retried = await infra.hosting("shop.example.gov.in")
    assert retried.error is None
    assert retried.asn == "AS13335"


async def test_hosting_handles_an_unexpected_resolver_exception(monkeypatch):
    async def fake_resolve(name: str) -> DnsInfo:
        return _dns(a=["1.2.3.4"])

    fake = _FakeResolver({"4.3.2.1.origin.asn.cymru.com": RuntimeError("boom")})
    monkeypatch.setattr(infra.dnstools, "resolve", fake_resolve)
    monkeypatch.setattr(infra.dnstools, "_make_resolver", lambda: fake)

    result = await infra.hosting("shop.example.gov.in")
    assert result.error == "asn lookup for 1.2.3.4: RuntimeError: boom"


async def test_hosting_without_a_host_name_returns_an_error():
    result = await infra.hosting("   ")
    assert result.host == ""
    assert result.error == "no host name"

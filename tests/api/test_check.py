"""Citizen link check, offline. DNS, Safe Browsing, the page fetch and the soft-404 probe are all faked."""

from __future__ import annotations

import asyncio

import pytest

from agents.core import Settings
from apps.api.kavach_api import check
from apps.api.kavach_api.check import CheckError, RateLimiter, check_link, lookalike_of, validate_url
from apps.api.kavach_api.store import MemoryStore
from tools.models import FetchResult, Hop, Soft404Result
from tools.safebrowsing import SafeBrowsingResult

PUBLIC_IP = "93.184.216.34"


class Net:
    """Scripted network: a page per host, one Safe Browsing answer, one soft-404 answer."""

    def __init__(self) -> None:
        self.pages: dict[str, FetchResult] = {}
        self.sb = SafeBrowsingResult(checked=True, threats={})
        self.soft404 = False
        self.dns: dict[str, list[str]] = {}
        self.fetched: list[str] = []


@pytest.fixture
def net(monkeypatch) -> Net:
    state = Net()

    async def fake_addresses(host: str) -> list[str]:
        return state.dns.get(host, [PUBLIC_IP])

    async def fake_fetch(url, profile="desktop", **_kwargs):
        state.fetched.append(url)
        host = check.host_of(url)
        page = state.pages.get(host)
        if page is None:
            return FetchResult(url=url, profile=profile, final_url=url, error="ConnectError")
        return page.model_copy(update={"url": url, "profile": profile})

    async def fake_sb(urls):
        return state.sb

    async def fake_soft404(domain, profile="googlebot"):
        return Soft404Result(domain=domain, probe_url=f"https://{domain}/x", status=200 if state.soft404 else 404,
                             is_soft404=state.soft404)

    monkeypatch.setattr(check, "_addresses", fake_addresses)
    monkeypatch.setattr(check.tools_http, "fetch", fake_fetch)
    monkeypatch.setattr(check.safebrowsing, "check_urls", fake_sb)
    monkeypatch.setattr(check.soft404, "check", fake_soft404)
    return state


def page(host: str, html: str, *, title: str = "Home", final_url: str | None = None,
         chain: list[Hop] | None = None) -> FetchResult:
    return FetchResult(
        url=f"https://{host}/", profile="mobile_google", final_url=final_url or f"https://{host}/",
        status=200, html=html, title=title, redirect_chain=chain or [], content_type="text/html",
    )


CLEAN = "<html><head><title>Home</title></head><body>Welcome to the department. Apply for services.</body></html>"
SPAM = ("<html><head><title>Slot Gacor</title></head><body>Slot gacor maxwin hari ini, "
        "situs slot online terpercaya</body></html>")


@pytest.fixture
def store() -> MemoryStore:
    return MemoryStore()


# --- verdicts ----------------------------------------------------------------------------------


async def test_official_clean_site_is_official(net, store) -> None:
    net.pages["incometax.gov.in"] = page("incometax.gov.in", CLEAN)
    result = await check_link("https://incometax.gov.in/", store=store, settings=Settings(_env_file=None))
    assert result["verdict"] == "official"
    assert result["official"] is True
    assert result["on_watchlist"] is False
    assert result["lookalike_of"] is None
    assert result["quick"]["status"] == 200
    assert result["quick"]["spam_terms"] == []
    assert result["safe_browsing"] == {"checked": True, "threats": []}
    assert result["checked_at"].endswith("+00:00")


async def test_watchlist_site_is_compromised_even_with_a_clean_page(net, store) -> None:
    await store.upsert_watchlist("wb.gov.in", still_compromised=True)
    net.pages["wb.gov.in"] = page("wb.gov.in", CLEAN)
    result = await check_link("https://wb.gov.in/", store=store, settings=Settings(_env_file=None))
    assert result["verdict"] == "compromised"
    assert result["on_watchlist"] is True


async def test_cleared_watchlist_entry_does_not_count(net, store) -> None:
    await store.upsert_watchlist("wb.gov.in", still_compromised=False)
    net.pages["wb.gov.in"] = page("wb.gov.in", CLEAN)
    result = await check_link("https://wb.gov.in/", store=store, settings=Settings(_env_file=None))
    assert result["verdict"] == "official"
    assert result["on_watchlist"] is False


async def test_spam_seen_by_phone_visitor_is_compromised(net, store) -> None:
    net.pages["kbpcoes.edu.in"] = page("kbpcoes.edu.in", SPAM)
    net.soft404 = False
    result = await check_link("https://kbpcoes.edu.in/amp/", store=store, settings=Settings(_env_file=None))
    assert result["verdict"] == "compromised"
    assert result["quick"]["spam_terms"]
    assert any("gambling or spam" in r for r in result["reasons"])


async def test_spam_on_a_site_that_answers_every_path_is_unknown_not_hacked(net, store) -> None:
    net.pages["kbpcoes.edu.in"] = page("kbpcoes.edu.in", SPAM)
    net.soft404 = True
    result = await check_link("https://kbpcoes.edu.in/", store=store, settings=Settings(_env_file=None))
    assert result["verdict"] == "unknown"


async def test_off_site_redirect_is_compromised(net, store) -> None:
    hop = Hop(url="https://kbpcoes.edu.in/", status=302, location="https://spam-casino.example.com/", via="http")
    net.pages["kbpcoes.edu.in"] = page(
        "kbpcoes.edu.in", CLEAN, final_url="https://spam-casino.example.com/landing", chain=[hop]
    )
    result = await check_link("https://kbpcoes.edu.in/", store=store, settings=Settings(_env_file=None))
    assert result["verdict"] == "compromised"
    assert result["quick"]["redirect_chain"] == [
        "https://kbpcoes.edu.in/", "https://spam-casino.example.com/landing",
    ]


async def test_google_safe_browsing_threat_is_dangerous(net, store) -> None:
    url = "https://shop-deals.example.com/"
    net.sb = SafeBrowsingResult(checked=True, threats={url: ["MALWARE", "SOCIAL_ENGINEERING"]})
    net.pages["shop-deals.example.com"] = page("shop-deals.example.com", CLEAN)
    result = await check_link(url, store=store, settings=Settings(_env_file=None))
    assert result["verdict"] == "dangerous"
    assert result["safe_browsing"]["threats"] == ["MALWARE", "SOCIAL_ENGINEERING"]


async def test_lookalike_of_an_official_portal(net, store) -> None:
    net.pages["incometax-refund.in"] = page("incometax-refund.in", CLEAN)
    result = await check_link("https://incometax-refund.in/apply", store=store, settings=Settings(_env_file=None))
    assert result["verdict"] == "lookalike"
    assert result["lookalike_of"] == "incometax.gov.in"
    assert result["official"] is False


async def test_fetch_timeout_is_unknown_never_safe(net, store, monkeypatch) -> None:
    async def slow_fetch(url, profile="desktop", **_kwargs):
        await asyncio.sleep(5)
        raise AssertionError("should have been cut off")

    monkeypatch.setattr(check, "QUICK_BUDGET_S", 0.05)
    monkeypatch.setattr(check.tools_http, "fetch", slow_fetch)
    result = await check_link("https://uidai.gov.in/", store=store, settings=Settings(_env_file=None))
    assert result["verdict"] == "unknown"
    assert result["quick"]["error"] == "timed out"
    assert result["quick"]["status"] is None


async def test_fetch_error_reported_as_unknown_for_official_site(net, store) -> None:
    # no page scripted for this host -> the fake returns a connection error
    result = await check_link("https://epfindia.gov.in/", store=store, settings=Settings(_env_file=None))
    assert result["verdict"] == "unknown"
    assert result["quick"]["error"] == "could not load the page"


async def test_unknown_safe_browsing_lookup_blocks_an_official_clean_answer(net, store) -> None:
    net.sb = SafeBrowsingResult(checked=False, error="HTTP 503")
    net.pages["uidai.gov.in"] = page("uidai.gov.in", CLEAN)
    result = await check_link("https://uidai.gov.in/", store=store, settings=Settings(_env_file=None))
    assert result["verdict"] == "unknown"


async def test_no_key_does_not_block_a_clean_answer(net, store) -> None:
    net.sb = SafeBrowsingResult(checked=False, error=None)
    net.pages["uidai.gov.in"] = page("uidai.gov.in", CLEAN)
    result = await check_link("https://uidai.gov.in/", store=store, settings=Settings(_env_file=None))
    assert result["verdict"] == "official"
    assert result["safe_browsing"]["checked"] is False


async def test_ordinary_private_site_with_nothing_found(net, store) -> None:
    net.pages["example-shop.in"] = page("example-shop.in", CLEAN)
    result = await check_link("https://example-shop.in/", store=store, settings=Settings(_env_file=None))
    assert result["verdict"] == "no_known_issues"
    assert result["official"] is False


# --- input and SSRF -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://10.0.0.5/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://localhost:8000/",
        "http://[::1]/",
        "http://intranet/",
        "http://printer.local/",
    ],
)
async def test_private_and_loopback_hosts_are_refused(net, store, url) -> None:
    with pytest.raises(CheckError):
        await check_link(url, store=store, settings=Settings(_env_file=None))


async def test_host_that_resolves_to_a_private_address_is_refused(net, store) -> None:
    net.dns["sneaky.example.in"] = ["10.1.2.3"]
    with pytest.raises(CheckError):
        await check_link("https://sneaky.example.in/", store=store, settings=Settings(_env_file=None))
    assert net.fetched == []  # nothing was requested


async def test_lab_targets_allowed_when_setting_is_on(net, store) -> None:
    net.pages["lab.kavach.test"] = page("lab.kavach.test", CLEAN)
    result = await check_link(
        "http://lab.kavach.test:8088/", store=store, settings=Settings(_env_file=None, allow_lab_targets=True)
    )
    assert result["host"] == "lab.kavach.test"


@pytest.mark.parametrize(
    "raw",
    ["javascript:alert(1)", "data:text/html,hi", "mailto:a@b.gov.in", "ftp://files.gov.in/", "file:///etc/passwd"],
)
def test_non_web_schemes_are_refused(raw) -> None:
    with pytest.raises(CheckError):
        validate_url(raw)


def test_bare_domain_gets_https_and_credentials_are_refused() -> None:
    assert validate_url("incometax.gov.in") == "https://incometax.gov.in"
    with pytest.raises(CheckError):
        validate_url("https://user:pass@incometax.gov.in/")
    with pytest.raises(CheckError):
        validate_url("   ")
    with pytest.raises(CheckError):
        validate_url("https://incometax.gov.in:99999/")
    with pytest.raises(CheckError):
        validate_url("x" * 2100)


# --- look-alike helper ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("incometax-refund.in", "incometax.gov.in"),
        ("incometaxgds.com", "incometax.gov.in"),  # generated name
        ("incomtax.in", "incometax.gov.in"),  # typo
        ("uidai-kyc-update.com", "uidai.gov.in"),  # brand + phishing words
        ("incometax.gov.in", None),  # official itself
        ("random-cafe.in", None),
        ("xyz-education-college.in", None),  # private college: generic word, not a phishing pattern
        ("uidaiforum-ngo.org", None),  # brand inside a longer, unrelated word
    ],
)
def test_lookalike_of(host, expected) -> None:
    officials = ["incometax.gov.in", "uidai.gov.in", "education.gov.in"]
    assert lookalike_of(host, officials) == expected


# --- rate limit ----------------------------------------------------------------------------------


def test_rate_limiter_allows_limit_then_refuses_until_window_passes() -> None:
    now = [0.0]
    limiter = RateLimiter(limit=10, window_s=60, clock=lambda: now[0])
    assert all(limiter.allow("1.2.3.4") for _ in range(10))
    assert limiter.allow("1.2.3.4") is False
    assert limiter.allow("5.6.7.8") is True  # per client
    now[0] = 61.0
    assert limiter.allow("1.2.3.4") is True

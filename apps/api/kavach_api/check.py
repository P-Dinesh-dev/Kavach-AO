"""Citizen link check: is this link an official site that looks hacked, a look-alike, or dangerous?

Passive only: one Google Safe Browsing lookup, and one plain HTTP fetch of the page as a phone visitor
arriving from Google (no browser, no login, no form). Every network step has a budget, so an answer
comes back in well under 15 seconds. A failed or slow step gives "unknown", never "safe".
"""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
import time
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any
from urllib.parse import urlsplit

from rapidfuzz import fuzz

from agents.core import Settings, get_settings
from agents.twin_hunter.candidates import SUFFIX_WORDS, brand_token, candidate_domains, normalise_domain
from tools import diff, safebrowsing, scoring, soft404
from tools import http as tools_http
from tools._util import host_of, registrable_host
from tools.safebrowsing import SafeBrowsingResult

from .store import Store

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address

MAX_URL_LEN = 2048
SAFE_BROWSING_BUDGET_S = 6.0
QUICK_BUDGET_S = 7.0  # whole quick fetch, retries included
QUICK_HTTP_TIMEOUT_S = 6.0
SOFT404_BUDGET_S = 4.0
DNS_BUDGET_S = 4.0
TITLE_MAX = 200
RATE_LIMIT = 10  # checks per client per minute
RATE_WINDOW_S = 60.0

# Major national portals that look-alike domains copy. Watchlist and scanned official domains are added at runtime.
BUILTIN_PORTALS: tuple[str, ...] = (
    "incometax.gov.in",
    "indiapost.gov.in",
    "uidai.gov.in",
    "epfindia.gov.in",
    "passportindia.gov.in",
)

VERDICTS = ("compromised", "lookalike", "dangerous", "official", "unknown", "no_known_issues")

# Words that, next to a brand, make a name look like a scam ("incometax-refund", "uidai-kyc-update").
PHISH_WORDS = frozenset({
    *SUFFIX_WORDS, "update", "login", "service", "services", "pay", "payment", "status", "help", "form",
    "tracking", "registration", "official", "web", "site", "seva", "yojana", "scheme", "claim", "download",
    "app", "check", "bill", "return", "returns",
})
# Generic words that many unrelated organisations use: never matched by fuzzy or whole-word rules.
GENERIC_BRANDS = frozenset({
    "education", "government", "college", "university", "research", "portal", "india", "office",
    "department", "services", "institute", "school", "student", "students", "scholarship",
})

_NON_WEB_SCHEMES = re.compile(r"^(javascript|data|mailto|file|ftp|tel|sms|intent|vbscript|blob):", re.I)
_LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa", ".test")
_THREAT_WORDS = {
    "MALWARE": "malware",
    "SOCIAL_ENGINEERING": "phishing or deceptive pages",
    "UNWANTED_SOFTWARE": "unwanted software",
    "POTENTIALLY_HARMFUL_APPLICATION": "a potentially harmful app",
}


class CheckError(ValueError):
    """Bad input: the message is safe to show to the person who typed the link."""


# --- input and network safety ------------------------------------------------------------------


def validate_url(raw: str) -> str:
    """Return the link with an http(s) scheme. Bare domains get https://. Anything else is refused."""
    text = (raw or "").strip()
    if not text:
        raise CheckError("Enter a link to check.")
    if len(text) > MAX_URL_LEN:
        raise CheckError("That link is too long.")
    if "://" not in text:
        if _NON_WEB_SCHEMES.match(text):
            raise CheckError("Only http and https links can be checked.")
        text = "https://" + text
    scheme = text.split("://", 1)[0].lower()
    if scheme not in ("http", "https"):
        raise CheckError("Only http and https links can be checked.")
    try:
        parts = urlsplit(text)
        _ = parts.port  # raises ValueError for a bad port
    except ValueError as exc:
        raise CheckError("That link is not valid.") from exc
    if parts.username or parts.password:
        raise CheckError("Links with a username or password are not checked.")
    if not parts.hostname:
        raise CheckError("That link has no website name.")
    return text


def _is_private(ip: IPAddress) -> bool:
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified


async def _addresses(host: str) -> list[str]:
    """Resolve a host name. Returns [] when resolution fails or is slow (the fetch will then report it)."""
    try:
        infos = await asyncio.wait_for(asyncio.to_thread(socket.getaddrinfo, host, None), DNS_BUDGET_S)
    except (OSError, TimeoutError, UnicodeError, ValueError):
        return []
    return sorted({str(info[4][0]) for info in infos})


async def ensure_public(host: str, settings: Settings) -> None:
    """Refuse loopback, private, link-local and local-only hosts, unless lab targets are allowed."""
    if settings.allow_lab_targets:
        return
    name = host.lower().rstrip(".")
    refusal = "That address is not a public website, so it cannot be checked."
    if name == "localhost" or name.endswith(_LOCAL_SUFFIXES) or "." not in name:
        raise CheckError(refusal)
    try:
        literal = ipaddress.ip_address(name)
    except ValueError:
        literal = None
    if literal is not None:
        if _is_private(literal):
            raise CheckError(refusal)
        return
    for addr in await _addresses(name):
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if _is_private(ip):
            raise CheckError(refusal)


# --- look-alikes -------------------------------------------------------------------------------


@lru_cache(maxsize=256)
def _candidates(official: str) -> frozenset[str]:
    return frozenset(candidate_domains(official))


async def known_officials(store: Store) -> list[str]:
    """Official domains to compare against: built-in portals, scanned domains and the watchlist.
    One entry per brand, so the look-alike generator runs once per brand."""
    raw: list[str] = list(BUILTIN_PORTALS)
    raw += [str(row.get("domain", "")) for row in await store.list_domains()]
    raw += [str(row.get("domain", "")) for row in await store.list_watchlist()]
    by_brand: dict[str, str] = {}
    for item in raw:
        name = registrable_host(normalise_domain(item))
        if not name or not scoring.is_official(name):
            continue
        try:
            brand = brand_token(name)
        except ValueError:
            continue
        by_brand.setdefault(brand, name)
    return list(by_brand.values())


def lookalike_of(host: str, officials: Iterable[str]) -> str | None:
    """The official domain this non-official host imitates, or None. Heuristic, and deliberately strict so that
    private colleges and companies are not accused: (1) generated typo/suffix/homoglyph names, (2) a close fuzzy
    match to the brand, or (3) the brand as a whole word in the name, with the other words phishing-style
    ("incometax-refund", "uidai-kyc-update"). Generic words such as "education" only match by generated names."""
    name = registrable_host(normalise_domain(host))
    if not name or scoring.is_official(name):
        return None
    label = name.split(".", 1)[0]
    tokens = [t for t in re.split(r"[-_]", label) if t]
    for official in officials:
        try:
            brand = brand_token(official)
        except ValueError:
            continue
        if name in _candidates(official):
            return official
        if brand in GENERIC_BRANDS or len(brand) < 5:
            continue
        if fuzz.ratio(label, brand) >= 85:
            return official
        if brand in tokens and all(t == brand or t.isdigit() or t in PHISH_WORDS for t in tokens):
            return official
    return None


# --- quick checks ------------------------------------------------------------------------------


@dataclass
class QuickResult:
    status: int | None = None
    final_url: str = ""
    redirect_chain: list[str] = field(default_factory=list)
    spam_terms: list[str] = field(default_factory=list)
    title: str = ""
    offsite: bool = False
    error: str | None = None


async def _quick(url: str, origin: str, *, block_private: bool = True) -> QuickResult:
    try:
        res = await asyncio.wait_for(
            tools_http.fetch(
                url, "mobile_google", timeout=QUICK_HTTP_TIMEOUT_S,
                block_private=block_private,
            ), QUICK_BUDGET_S
        )
    except TimeoutError:
        return QuickResult(final_url=url, error="timed out")
    except Exception as exc:  # noqa: BLE001 - the check must answer; keep the type name only
        return QuickResult(final_url=url, error=f"could not load the page ({type(exc).__name__})")
    if res.timed_out:
        return QuickResult(final_url=url, error="timed out")
    if res.blocked_download:
        return QuickResult(final_url=url, error="the link is a file download, not a web page")
    if res.error or res.status is None:
        return QuickResult(final_url=url, error="could not load the page")
    hops = [hop.url for hop in res.redirect_chain]
    chain = [*hops, res.final_url] if hops else []
    text = diff.visible_text(res.html) if res.html else ""
    spam = scoring.page_spam_terms(f"{res.title}\n{text}")
    offsite = any(
        host_of(h) and registrable_host(h) != origin and not scoring.is_official(host_of(h))
        for h in [*hops, res.final_url]
    )
    return QuickResult(
        status=res.status,
        final_url=res.final_url or url,
        redirect_chain=chain,
        spam_terms=spam,
        title=(res.title or "")[:TITLE_MAX],
        offsite=offsite,
    )


async def _safe_browsing(url: str) -> SafeBrowsingResult:
    try:
        return await asyncio.wait_for(safebrowsing.check_urls([url]), SAFE_BROWSING_BUDGET_S)
    except TimeoutError:
        return SafeBrowsingResult(checked=False, error="timed out")
    except Exception as exc:  # noqa: BLE001
        return SafeBrowsingResult(checked=False, error=type(exc).__name__)


async def _soft404(host: str) -> bool | None:
    """True when made-up pages on this host also answer 200 (soft 404). None when the probe failed."""
    try:
        result = await asyncio.wait_for(soft404.check(host), SOFT404_BUDGET_S)
    except Exception:  # noqa: BLE001 - timeout or network error: cannot rule it out
        return None
    return bool(result.is_soft404)


# --- verdict -----------------------------------------------------------------------------------


def _threat_phrase(types: list[str]) -> str:
    words = [_THREAT_WORDS.get(t, t.lower().replace("_", " ")) for t in types]
    return ", ".join(words)


def _decide(
    *,
    official: bool,
    watch: dict[str, Any] | None,
    lookalike: str | None,
    sb: SafeBrowsingResult,
    threats: list[str],
    quick: QuickResult,
    spam_signal: bool,
    soft: bool | None,
) -> tuple[str, list[str]]:
    reasons: list[str] = []
    if quick.spam_terms:
        shown = ", ".join(quick.spam_terms[:5])
        reasons.append(f"Opened like a Google visitor on a phone, the page shows gambling or spam words: {shown}.")
    if quick.offsite:
        reasons.append("Opened like a Google visitor on a phone, the page sends visitors to another website.")
    if threats:
        reasons.append(f"Google Safe Browsing flagged this link for {_threat_phrase(threats)}.")
    if lookalike:
        reasons.append(f"This is not an official government domain. It imitates {lookalike}.")

    if watch is not None:
        reasons.insert(0, "This site is on our watchlist: an earlier scan confirmed a hack that is not cleared yet.")
        return "compromised", reasons
    confirmed = spam_signal and soft is False
    if confirmed:
        reasons.insert(0, "The site appears to be hacked: spam or gambling pages are served to visitors.")
        return "compromised", reasons
    if threats:
        reasons.insert(0, "Do not open this link. Google has flagged it as unsafe.")
        return "dangerous", reasons
    if lookalike:
        reasons.insert(0, "This looks like a fake copy of an official site. Do not enter personal or payment details.")
        return "lookalike", reasons
    if spam_signal:
        reasons.insert(0, "The page shows gambling or spam words, but we could not rule out that the site answers "
                          "made-up pages the same way. Treat it with caution.")
        return "unknown", reasons
    if quick.error:
        reasons.append(f"We could not finish the check ({quick.error}), so we cannot say it is safe. Try again later.")
        return "unknown", reasons
    if sb.error:
        reasons.append("The Google Safe Browsing lookup did not finish, so malware lists were not checked.")
        return "unknown", reasons
    if official:
        reasons.append("This is an official Indian government, NIC, college or university domain.")
        reasons.append("A quick check found no gambling or spam content.")
        return "official", reasons
    reasons.append("A quick check found no known problems. This is not a guarantee that the site is safe.")
    return "no_known_issues", reasons


async def _watch_hit(store: Store, host: str, origin: str) -> dict[str, Any] | None:
    for name in dict.fromkeys([host, origin]):
        row = await store.get_watch(name)
        if row and row.get("still_compromised"):
            return row
    return None


async def check_link(raw_url: str, *, store: Store, settings: Settings | None = None) -> dict[str, Any]:
    """Run the citizen check. Raises CheckError for input that cannot be checked; never raises for network trouble."""
    s = settings if settings is not None else get_settings()
    url = validate_url(raw_url)
    host = host_of(url)
    await ensure_public(host, s)
    origin = registrable_host(host)
    official = scoring.is_official(host)

    officials = await known_officials(store) if not official else []
    watch = await _watch_hit(store, host, origin)
    lookalike = None if official else lookalike_of(host, officials)
    sb, quick = await asyncio.gather(_safe_browsing(url), _quick(url, origin, block_private=not s.allow_lab_targets))
    spam_signal = quick.error is None and bool(quick.spam_terms or quick.offsite)
    soft = await _soft404(host) if spam_signal else None
    threats = sorted({t for types in sb.threats.values() for t in types})

    verdict, reasons = _decide(
        official=official, watch=watch, lookalike=lookalike, sb=sb, threats=threats,
        quick=quick, spam_signal=spam_signal, soft=soft,
    )
    return {
        "url": url,
        "host": host,
        "verdict": verdict,
        "reasons": reasons,
        "official": official,
        "on_watchlist": watch is not None,
        "lookalike_of": lookalike,
        "safe_browsing": {"checked": sb.checked, "threats": threats},
        "quick": {
            "status": quick.status,
            "final_url": quick.final_url,
            "redirect_chain": quick.redirect_chain,
            "spam_terms": quick.spam_terms,
            "title": quick.title,
            "error": quick.error,
        },
        "checked_at": datetime.now(UTC).isoformat(),
    }


# --- rate limit --------------------------------------------------------------------------------


class RateLimiter:
    """In-memory sliding window, per key (client IP or chat id). One process only, which is fine for this API."""

    def __init__(
        self,
        limit: int = RATE_LIMIT,
        window_s: float = RATE_WINDOW_S,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.limit = limit
        self.window_s = window_s
        self._clock = clock or time.monotonic
        self._hits: dict[str, deque[float]] = {}

    def allow(self, key: str) -> bool:
        now = self._clock()
        if len(self._hits) > 10_000:  # keep memory bounded
            self._hits = {k: q for k, q in self._hits.items() if q and now - q[-1] < self.window_s}
        hits = self._hits.setdefault(key, deque())
        while hits and now - hits[0] >= self.window_s:
            hits.popleft()
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        return True

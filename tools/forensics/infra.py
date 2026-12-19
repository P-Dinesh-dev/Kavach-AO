"""Infrastructure and campaign fingerprints for Pathfinder.

Passive only: DNS queries (A/CNAME via tools.dns, ASN via Team Cymru's free DNS service) and pure parsing of
page HTML and redirect URLs that we were already given. No HTTP probing, no guessed paths.
"""

from __future__ import annotations

import asyncio
import base64
import html as html_lib
import ipaddress
import logging
import re
from collections.abc import Iterable
from typing import Literal
from urllib.parse import unquote_plus, urlsplit

import dns.exception
import dns.resolver
from pydantic import BaseModel, Field, ValidationError

from tools import dns as dnstools
from tools._util import cache_file, cache_read, cache_write, host_of

log = logging.getLogger("kavach.forensics.infra")

CYMRU_TIMEOUT_S = 5.0  # per TXT query
CACHE_MAX_AGE_S = 86400  # one day
CYMRU_ORIGIN_SUFFIX = "origin.asn.cymru.com"
CYMRU_ASN_SUFFIX = "asn.cymru.com"


class Hosting(BaseModel):
    host: str
    ips: list[str] = Field(default_factory=list)
    cname: list[str] = Field(default_factory=list)
    asn: str | None = None  # "AS13335"
    asn_org: str | None = None  # "CLOUDFLARENET, US"
    country: str | None = None  # two-letter code from Cymru
    prefix: str | None = None  # announced prefix of the first IPv4, "104.16.0.0/13"
    error: str | None = None


class HostRole(BaseModel):
    host: str
    role: Literal["main", "www", "service_panel", "staging", "legacy", "app", "other"]
    reason: str


# ---------------------------------------------------------------------------
# Hosting: DNS + Team Cymru ASN lookup (async, cached, never raises)
# ---------------------------------------------------------------------------


def _is_ipv4(value: str) -> bool:
    try:
        ipaddress.IPv4Address(value)
    except ValueError:
        return False
    return True


def _reverse_ipv4(ip: str) -> str:
    return ".".join(reversed(ip.split(".")))


def _fields(text: str) -> list[str]:
    """Split a Cymru "a | b | c" TXT string into stripped fields."""
    return [part.strip() for part in text.split("|")]


def _txt_part(part: object) -> str:
    return part.decode("utf-8", "replace") if isinstance(part, bytes) else str(part)


async def _cymru_txt(name: str) -> tuple[str | None, str | None]:
    """First TXT string for `name`: (text, error). Never raises."""
    try:
        resolver = dnstools._make_resolver()
        answer = await asyncio.wait_for(resolver.resolve(name, "TXT"), CYMRU_TIMEOUT_S)
        rows = ["".join(_txt_part(p) for p in rdata.strings) for rdata in answer]
    except dns.resolver.NXDOMAIN, dns.resolver.NoAnswer:
        return None, "no record"
    except TimeoutError, dns.exception.Timeout:
        return None, "timeout"
    except Exception as exc:  # noqa: BLE001 - a lookup must never raise into the agent
        return None, f"{type(exc).__name__}: {exc}"
    return (rows[0] if rows else None), None


async def _lookup(name: str) -> Hosting:
    info = await dnstools.resolve(name)
    ipv4 = [ip for ip in info.a if _is_ipv4(ip)]
    result = Hosting(host=name, ips=ipv4, cname=list(info.cname))
    if not ipv4:
        result.error = f"dns: {info.error}" if info.error else "no IPv4 address"
        return result

    ip = ipv4[0]
    origin, err = await _cymru_txt(f"{_reverse_ipv4(ip)}.{CYMRU_ORIGIN_SUFFIX}")
    if err is not None or origin is None:
        result.error = f"asn lookup for {ip}: {err or 'empty answer'}"
        return result
    fields = _fields(origin)
    asn = fields[0].split()[0] if fields and fields[0] else ""
    if not asn.isdigit():
        result.error = f"unparseable Cymru origin record for {ip}"
        return result
    result.asn = f"AS{asn}"
    result.prefix = (fields[1] or None) if len(fields) > 1 else None
    result.country = (fields[2] or None) if len(fields) > 2 else None

    detail, err = await _cymru_txt(f"AS{asn}.{CYMRU_ASN_SUFFIX}")
    if err is not None or detail is None:
        result.error = f"asn name lookup for AS{asn}: {err or 'empty answer'}"
        return result
    dfields = _fields(detail)
    result.asn_org = (dfields[4] or None) if len(dfields) > 4 else None
    if result.country is None and len(dfields) > 1:
        result.country = dfields[1] or None
    return result


async def hosting(host: str) -> Hosting:
    """A/CNAME records and the ASN of the first IPv4 address. Cached per host for one day.

    Failures come back in `error` (never raised). Failed lookups are not cached, so a transient
    DNS timeout does not stick for a day.
    """
    name = host_of(host)
    if not name:
        return Hosting(host=(host or "").strip(), error="no host name")
    try:
        path = cache_file("hosting", name)
        cached = cache_read(path, CACHE_MAX_AGE_S)
    except OSError:
        path, cached = None, None
    if isinstance(cached, dict):
        try:
            return Hosting.model_validate(cached)
        except ValidationError:
            pass
    try:
        result = await _lookup(name)
    except Exception as exc:  # noqa: BLE001 - never raise
        log.warning("hosting lookup failed for %s: %s", name, exc)
        return Hosting(host=name, error=f"{type(exc).__name__}: {exc}")
    if path is not None and result.error is None:
        cache_write(path, result.model_dump())
    return result


# ---------------------------------------------------------------------------
# Pure helpers (offline-testable)
# ---------------------------------------------------------------------------

_SERVICE_LABELS = frozenset(
    {"webmail", "cpanel", "whm", "webdisk", "cpcalendars", "cpcontacts", "mail", "autodiscover", "plesk"}
)
_STAGING_TOKENS = frozenset(
    {"staging", "stage", "stg", "test", "dev", "uat", "beta", "demo", "sandbox", "preprod", "temp"}
)
_LEGACY_TOKENS = frozenset({"old", "legacy", "archive", "v1", "v2", "previous", "backup", "bak"})
_APP_TOKENS = frozenset(
    {"lms", "moodle", "erp", "exam", "exams", "portal", "app", "gis", "results", "admission", "admissions"}
)
_TOKEN_SPLIT = re.compile(r"[-.]")


def host_role(host: str, site: str) -> HostRole:
    """Classify a host relative to the site's registrable domain. Pure, decided from the name alone."""
    h = host_of(host)
    s = host_of(site)
    if s.startswith("www."):
        s = s[4:]
    if not h:
        return HostRole(host="", role="other", reason="No host name was given.")
    if h == s:
        return HostRole(host=h, role="main", reason="The bare registrable domain, the main public site.")
    if h == "www." + s:
        return HostRole(host=h, role="www", reason="The www alias of the main site.")

    # Labels in front of the site domain; the site's own labels are never judged (so "lms.test-state.gov.in"
    # is not "staging" just because the state domain contains "test").
    prefix = h[: -(len(s) + 1)] if s and h.endswith("." + s) else h
    labels = [label for label in prefix.split(".") if label]
    first = labels[0] if labels else ""
    tokens = [t for t in _TOKEN_SPLIT.split(prefix) if t]

    if first in _SERVICE_LABELS:
        return HostRole(
            host=h,
            role="service_panel",
            reason=f"'{first}' is a hosting control panel or mail host, not the public site.",
        )
    for token in tokens:
        if token in _STAGING_TOKENS:
            return HostRole(
                host=h, role="staging", reason=f"'{token}' in the name marks a test or staging copy."
            )
    for token in tokens:
        if token in _LEGACY_TOKENS:
            return HostRole(
                host=h, role="legacy", reason=f"'{token}' in the name marks an old or archived copy."
            )
    for token in tokens:
        if token in _APP_TOKENS:
            return HostRole(host=h, role="app", reason=f"'{token}' in the name marks a separate application.")
    return HostRole(host=h, role="other", reason="Nothing in the name shows a known role.")


_BLOCK_TAG = re.compile(
    r"<\s*/?\s*(?:br|p|div|li|ul|ol|tr|td|th|h[1-6]|footer|header|section|article|nav|table)\b[^>]*>", re.I
)
_SCRIPT_STYLE = re.compile(r"<(script|style)\b.*?</\1\s*>", re.I | re.S)
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_ANY_TAG = re.compile(r"<[^>]+>")
_VERBS = r"(?:designed|developed|maintained|created|built|hosted|design|develop|maintain)"
# "Designed by", "Developed & Maintained by", "Powered by", "Website design:", "Web design & development by"
_CREDIT_PREFIX = re.compile(
    rf"(?:\b{_VERBS}(?:\s*(?:&|and|,)\s*{_VERBS})*\s+by\b"
    r"|\bpowered\s+by\b"
    r"|\bweb(?:site)?\s+(?:design(?:ing)?(?:\s*(?:&|and)\s*development)?|development|maintenance)\s*(?::|\bby\b))"
    r"\s*"
    # Name: lazy, stops at a delimiter, a copyright line, or a year. "Pvt." and "Ltd." do not end it.
    r"(?P<name>[A-Za-z0-9&'.\-][^|•·\n<>\[\]()©;,:]{0,79}?)"
    r"(?=\s*(?:[|•·\n;,:©(<\[]|\Z)"
    r"|(?<!pvt)(?<!ltd)(?<!inc)(?<!corp)(?<!co)\.(?=\s|\Z)"
    r"|\s+(?:all\s+rights|copyright|best\s+viewed|last\s+updated|powered\s+by|designed\s+by)\b"
    r"|\s+\d{4}\b)",
    re.I,
)
_IGNORED_VENDORS = re.compile(r"\b(?:wordpress|joomla|drupal|woocommerce|elementor|google)\b", re.I)
_CREDIT_MAX = 60
_CREDIT_MAX_COUNT = 3


def _strip_html(html: str) -> str:
    text = _COMMENT.sub(" ", html)
    text = _SCRIPT_STYLE.sub(" ", text)
    text = _BLOCK_TAG.sub("\n", text)
    text = _ANY_TAG.sub(" ", text)
    return html_lib.unescape(text)


def _clean_credit(raw: str) -> str | None:
    name = re.sub(r"\s+", " ", raw).strip(" .-–—_*\"'`")
    name = name[:_CREDIT_MAX].rstrip(" .,-–—_*")
    if not re.search(r"[A-Za-z]", name) or _IGNORED_VENDORS.search(name):
        return None
    return name


def vendor_credits(html: str) -> list[str]:
    """Developer/vendor credits found in page text ("Designed by XYZ Infotech"). At most 3, deduped."""
    if not html:
        return []
    text = _strip_html(html)
    seen: set[str] = set()
    names: list[str] = []
    for match in _CREDIT_PREFIX.finditer(text):
        name = _clean_credit(match.group("name"))
        if name is None or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        names.append(name)
        if len(names) == _CREDIT_MAX_COUNT:
            break
    return names


_CAMPAIGN_PARAMS = frozenset(
    {"referrer", "ref", "aff", "affiliate", "channel", "code", "invite", "promo", "c", "utm_campaign", "from"}
)
_HEX_VALUE = re.compile(r"^(?:[0-9a-fA-F]{2}){4,}$")
_BASE64_VALUE = re.compile(r"^[A-Za-z0-9_\-]{8,}={0,2}$")


def _printable(text: str) -> bool:
    return bool(text) and all(32 <= ord(ch) < 127 for ch in text)


def _decode_campaign_value(raw: str) -> str:
    """Hex, then url-safe base64 (only when it yields printable ASCII), else the plain value. Then url-decoded."""
    if _HEX_VALUE.match(raw):
        try:
            text = bytes.fromhex(raw).decode("ascii")
        except ValueError:
            text = ""
        if _printable(text):
            return unquote_plus(text)
    if _BASE64_VALUE.match(raw):
        body = raw.rstrip("=")
        if len(body) % 4 != 1:
            padded = body + "=" * (-len(body) % 4)
            try:
                text = base64.urlsafe_b64decode(padded).decode("ascii")
            except ValueError, UnicodeDecodeError:
                text = ""
            if _printable(text):
                return unquote_plus(text)
    return unquote_plus(raw)


def campaign_ids(urls: list[str]) -> list[dict[str, str]]:
    """Affiliate/campaign identifiers carried in destination URLs' query strings. Deduped by (host, decoded)."""
    found: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for url in urls:
        parts = urlsplit((url or "").strip())
        host = host_of(url)
        if host.startswith("www."):
            host = host[4:]
        if not host:
            continue
        for part in parts.query.split("&"):
            if not part:
                continue
            name, _, raw = part.partition("=")
            if not raw or unquote_plus(name).lower() not in _CAMPAIGN_PARAMS:
                continue
            decoded = _decode_campaign_value(raw)
            if not decoded or (host, decoded) in seen:
                continue
            seen.add((host, decoded))
            found.append({"host": host, "param": unquote_plus(name), "raw": raw, "decoded": decoded})
    return found


def shared_groups(items: Iterable[tuple[str, str]]) -> dict[str, list[str]]:
    """Keys (e.g. a tracking ID or nameserver) that appear on 2+ distinct sites, mapped to the sorted sites."""
    sites_by_key: dict[str, set[str]] = {}
    for site, key in items:
        clean_key = (key or "").strip()
        clean_site = (site or "").strip()
        if not clean_key or not clean_site:
            continue
        sites_by_key.setdefault(clean_key, set()).add(clean_site)
    return {key: sorted(sites) for key, sites in sorted(sites_by_key.items()) if len(sites) >= 2}

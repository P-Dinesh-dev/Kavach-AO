"""Passive HTTP fetch: manual redirect tracking, binary refusal, TLS fallback, per-domain throttle.

Never executes JavaScript. Meta-refresh and simple JS redirects are recorded as hops
(via="meta" / via="js") but never fetched. Network problems are returned in `error`,
never raised.
"""

from __future__ import annotations

import asyncio
import logging
import re
import ssl
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from agents.core import get_settings
from tools._util import registrable_host
from tools.models import FetchResult, Hop, Profile

log = logging.getLogger("kavach.tools.http")

MAX_BODY_BYTES = 3 * 1024 * 1024
MAX_REDIRECTS = 10
MAX_RETRIES = 2
RETRY_BACKOFF_S = 1.0

_ACCEPT = "text/html,application/xhtml+xml,application/xml;q=0.9,text/plain;q=0.8,*/*;q=0.5"
_LANG = "en-IN,en;q=0.9"

PROFILES: dict[Profile, dict] = {
    "googlebot": {
        "User-Agent": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
        "Accept": _ACCEPT,
        "Accept-Language": _LANG,
    },
    "mobile_google": {
        "User-Agent": (
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/140.0.0.0 Mobile Safari/537.36"
        ),
        "Referer": "https://www.google.com/",
        "Accept": _ACCEPT,
        "Accept-Language": _LANG,
    },
    "desktop": {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/140.0.0.0 Safari/537.36"
        ),
        "Accept": _ACCEPT,
        "Accept-Language": _LANG,
    },
}

BINARY_SUFFIXES = (
    ".apk", ".apks", ".xapk", ".aab", ".exe", ".msi", ".zip", ".rar", ".7z", ".gz", ".tgz", ".tar",
    ".dmg", ".iso", ".bin", ".pdf", ".jar", ".deb", ".rpm",
)  # fmt: skip
BINARY_CTYPE_MARKERS = (
    "android.package-archive", "vnd.android", "octet-stream", "zip", "x-rar", "x-7z", "gzip", "x-tar",
    "x-msdownload", "x-msi", "x-dosexec", "x-executable", "x-apple-diskimage", "pdf", "java-archive",
)  # fmt: skip

_META_URL = re.compile(r"""url\s*=\s*['"]?([^'"\s>]+)""", re.I)
_JS_ASSIGN = re.compile(r"""\b(?:window\.|document\.)?location(?:\.href)?\s*=(?!=)\s*['"]([^'"\s]+)['"]""")
_JS_REPLACE = re.compile(r"""\blocation\.replace\(\s*['"]([^'"\s]+)['"]\s*\)""")
_CHARSET = re.compile(r"charset=([\w.\-]+)")
_MAX_JS_HOPS = 3


class DomainThrottle:
    """Polite spacing of requests, at two levels:

    - the same server (exact host, "www." ignored) waits the full `min_interval_s` between requests;
    - one organisation (registrable host, e.g. every *.a large university's domain) waits a quarter of that.

    Before Dec 2026 every subdomain and inner page of an organisation shared one 2 s slot, which capped
    Locksmith at ~30 requests a minute and left most of a big university's pages unchecked. Different
    servers of one organisation may now be read in parallel, still never faster than 2 requests a second
    for the whole organisation. Slots are reserved synchronously, so concurrent callers queue in order.
    """

    ORG_SHARE = 0.25

    def __init__(self, min_interval_s: float | None = None) -> None:
        self._fixed = min_interval_s
        self._next_host: dict[str, float] = {}
        self._next_org: dict[str, float] = {}

    def interval(self) -> float:
        if self._fixed is not None:
            return self._fixed
        return get_settings().per_domain_min_interval_s

    async def wait(self, url: str) -> float:
        """Reserve the next slot for this server and organisation, and sleep until it. Returns seconds slept."""
        host = (urlsplit(url).hostname or url).lower().removeprefix("www.")
        org = registrable_host(url) or host
        gap = self.interval()
        now = time.monotonic()
        start = max(now, self._next_host.get(host, 0.0), self._next_org.get(org, 0.0))
        self._next_host[host] = start + gap
        self._next_org[org] = start + gap * self.ORG_SHARE
        delay = start - now
        if delay > 0:
            await asyncio.sleep(delay)
            return delay
        return 0.0


_THROTTLE = DomainThrottle()
_clients: dict[tuple[str, bool, int], httpx.AsyncClient] = {}


@dataclass
class _Resp:
    status: int | None = None
    headers: dict[str, str] = field(default_factory=dict)
    ctype: str = ""
    location: str | None = None
    body: bytes = b""
    blocked: bool = False
    error: str | None = None
    timed_out: bool = False
    tls_error: bool = False
    conn_error: bool = False
    tls_invalid: bool = False


def _client(profile: Profile, verify: bool) -> httpx.AsyncClient:
    """One shared AsyncClient per (profile, verify) and event loop."""
    key = (profile, verify, id(asyncio.get_running_loop()))
    client = _clients.get(key)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(
            headers=PROFILES[profile],
            follow_redirects=False,
            verify=verify,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
        _clients[key] = client
    return client


async def aclose_clients() -> None:
    """Close every pooled client (call at process shutdown)."""
    for client in list(_clients.values()):
        if not client.is_closed:
            await client.aclose()
    _clients.clear()


def _is_binary_url(url: str) -> bool:
    return urlsplit(url).path.lower().endswith(BINARY_SUFFIXES)


def _is_binary_ctype(ctype: str) -> bool:
    return any(marker in ctype for marker in BINARY_CTYPE_MARKERS)


def _is_text_ctype(ctype: str) -> bool:
    return not ctype or "html" in ctype or "xml" in ctype or "text/" in ctype


def _is_tls_error(exc: BaseException) -> bool:
    cur: BaseException | None = exc
    for _ in range(5):
        if cur is None:
            break
        if isinstance(cur, ssl.SSLError):
            return True
        cur = cur.__cause__ or cur.__context__
    msg = str(exc).lower()
    return "ssl" in msg or "certificate" in msg


def _decode(body: bytes, ctype: str) -> str:
    m = _CHARSET.search(ctype)
    encodings = ([m.group(1)] if m else []) + ["utf-8"]
    for enc in encodings:
        try:
            return body.decode(enc, errors="replace")
        except LookupError:
            continue
    return body.decode("utf-8", errors="replace")


def _title(html: str) -> str:
    if not html:
        return ""
    node = HTMLParser(html).css_first("title")
    return node.text(strip=True) if node else ""


def _client_side_hops(base: str, html: str) -> list[Hop]:
    """Meta-refresh and simple JS redirects. Recorded only, never followed."""
    if not html:
        return []
    hops: list[Hop] = []
    for node in HTMLParser(html).css("meta"):
        attrs = node.attributes
        if (attrs.get("http-equiv") or "").strip().lower() != "refresh":
            continue
        m = _META_URL.search(attrs.get("content") or "")
        if m:
            hops.append(Hop(url=base, location=urljoin(base, m.group(1)), via="meta"))
        break
    seen: set[str] = set()
    for pattern in (_JS_ASSIGN, _JS_REPLACE):
        for m in pattern.finditer(html):
            target = m.group(1)
            if target.startswith(("javascript:", "data:", "#")):
                continue
            absolute = urljoin(base, target)
            if absolute in seen:
                continue
            seen.add(absolute)
            hops.append(Hop(url=base, location=absolute, via="js"))
            if len(seen) >= _MAX_JS_HOPS:
                return hops
    return hops


async def _once(profile: Profile, url: str, timeout: float, verify: bool) -> _Resp:  # noqa: ASYNC109
    try:
        async with _client(profile, verify).stream("GET", url, timeout=timeout) as r:
            headers = {k.lower(): v for k, v in r.headers.items()}
            ctype = headers.get("content-type", "").lower()
            resp = _Resp(status=r.status_code, headers=headers, ctype=ctype, location=headers.get("location"))
            if _is_binary_ctype(ctype):
                resp.blocked = True  # refuse before reading the body
                return resp
            if 300 <= r.status_code < 400 or not _is_text_ctype(ctype):
                return resp
            buf = bytearray()
            async for chunk in r.aiter_bytes():
                buf.extend(chunk)
                if len(buf) >= MAX_BODY_BYTES:
                    del buf[MAX_BODY_BYTES:]
                    break
            resp.body = bytes(buf)
            return resp
    except httpx.TimeoutException:
        return _Resp(error="timeout", timed_out=True)
    except httpx.HTTPError as exc:
        if _is_tls_error(exc):
            return _Resp(error=f"TLS error: {exc}", tls_error=True)
        return _Resp(error=f"{type(exc).__name__}: {exc}", conn_error=True)


async def _request(profile: Profile, url: str, timeout: float) -> _Resp:  # noqa: ASYNC109
    """One logical request: throttled, one insecure retry on TLS errors, retries on 5xx/connection errors."""
    verify = True
    tls_invalid = False
    retries = 0
    while True:
        await _THROTTLE.wait(url)
        resp = await _once(profile, url, timeout, verify)
        if resp.tls_error and verify:
            verify = False
            tls_invalid = True
            log.info("TLS verification failed for %s; retrying once without verification", url)
            continue
        retryable = resp.conn_error or (resp.status is not None and resp.status >= 500)
        if retryable and retries < MAX_RETRIES:
            await asyncio.sleep(RETRY_BACKOFF_S * (2**retries))
            retries += 1
            continue
        resp.tls_invalid = tls_invalid
        return resp


async def _resolves_private(url: str) -> bool:
    """True if the URL's host is, or resolves to, a non-public address. Unresolvable hosts are not
    private (the request itself will then fail normally)."""
    import asyncio
    import ipaddress
    import socket
    from urllib.parse import urlsplit

    host = (urlsplit(url).hostname or "").strip("[]")
    if not host:
        return True
    if host == "localhost" or host.endswith(".localhost"):
        return True

    def bad(addr: str) -> bool:
        ip = ipaddress.ip_address(addr.split("%")[0])
        return not ip.is_global or ip.is_multicast

    try:
        return bad(host)
    except ValueError:
        pass
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return False
    return any(bad(str(info[4][0])) for info in infos)


async def fetch(
    url: str,
    profile: Profile = "desktop",
    *,
    follow: bool = True,
    timeout: float | None = None,  # noqa: ASYNC109
    block_private: bool | None = None,
) -> FetchResult:
    """Fetch one URL as a crawler profile. Records every redirect hop in `redirect_chain`.

    Every hop, including the first, whose host is or resolves to a loopback/private/link-local/reserved address
    is refused, so neither a scan target nor a redirect can steer Kavach into its own network (SSRF). This is on
    by default and off only in lab mode (ALLOW_LAB_TARGETS, for the local cloaking test site) or when a caller
    passes block_private=False explicitly."""
    if block_private is None:
        block_private = not get_settings().allow_lab_targets
    timeout = timeout or get_settings().http_timeout_s
    started = time.monotonic()
    result = FetchResult(url=url, profile=profile, final_url=url)
    chain: list[Hop] = []
    tls_invalid = False
    try:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            result.final_url = current
            if _is_binary_url(current):
                result.blocked_download = True
                break
            if block_private and await _resolves_private(current):
                result.error = "blocked: address is private or reserved"
                break
            resp = await _request(profile, current, timeout)
            tls_invalid = tls_invalid or resp.tls_invalid
            if resp.error:
                result.error = resp.error
                result.timed_out = resp.timed_out
                break
            result.status = resp.status
            result.headers = resp.headers
            result.content_type = resp.ctype
            if resp.blocked:
                result.blocked_download = True
                break
            if resp.status is not None and 300 <= resp.status < 400 and resp.location:
                target = urljoin(current, resp.location)
                chain.append(Hop(url=current, status=resp.status, location=target, via="http"))
                if not follow:
                    break
                current = target
                continue
            if resp.body:
                result.html = _decode(resp.body, resp.ctype)
                result.title = _title(result.html)
                chain.extend(_client_side_hops(current, result.html))
            break
        else:
            result.error = f"too many redirects (over {MAX_REDIRECTS})"
    except Exception as exc:  # network code must never crash a caller
        log.warning("fetch failed for %s: %s", url, exc)
        result.error = f"{type(exc).__name__}: {exc}"
    if tls_invalid:
        result.headers["x-kavach-tls"] = "invalid"
    result.redirect_chain = chain
    result.elapsed_ms = int((time.monotonic() - started) * 1000)
    return result


async def fetch_all_profiles(url: str) -> dict[Profile, FetchResult]:
    """Fetch the URL as googlebot, mobile_google and desktop (throttled per host)."""
    profiles: list[Profile] = ["googlebot", "mobile_google", "desktop"]
    results = await asyncio.gather(*(fetch(url, p) for p in profiles))
    return dict(zip(profiles, results, strict=True))


# Pages that refuse a fake Googlebot: a 403/429, or a WAF challenge such as Cloudflare's "Just a moment...".
_BLOCK_STATUS = frozenset({401, 403, 406, 429, 503})
_BLOCK_TITLE = re.compile(r"just a moment|attention required|access denied|forbidden|request blocked|not acceptable",
                          re.IGNORECASE)


def crawler_blocked(r: FetchResult) -> bool:
    """True when the site refused this visitor type instead of serving the page."""
    if r.status in _BLOCK_STATUS:
        return True
    return bool(r.title) and bool(_BLOCK_TITLE.search(r.title)) and len(r.html or "") < 30_000


async def fetch_seen(url: str, *, timeout: float | None = None) -> FetchResult:  # noqa: ASYNC109
    """The page as Google sees it; when the site blocks fake Googlebots (svpec.edu.in, Dec 2026), the page
    a phone visitor from Google sees instead. Planted text is the same for both. `profile` says which."""
    r = await fetch(url, "googlebot", timeout=timeout)
    if not crawler_blocked(r):
        return r
    alt = await fetch(url, "mobile_google", timeout=timeout)
    return alt if alt.ok and not crawler_blocked(alt) else r

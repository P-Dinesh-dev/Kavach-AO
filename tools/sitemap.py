"""Sweep a domain's robots.txt and sitemaps as Googlebot. Injected spam often adds its own sitemap URLs."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from tools._util import host_of
from tools.http import fetch
from tools.models import Profile, Score, SweepResult
from tools.scoring import URL_SUSPICIOUS_MIN, is_official, url_score

MAX_SITEMAP_FETCHES = 20
MAX_ROBOTS_CHARS = 200_000
_ROBOTS_SITEMAP = re.compile(r"^\s*sitemap\s*:\s*(\S+)", re.IGNORECASE | re.MULTILINE)


def robots_sitemaps(robots_txt: str) -> list[str]:
    return list(dict.fromkeys(m.group(1).strip() for m in _ROBOTS_SITEMAP.finditer(robots_txt or "")))


def parse_sitemap(xml: str) -> tuple[str, list[str]]:
    """("index", child sitemap URLs) or ("urls", page URLs) from a sitemap document."""
    tree = HTMLParser(xml)
    if tree.css_first("sitemapindex") is not None:
        locs = [n.text(strip=True) for n in tree.css("sitemap loc")]
        return "index", [loc for loc in locs if loc]
    locs = [n.text(strip=True) for n in tree.css("url loc")]
    return "urls", [loc for loc in locs if loc]


async def sweep(domain: str, max_urls: int = 500) -> SweepResult:
    host = host_of(domain) or domain.strip().lower()
    root = f"https://{host}"
    result = SweepResult(domain=host)
    errors: list[str] = []

    robots = await fetch(f"{root}/robots.txt", "googlebot")
    if robots.error:
        errors.append(f"robots.txt: {robots.error}")
    if robots.status == 200 and robots.html:
        result.robots_txt = robots.html[:MAX_ROBOTS_CHARS]

    queue = robots_sitemaps(result.robots_txt) or [f"{root}/sitemap.xml"]
    seen: set[str] = set()
    fetched = 0
    urls: list[str] = []
    while queue and len(urls) < max_urls and fetched < MAX_SITEMAP_FETCHES:
        sitemap_url = queue.pop(0)
        if sitemap_url in seen:
            continue
        seen.add(sitemap_url)
        fetched += 1
        page = await fetch(sitemap_url, "googlebot")
        if page.error:
            errors.append(f"{sitemap_url}: {page.error}")
            continue
        if page.status != 200 or not page.html:
            continue
        kind, locs = parse_sitemap(page.html)
        if locs:
            result.sitemaps.append(sitemap_url)
        if kind == "index":
            queue.extend(loc for loc in locs if loc not in seen)
            continue
        for loc in locs:
            if len(urls) >= max_urls:
                break
            if loc not in urls:
                urls.append(loc)

    result.urls = urls
    result.suspicious_urls = [u for u in urls if url_score(u).score >= URL_SUSPICIOUS_MIN]
    if not urls and errors:
        result.error = "; ".join(errors[:3])
    return result


# --- Sweeper support: one site's own robots.txt and sitemaps, with caps -------------------

MAX_NESTED_SITEMAPS = 5  # sitemap files fetched per site (attempts, including the usual defaults)
MAX_SITE_URLS = 5000  # page URLs kept per site
DEFAULT_SITEMAP_PATHS = ("/sitemap.xml", "/sitemap_index.xml")


@dataclass
class SiteRead:
    """What a site's own robots.txt and sitemaps list. Page URLs are listed here, never fetched."""

    host: str
    urls: list[str] = field(default_factory=list)  # page URLs in the site's own sitemaps
    sitemaps: list[str] = field(default_factory=list)  # sitemap files that were read
    suspicious_sitemaps: list[str] = field(default_factory=list)  # spam-looking sitemap names, not fetched
    reachable: bool = False  # at least one request got an answer
    capped: bool = False  # a sitemap or URL cap stopped the read early
    errors: list[str] = field(default_factory=list)


def path_score(url: str) -> Score:
    """Suspicion of a URL's path alone. Host names are not judged here."""
    return url_score(urlsplit(url).path or "/")


def in_site_scope(url: str, host: str) -> bool:
    """True when the URL is on the swept official host or one of its official subdomains."""
    try:
        parts = urlsplit(url)
        name = (parts.hostname or "").lower().removeprefix("www.")
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not name:
        return False
    return (name == host or name.endswith("." + host)) and is_official(name)


async def read_site(
    domain: str,
    *,
    max_sitemaps: int = MAX_NESTED_SITEMAPS,
    max_urls: int = MAX_SITE_URLS,
    profile: Profile = "desktop",
) -> SiteRead:
    """Read robots.txt, the usual sitemaps and any nested sitemap index.

    Only the site's own robots.txt and sitemap files are fetched. A sitemap whose name looks like
    gambling spam is listed in `suspicious_sitemaps` and not requested. Sitemaps and URLs on other
    hosts are ignored.
    """
    host = (host_of(domain) or domain.strip().lower()).removeprefix("www.")
    root = f"https://{host}"
    out = SiteRead(host=host)

    robots = await fetch(f"{root}/robots.txt", profile)
    if robots.error:
        out.errors.append(f"robots.txt: {robots.error}")
    else:
        out.reachable = True
    declared: list[str] = []
    if robots.status == 200 and robots.html:
        declared = robots_sitemaps(robots.html[:MAX_ROBOTS_CHARS])

    queue = list(dict.fromkeys([*declared, *(root + path for path in DEFAULT_SITEMAP_PATHS)]))
    seen: set[str] = set()
    seen_urls: set[str] = set()
    fetched = 0
    while queue:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        if not in_site_scope(url, host):
            continue
        if path_score(url).score >= URL_SUSPICIOUS_MIN:
            out.suspicious_sitemaps.append(url)  # listed for the leads, never requested
            continue
        if fetched >= max_sitemaps or len(out.urls) >= max_urls:
            out.capped = True
            break
        fetched += 1
        page = await fetch(url, profile)
        if page.error:
            out.errors.append(f"{url}: {page.error}")
            continue
        out.reachable = True
        if page.status != 200 or not page.html:
            continue
        kind, locs = parse_sitemap(page.html)
        if locs:
            out.sitemaps.append(url)
        if kind == "index":
            queue.extend(loc for loc in locs if loc not in seen)
            continue
        for loc in locs:
            if len(out.urls) >= max_urls:
                out.capped = True
                break
            if loc in seen_urls or not in_site_scope(loc, host):
                continue
            seen_urls.add(loc)
            out.urls.append(loc)
    return out

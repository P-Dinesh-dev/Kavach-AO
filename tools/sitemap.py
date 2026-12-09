"""Sweep a domain's robots.txt and sitemaps as Googlebot. Injected spam often adds its own sitemap URLs."""

from __future__ import annotations

import re

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from tools._util import host_of
from tools.http import fetch
from tools.models import SweepResult
from tools.scoring import URL_SUSPICIOUS_MIN, url_score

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

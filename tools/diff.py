"""Compare two fetches of the same page: visible text, outbound domains, hidden spam blocks."""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

from rapidfuzz import fuzz
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from tools._util import host_of, registrable_host
from tools.models import DiffResult, FetchResult
from tools.scoring import injected_terms, is_official, page_spam_terms, spam_terms, strong_terms

MAX_COMPARE_CHARS = 20_000
MAX_BLOCK_CHARS = 600
MIN_LINKS_IN_BLOCK = 5

# Off-screen or invisible styling used to hide spam from people but not from crawlers.
_HIDDEN_STYLE = re.compile(
    r"left\s*:\s*-\d{3,}px"
    r"|top\s*:\s*-\d{3,}px"
    r"|display\s*:\s*none"
    r"|visibility\s*:\s*hidden"
    r"|font-size\s*:\s*0(?:px)?\s*(?:;|$)"
    r"|height\s*:\s*0(?:px)?\s*;\s*overflow\s*:\s*hidden",
    re.IGNORECASE,
)
_SPONSOR_CLASS = re.compile(r"\bsponsor", re.IGNORECASE)
_EXTERNAL = ("http://", "https://", "//")


def visible_text(html: str) -> str:
    """Text a person would see: no scripts, styles, head, or hidden-by-style elements."""
    if not html:
        return ""
    tree = HTMLParser(html)
    for node in tree.css("script, style, noscript, template, head"):
        node.decompose()
    for node in tree.css("[style]"):
        if _HIDDEN_STYLE.search(node.attributes.get("style") or ""):
            node.decompose()
    root = tree.body or tree.root
    text = root.text(separator=" ") if root is not None else ""
    return re.sub(r"\s+", " ", text).strip()


def outbound_domains(html: str, base_url: str) -> list[str]:
    """Registrable domains linked from the page (a, iframe, script), excluding the page's own domain."""
    if not html:
        return []
    own = registrable_host(base_url)
    found: list[str] = []
    for node in HTMLParser(html).css("a[href], iframe[src], script[src]"):
        raw = (node.attributes.get("href") or node.attributes.get("src") or "").strip()
        if not raw or raw.startswith(("#", "javascript:", "mailto:", "tel:", "data:")):
            continue
        absolute = urljoin(base_url, raw)
        if not absolute.startswith(_EXTERNAL[:2]):
            continue
        domain = registrable_host(absolute)
        if domain and domain != own and domain not in found:
            found.append(domain)
    return found


def _is_foreign_link(href: str, base_host: str) -> bool:
    """Absolute link to another site that is not an official domain. A page's own hidden menus
    (accordions, mobile navs) link to the same site or other official sites and are not link farms."""
    low = href.lower()
    if not low.startswith(_EXTERNAL):
        return False
    host = (urlsplit(href if not low.startswith("//") else "https:" + href).hostname or "").lower()
    if not host:
        return False
    if base_host and (
        host == base_host
        or host.endswith("." + base_host)
        or base_host.endswith("." + host)
        or registrable_host(host) == registrable_host(base_host)  # own subdomains, e.g. rbidocs.rbi.org.in
    ):
        return False
    return not is_official(host)


def hidden_spam_blocks(html: str, base_url: str | None = None) -> list[str]:
    """Outer HTML of hidden elements that hold spam words or at least 5 outbound links.

    Also catches `class="sponsor"` blocks with the same content test, even when they are visible.
    Returns only the outermost matching block, not nested ones.
    """
    if not html:
        return []
    tree = HTMLParser(html)
    base_host = (urlsplit(base_url).hostname or "").lower() if base_url else ""
    matches = []
    for node in tree.css("*"):
        style = node.attributes.get("style") or ""
        classes = node.attributes.get("class") or ""
        if not (_HIDDEN_STYLE.search(style) or _SPONSOR_CLASS.search(classes)):
            continue
        text = node.text(separator=" ", strip=True)
        external = [
            a
            for a in node.css("a[href]")
            if _is_foreign_link((a.attributes.get("href") or "").strip(), base_host)
        ]
        if strong_terms(spam_terms(text)) or len(external) >= MIN_LINKS_IN_BLOCK:
            matches.append(node)
    matched_ids = {node.mem_id for node in matches}
    blocks: list[str] = []
    seen_html: set[str] = set()
    for node in matches:
        parent = node.parent
        nested = False
        while parent is not None:
            if parent.mem_id in matched_ids:
                nested = True
                break
            parent = parent.parent
        block = (node.html or "")[:MAX_BLOCK_CHARS]
        if not nested and block not in seen_html:
            seen_html.add(block)
            blocks.append(block)
    return blocks


def planted_spam(html: str, base_url: str | None = None) -> tuple[list[str], list[str]]:
    """(spam terms, hidden blocks) for gambling spam planted in an ordinary page; ([], blocks) when none.

    Counts as planted: a hidden block with gambling words or a link farm, or an Indonesian slot word
    (INJECTED_TERMS) anywhere in the visible text. Indian betting words alone in visible text do not
    count, because honest pages report on betting rackets and warn about rummy apps.
    """
    if not html:
        return [], []
    blocks = hidden_spam_blocks(html, base_url)
    text = visible_text(html)
    terms = page_spam_terms(text + " " + " ".join(blocks))
    if blocks and not terms:
        terms = ["hidden link farm"]
    if blocks or injected_terms(text):
        return terms, blocks
    return [], blocks


def _spam_in(html: str) -> list[str]:
    return spam_terms(visible_text(html) + " " + " ".join(hidden_spam_blocks(html)))


def compare(a: FetchResult, b: FetchResult) -> DiffResult:
    """Similarity of visible text plus spam and link differences between two fetches."""
    text_a = visible_text(a.html)[:MAX_COMPARE_CHARS]
    text_b = visible_text(b.html)[:MAX_COMPARE_CHARS]
    if not text_a and not text_b:
        similarity = 1.0
    elif not text_a or not text_b:
        similarity = 0.0
    else:
        similarity = fuzz.ratio(text_a, text_b) / 100.0

    base_a = a.final_url or a.url
    base_b = b.final_url or b.url
    links_a = outbound_domains(a.html, base_a)
    new_links = [d for d in outbound_domains(b.html, base_b) if d not in links_a]
    spam_a = _spam_in(a.html)
    spam_b = _spam_in(b.html)
    host_a = host_of(base_a)
    host_b = host_of(base_b)

    parts = [f"visible similarity {similarity:.2f}"]
    if spam_b:
        parts.append(f"spam terms in B: {', '.join(spam_b[:6])}")
    if spam_a:
        parts.append(f"spam terms in A: {', '.join(spam_a[:6])}")
    if new_links:
        parts.append(f"new outbound domains in B: {', '.join(new_links[:6])}")
    if host_a != host_b:
        parts.append(f"final host changed {host_a} -> {host_b}")

    return DiffResult(
        similarity=round(similarity, 4),
        title_a=a.title,
        title_b=b.title,
        spam_terms_a=spam_a,
        spam_terms_b=spam_b,
        new_link_domains_b=new_links,
        final_host_a=host_a,
        final_host_b=host_b,
        summary="; ".join(parts),
    )

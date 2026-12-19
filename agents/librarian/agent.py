"""Librarian: finds spam pages Google has indexed under one official domain.

It also looks for planted Google Search Console verification tokens (DNS TXT records and
token files), because attackers add their own owners to hide spam. Search results go stale,
so every spam page is fetched again and marked live or stale.

Results the judge passes are opened too: Google returns them for gambling-word searches, and a snippet
often misses words planted mid-paragraph (anits.org/NSS, Dec 2026). If the live page holds planted
gambling text, it counts as spam.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

from agents.core import BaseAgent, Emitter, Finding
from agents.core.base import scan_budget

from .prompts import INDEXED_SYSTEM, indexed_user_prompt
from .schemas import IndexedBatch

if TYPE_CHECKING:
    from tools.models import FetchResult, Score, SearchResult

QUERY_GROUPS: tuple[tuple[str, list[str]], ...] = (
    ("Indonesian slot and lottery terms",
     ["gacor", "togel", "maxwin", "situs slot", "slot88", "toto", "bandar", "judi", "slot online"]),
    ("Indian rummy, satta and APK terms", ["rummy", "satta", "matka", "teen patti", "aviator", "apk"]),
    ("casino or betting", ["casino", "betting"]),
)
MAX_PAGES = 20  # spam pages checked live and listed as evidence
OUTBOUND_PAGES = 3  # spam pages whose outbound links are followed
SPAM_SCORE = 50  # rule fallback threshold
PAGE_PHASE_BUDGET_S = None  # Deep scan: no extra limit on the two live page phases
QUICK_PAGE_PHASE_BUDGET_S = 20.0  # Quick scan (< 2 min)
QUICK_MAX_PAGES = 12
QUICK_MAX_VERIFY = 12
MAX_VERIFY = 25  # results the judge passed, opened to read their live text
_DOC_SUFFIX = re.compile(r"\.(?:pdf|docx?|xlsx?|pptx?|zip|rar|jpe?g|png|gif|apk|mp4)(?:\?|$)", re.I)
JUDGE_CHAR_LIMIT = 6000
TOKEN_FILE_RE = re.compile(r"google[0-9a-f]{16}\.html")
VERIFICATION_PREFIX = "google-site-verification="

Flag = tuple[bool, str, str]  # (is_spam, reason, judged_by)


def normalize_domain(target: str) -> str:
    """'https://www.Example.gov.in/x' -> 'example.gov.in'."""
    raw = target.strip()
    host = urlparse(raw if "://" in raw else "//" + raw).hostname or ""
    host = host.lower().rstrip(".")
    return host.removeprefix("www.")


def same_site(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def _liveness(r: FetchResult | None) -> bool | None:
    """True = answers, False = gone (404/410, NXDOMAIN, refused), None = could not tell (timeout)."""
    if r is None or r.timed_out:
        return None
    if r.error:
        return False
    if r.status is None:
        return None
    return r.status < 400


def is_public_host(host: str) -> bool:
    """False for IP literals, localhost and reserved test/local names: search has nothing indexed for them,
    and querying would only spend search quota."""
    import ipaddress

    host = host.lower().rstrip(".")
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    if host == "localhost" or "." not in host:
        return False
    return not host.endswith((".test", ".localhost", ".local", ".example", ".invalid", ".internal"))


class LibrarianAgent(BaseAgent):
    name = "librarian"

    async def run(self, target: str, emit: Emitter) -> list[Finding]:
        from tools import diff, dns, http, scoring, search

        domain = normalize_domain(target)
        if not domain:
            return [self._finding("retry_later", 0, "No valid domain to check.", "", [], {})]
        if not is_public_host(domain):
            await self.step(emit, f"{domain} is not a public website, so search engines have nothing indexed for it")
            return [self._finding(
                "retry_later", 0,
                f"{domain} is a private or test host; indexed-page checks only apply to public sites.",
                "", [], {"skipped": "non-public host"},
            )]

        found, failures = await self._search(domain, emit, search)
        results = list(found.values())
        keys = bool(self.settings.serpapi_api_key or self.settings.brave_api_key)
        unavailable = not results and (not keys or failures == len(QUERY_GROUPS))

        scores: dict[str, Score] = {
            r.url: scoring.suspicion_score(r.title, r.snippet, r.url, r.extra) for r in results
        }
        ordered = sorted(results, key=lambda r: scores[r.url].score, reverse=True)
        flags = await self._classify(ordered, scores, emit)
        try:
            prefetched = await asyncio.wait_for(self._verify_live(ordered, flags, emit, http, diff), scan_budget(self.ctx, PAGE_PHASE_BUDGET_S, QUICK_PAGE_PHASE_BUDGET_S))
        except TimeoutError:
            await self.step(emit, "Live check of search results stopped at the scan time budget; using search evidence")
            prefetched = {}
        spam = [r for r in ordered if flags[r.url][0]]
        spam.sort(key=lambda r: flags[r.url][2] != "page")  # confirmed live text first

        try:
            pages = await asyncio.wait_for(self._check_pages(spam[: scan_budget(self.ctx, MAX_PAGES, QUICK_MAX_PAGES)], emit, http,
                                                             prefetched),
                                           scan_budget(self.ctx, PAGE_PHASE_BUDGET_S, QUICK_PAGE_PHASE_BUDGET_S))
        except TimeoutError:
            await self.step(emit, "Page checks stopped at the scan time budget")
            pages = []
        outbound: set[str] = set()
        for r, fr, _ in pages[:OUTBOUND_PAGES]:
            if fr is not None and fr.html:
                for dom in diff.outbound_domains(fr.html, r.url):
                    dom = dom.lower().removeprefix("www.")
                    if dom and not same_site(dom, domain):
                        outbound.add(dom)
        outbound_list = sorted(outbound)
        next_victims = [d for d in outbound_list if scoring.is_official(d)]

        findings: list[Finding] = []
        if spam:
            findings.append(self._indexed_finding(domain, spam, pages, scores, flags, outbound_list, next_victims))
        ownership = await self._ownership(domain, unavailable, emit, dns, search, scoring)
        if ownership is not None:
            findings.append(ownership)

        if unavailable:
            findings.append(
                self._finding(
                    "retry_later",
                    0,
                    "Search is unavailable (no SerpAPI or Brave key, or every search failed), so indexed pages "
                    "could not be checked. Retry later; this is not a clean result.",
                    f"https://{domain}/",
                    [],
                    {"queries": [label for label, _ in QUERY_GROUPS]},
                )
            )
        elif not findings:
            findings.append(
                self._finding(
                    "clean",
                    0,
                    f"No spam pages found in Google results for {domain}, and no suspicious verification tokens.",
                    f"https://{domain}/",
                    [],
                    {"results_checked": len(results)},
                )
            )
        return findings

    async def _search(self, domain: str, emit: Emitter, search: Any) -> tuple[dict[str, SearchResult], int]:
        found: dict[str, SearchResult] = {}
        failures = 0
        for label, terms in QUERY_GROUPS:
            await self.step(emit, f"Searching Google for {label} indexed under {domain}")
            try:
                hits = await search.site_search(domain, terms, num=20)
            except Exception as e:  # one failed query should not stop the others
                failures += 1
                await self.step(emit, f"Search for {label} failed ({type(e).__name__})")
                continue
            for hit in hits:
                if same_site(_host(hit.url), domain):
                    found.setdefault(hit.url, hit)
        # A plain site: search as well. Google can hold a hijacked title ("LORD CHAOS OF SLOT GACOR") that
        # keyword searches never match, because the words are not in the page text it indexed
        # (csemoodle.tint.edu.in, Dec 2026). Its failure does not count against the keyword groups.
        await self.step(emit, f"Listing what Google shows for {domain} overall")
        try:
            for hit in await search.search(f"site:{domain}", 20):
                if same_site(_host(hit.url), domain):
                    found.setdefault(hit.url, hit)
        except Exception as e:
            await self.step(emit, f"Plain site search failed ({type(e).__name__})")
        return found, failures

    async def _classify(self, ordered: list[SearchResult], scores: dict[str, Score], emit: Emitter) -> dict[str, Flag]:
        """One AI batch for all results. Results that do not fit the batch, or any AI failure, use the rule score."""
        if not ordered:
            return {}
        budget = JUDGE_CHAR_LIMIT - len(indexed_user_prompt(""))
        items: list[dict[str, str]] = []
        used = 0
        for r in ordered:
            item = {"url": r.url, "title": r.title[:120], "snippet": r.snippet[:160]}
            size = len(json.dumps(item, ensure_ascii=False)) + 2
            if used + size > budget:
                break
            items.append(item)
            used += size

        await self.step(emit, f"Asking the AI judge to review {len(items)} results in one batch")
        ai_items: dict[str, Any] = {}
        try:
            batch = await self.llm.judge(
                INDEXED_SYSTEM,
                indexed_user_prompt(json.dumps(items, ensure_ascii=False)),
                IndexedBatch,
                tier="fast",
                purpose="librarian indexed batch",
                emit=emit,
            )
            ai_items = {it.url: it for it in batch.items}
        except Exception as e:
            await self.step(emit, f"AI judge unavailable ({type(e).__name__}): using rule scores")

        flags: dict[str, Flag] = {}
        for r in ordered:
            if r.url in ai_items:
                it = ai_items[r.url]
                flags[r.url] = (it.is_spam, it.reason, "ai")
            else:
                sc = scores[r.url]
                reason = "; ".join(sc.reasons)[:120] or f"rule score {sc.score}"
                flags[r.url] = (sc.score >= SPAM_SCORE, reason, "rules")
        return flags

    async def _verify_live(
        self, ordered: list[SearchResult], flags: dict[str, Flag], emit: Emitter, http: Any, diff: Any
    ) -> dict[str, FetchResult | None]:
        """Open results the judge passed; planted gambling text in the live page makes them spam."""
        todo = [r for r in ordered if not flags[r.url][0] and not _DOC_SUFFIX.search(r.url)][: scan_budget(self.ctx, MAX_VERIFY, QUICK_MAX_VERIFY)]
        if not todo:
            return {}
        await self.step(emit, f"Opening {len(todo)} more results to read their live text")
        sem = asyncio.Semaphore(5)

        async def get(url: str) -> FetchResult | None:
            async with sem:
                try:
                    return await http.fetch_seen(url)
                except Exception:
                    return None

        fetched = await asyncio.gather(*(get(r.url) for r in todo))
        found = 0
        for r, fr in zip(todo, fetched, strict=True):
            if fr is None or not fr.html:
                continue
            terms, _ = diff.planted_spam(fr.html, r.url)
            if terms:
                found += 1
                flags[r.url] = (True, f"live page holds planted gambling text ({', '.join(terms[:4])})", "page")
        if found:
            await self.step(emit, f"{found} of them hold planted gambling text in the live page")
        return {r.url: fr for r, fr in zip(todo, fetched, strict=True)}

    async def _check_pages(
        self,
        spam: list[SearchResult],
        emit: Emitter,
        http: Any,
        prefetched: dict[str, FetchResult | None] | None = None,
    ) -> list[tuple[SearchResult, FetchResult | None, bool | None]]:
        if not spam:
            return []
        await self.step(emit, f"Checking whether {len(spam)} spam pages are still live")
        sem = asyncio.Semaphore(5)
        prefetched = prefetched or {}

        async def check(url: str) -> FetchResult | None:
            if prefetched.get(url) is not None:
                return prefetched[url]
            async with sem:
                try:
                    return await http.fetch_seen(url)
                except Exception:
                    return None

        fetched = await asyncio.gather(*(check(r.url) for r in spam))
        return [(r, fr, _liveness(fr)) for r, fr in zip(spam, fetched, strict=True)]

    async def _ownership(
        self, domain: str, unavailable: bool, emit: Emitter, dns: Any, search: Any, scoring: Any
    ) -> Finding | None:
        await self.step(emit, f"Checking DNS and token files for planted Google verification on {domain}")
        try:
            info = await dns.resolve(domain)
            txt = info.txt
        except Exception:
            txt = []
        tokens = [t for t in txt if t.strip().strip('"').startswith(VERIFICATION_PREFIX)]

        token_files: list[str] = []
        spam_token_pages: list[str] = []
        if not unavailable:
            try:
                hits = await search.serp_search(f"site:{domain} inurl:google html", num=10)
            except Exception:
                hits = []
            for hit in hits:
                if not same_site(_host(hit.url), domain) or not TOKEN_FILE_RE.search(hit.url):
                    continue
                token_files.append(hit.url)
                if scoring.suspicion_score(hit.title, hit.snippet, hit.url, hit.extra).score >= SPAM_SCORE:
                    spam_token_pages.append(hit.url)

        n = len(tokens)
        if n <= 3 and not spam_token_pages:
            return None
        severity = 40
        if n > 3:
            severity = max(severity, 40 + 10 * (n - 3))
        if spam_token_pages:
            severity = max(severity, 60)
        if n > 3:
            summary = (
                f"{domain} has {n} Google verification tokens in DNS. Extra Search Console owners are a "
                "common way attackers hide spam."
            )
        else:
            summary = f"A Google verification file on {domain} is a spam page."
        evidence = [f"{n} google-site-verification TXT records in DNS", *token_files[:5]]
        return self._finding(
            "ownership_token",
            min(severity, 70),
            summary,
            f"https://{domain}/",
            evidence,
            {"txt_tokens": n, "token_files": token_files, "spam_token_pages": spam_token_pages},
        )

    def _indexed_finding(
        self,
        domain: str,
        spam: list[SearchResult],
        pages: list[tuple[SearchResult, FetchResult | None, bool | None]],
        scores: dict[str, Score],
        flags: dict[str, Flag],
        outbound: list[str],
        next_victims: list[str],
    ) -> Finding:
        live_n = sum(1 for _, _, lv in pages if lv is True)
        severity = min(90, 60 + 2 * min(len(spam), 10) + (5 if live_n >= 5 else 0))
        page_rows = [
            {
                "url": r.url,
                "live": lv,
                "score": scores[r.url].score,
                "reason": flags[r.url][1],
                "judged_by": flags[r.url][2],
                "title": r.title[:120],
            }
            for r, _, lv in pages
        ]
        evidence = [
            f"{row['url']} [{'live' if row['live'] else 'stale' if row['live'] is False else 'unknown'}]"
            for row in page_rows
        ]
        return self._finding(
            "indexed_spam",
            severity,
            f"Google has {len(spam)} spam page(s) indexed under {domain}; {live_n} still answer.",
            f"https://{domain}/",
            evidence,
            {"pages": page_rows, "outbound": outbound, "next_victims": next_victims},
        )

    def _finding(
        self, kind: str, severity: int, summary: str, url: str, evidence: list[str], data: dict[str, Any]
    ) -> Finding:
        return Finding(agent=self.name, kind=kind, severity=severity, summary=summary,
                       evidence=evidence, url=url, data=data)

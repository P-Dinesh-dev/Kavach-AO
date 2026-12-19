"""Hunter: finds gambling spam injected into official Indian sites.

Output is leads only (`suspect_url`). Chameleon re-checks each lead live before anything is reported.
Pipeline: search grid (rotating, persistent cursor) -> certificate logs -> plain-code scoring
-> sitemap sweep (suspicious domains) -> optional Common Crawl -> AI judge on the top leads
-> pivot searches on gambling brands and spam phrases -> judge again.

State between hunts lives in a small frontier file: where the query grid stopped, which results
page each query is on, which hosts were already reported, and which brands were already pivoted on.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import tools.commoncrawl as commoncrawl
import tools.crtsh as crtsh
import tools.scoring as scoring
import tools.search as search
import tools.sitemap as sitemap
from agents.core import BaseAgent, Emitter, Finding, LLMError, null_emitter
from agents.hunter import prompts, schemas
from agents.hunter.seeds import KNOWN_CASES, STATE_PORTALS, build_grid, expand_seeds
from tools.models import CertName

log = logging.getLogger("kavach.hunter")

SOURCES: tuple[str, ...] = ("search", "crtsh", "sitemap", "commoncrawl")
CRT_CONCURRENCY = 4  # certificate-log lookups running at once
CRT_STEP_BUDGET_S = 45.0  # the whole crt.sh step of a hunt; parents still pending after this are skipped
JUDGE_TOP_N = 15  # only the highest-scoring leads reach the AI judge
SPAM_FALLBACK = 60  # rules-only mode: a score at or above this counts as spam
SWEEP_THRESHOLD = 40  # a domain with a lead at or above this gets a sitemap sweep
MAX_SWEEP_DOMAINS = 3
MAX_CRT_SEEN_DOMAINS = 3  # parents taken from search results; state portals are always added
PIVOT_RESERVE = 2  # search budget kept back for pivots when max_queries allows it
MAX_PIVOTS = 3
WEIGHT_FLOOR = 0.2  # a source that found nothing in validation is down-weighted, not dropped
VALIDATION_TERMS = ["togel", "slot", "satta", "casino", "rummy", "teen patti", "apk", "gacor"]
WEIGHTS_FILE = "source_weights.json"
FRONTIER_FILE = "frontier.json"
PORTALS_PER_HUNT = 5  # state portals whose certificate logs one hunt reads; the next hunt takes the next five
MAX_PAGE = 4  # result pages 0..4 for a query, then back to page 0
PAGE_KNOWN_SHARE = 0.8  # this share of official results already known => go one page deeper
TBS_RECENT = "qdr:m"  # Google time filter: indexed in the last month
TBS_EVERY = 3  # every third grid query of a hunt looks only at fresh pages
BRAND_COOLDOWN = timedelta(days=14)
MAX_SEEN_HOSTS = 5000  # official hosts any grid query has returned, kept for paging decisions
BRAND_SITES = "site:ac.in OR site:edu.in OR site:gov.in OR site:nic.in OR site:res.in"

# Spam title terms: a title containing one of these can make its leading token a brand.
SPAM_TITLE_RE = re.compile(r"togel|toto|slot|gacor|casino|rummy|satta|maxwin|judi|bandar|rtp|apk", re.IGNORECASE)
# Uppercase tokens containing one of these are candidate gambling brands (BUSTOGEL, SULTANWIN, ...).
BRAND_MARKERS: tuple[str, ...] = ("TOTO", "TOGEL", "BET", "HOKI", "SLOT", "WIN", "88", "4D", "GACOR", "CUAN", "JP")
# Ordinary words that carry a marker or are common in spam titles but are not brands.
GENERIC_CAPS: frozenset[str] = frozenset(
    {
        "SLOT", "TOGEL", "TOTO", "GACOR", "LOGIN", "LINK", "SITUS", "RESMI", "DAFTAR", "ONLINE", "MAXWIN",
        "JACKPOT", "CASINO", "BANDAR", "RTP", "LIVE", "DOCTYPE", "HTML", "HTTPS", "INDIA", "COLLEGE",
        "UNIVERSITY", "GOVERNMENT", "ALTERNATIF", "TERPERCAYA", "PANDUAN", "WINDOWS", "WINNER", "BETTING",
    }
)
_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")
_LEAD_RE = re.compile(r"^\s*([A-Za-z0-9]{5,20})\s*[»:|\-$]")


def _host(url: str) -> str:
    return (urlsplit(url.strip()).hostname or "").lower()


def _bare(host: str) -> str:
    """Host without a leading 'www.', the form used for known_hosts."""
    return host.lower().removeprefix("www.")


def _norm(url: str) -> str:
    """Comparable form of a URL: host without www, path without trailing slash, no query."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return f"{host}{parts.path.rstrip('/')}"


def _parent(host: str) -> str:
    """Parent for certificate-log lookups: 'sujogportal.odisha.gov.in' -> 'odisha.gov.in'."""
    parts = host.split(".")
    return ".".join(parts[-3:]) if len(parts) >= 3 else host


def _clean_host(name: str) -> str:
    return name.strip().lower().lstrip("*.").rstrip(".")


def extract_brands(text: str) -> list[str]:
    """Gambling brand names in a page title, in order, without case-insensitive duplicates.

    A brand is an ALL-CAPS token of 5-20 letters/digits that contains a gambling marker
    (BUSTOGEL, JABARTOTO, ROKOKBET, SULTANWIN, AGUSTOTO). The leading token also counts when it is
    followed by a separator (» : | - $) and the title contains a spam term (OMACUAN in
    "OMACUAN » Situs Toto Togel"). Generic words such as SLOT or LINK are never brands.
    """
    raw = text or ""
    found: list[str] = []
    lead = _LEAD_RE.match(raw)
    if lead and SPAM_TITLE_RE.search(raw):
        found.append(lead.group(1))
    for tok in _TOKEN_RE.findall(raw):
        if not 5 <= len(tok) <= 20 or tok != tok.upper() or not any(ch.isalpha() for ch in tok):
            continue
        if any(marker in tok for marker in BRAND_MARKERS):
            found.append(tok)
    out: list[str] = []
    seen: set[str] = set()
    for brand in found:
        key = brand.lower()
        if key in seen or brand.upper() in GENERIC_CAPS:
            continue
        seen.add(key)
        out.append(brand)
    return out


@dataclass
class _Frontier:
    """Persistent hunt state. Missing or corrupt fields fall back to empty defaults."""

    cursor: int = 0  # index into build_grid() where the next hunt starts
    pages: dict[str, int] = field(default_factory=dict)  # query -> next results page (0..MAX_PAGE)
    known_hosts: set[str] = field(default_factory=set)  # hosts already reported, no www.
    seen_hosts: list[str] = field(default_factory=list)  # every official host a grid query returned, oldest first
    brands_done: dict[str, str] = field(default_factory=dict)  # lowercase brand -> ISO time searched
    portal_cursor: int = 0  # index into STATE_PORTALS where the next hunt's certificate-log check starts

    @classmethod
    def load(cls, path: Path) -> _Frontier:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        cursor = data.get("cursor", 0)
        pages = data.get("pages", {})
        hosts = data.get("known_hosts", [])
        seen = data.get("seen_hosts", [])
        brands = data.get("brands_done", {})
        portal = data.get("portal_cursor", 0)
        return cls(
            portal_cursor=portal if _is_index(portal) else 0,
            cursor=cursor if _is_index(cursor) else 0,
            pages={
                k: v for k, v in pages.items() if isinstance(k, str) and _is_index(v) and v <= MAX_PAGE
            } if isinstance(pages, dict) else {},
            known_hosts={h for h in hosts if isinstance(h, str)} if isinstance(hosts, list) else set(),
            seen_hosts=[h for h in seen if isinstance(h, str)][-MAX_SEEN_HOSTS:] if isinstance(seen, list) else [],
            brands_done={
                k: v for k, v in brands.items() if isinstance(k, str) and isinstance(v, str)
            } if isinstance(brands, dict) else {},
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "cursor": self.cursor,
            "pages": dict(sorted(self.pages.items())),
            "known_hosts": sorted(self.known_hosts),
            "seen_hosts": self.seen_hosts[-MAX_SEEN_HOSTS:],
            "brands_done": dict(sorted(self.brands_done.items())),
            "portal_cursor": self.portal_cursor,
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _is_index(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


@dataclass
class _Candidate:
    url: str
    domain: str
    title: str
    snippet: str
    query: str
    source: str  # "search" | "pivot" | "crtsh" | "sitemap" | "commoncrawl"
    extra: dict = field(default_factory=dict)
    pivot_from: str | None = None
    base: int = 0  # plain-code suspicion score
    reasons: list[str] = field(default_factory=list)
    weight: float = 1.0  # from the saved validation weights

    @property
    def key(self) -> str:
        return _norm(self.url)

    @property
    def score(self) -> int:
        return min(100, round(self.base * self.weight))


@dataclass
class _Verdict:
    is_spam: bool
    confidence: float
    pivot: str | None
    via: str  # "ai" | "rules"


@dataclass
class _Pivot:
    query: str
    origin: str  # URL the pivot came from
    label: str  # brand or phrase, for the progress message
    brand_key: str | None = None  # set for brand pivots, recorded in brands_done


async def _cert_lookups(
    parents: list[str], budget_s: float | None
) -> list[tuple[str, list[CertName] | None]]:
    """crt.sh names for each parent, CRT_CONCURRENCY lookups at a time.

    The result keeps the order of `parents`, whatever order the answers arrive in. A parent that is
    still pending when `budget_s` runs out (None means no limit) is cancelled and maps to None, so the
    caller can tell "skipped" apart from "no names". A lookup that raises is treated as skipped too.
    """
    sem = asyncio.Semaphore(CRT_CONCURRENCY)

    async def one(parent: str) -> list[CertName]:
        async with sem:
            return await crtsh.cert_names(parent)

    tasks = [asyncio.ensure_future(one(p)) for p in parents]
    if tasks:
        await asyncio.wait(tasks, timeout=budget_s)
    out: list[tuple[str, list[CertName] | None]] = []
    for parent, task in zip(parents, tasks, strict=True):
        if not task.done():
            task.cancel()
            out.append((parent, None))
        elif task.cancelled():
            out.append((parent, None))
        elif task.exception() is not None:
            log.warning("crt.sh lookup for %s failed: %s", parent, task.exception())
            out.append((parent, None))
        else:
            out.append((parent, task.result()))
    await asyncio.gather(*tasks, return_exceptions=True)  # let the cancelled ones finish unwinding
    return out


def _rule_verdict(c: _Candidate) -> _Verdict:
    return _Verdict(is_spam=c.score >= SPAM_FALLBACK, confidence=c.score / 100, pivot=None, via="rules")


class HunterAgent(BaseAgent):
    name = "hunter"

    async def run(self, target: str, emit: Emitter) -> list[Finding]:
        seed = target.strip()
        return await self.hunt([seed] if seed else None, emit, max_queries=8)

    async def hunt(
        self,
        seeds: list[str] | None,
        emit: Emitter,
        max_queries: int = 8,
        *,
        use_commoncrawl: bool = False,
    ) -> list[Finding]:
        """Find likely spam pages on official domains. `max_queries` caps search calls (SerpAPI quota).

        With `seeds=None` the query grid is walked from the saved cursor, so each hunt runs new
        queries. Explicit seeds run as given. The frontier is saved even if the hunt fails midway.
        """
        frontier = _Frontier.load(self._frontier_path())
        try:
            return await self._hunt(seeds, emit, max_queries, use_commoncrawl, frontier)
        finally:
            frontier.save(self._frontier_path())

    async def _hunt(
        self,
        seeds: list[str] | None,
        emit: Emitter,
        max_queries: int,
        use_commoncrawl: bool,
        frontier: _Frontier,
    ) -> list[Finding]:
        weights = self._load_weights()
        reserve = PIVOT_RESERVE if max_queries >= 4 else 0
        seed_budget = max(0, max_queries - reserve)
        cands: dict[str, _Candidate] = {}
        used = 0

        if seeds:  # explicit seeds, expanded into spam searches (see expand_seed); no rotation or paging
            for q in expand_seeds(list(seeds), seed_budget):
                used += 1
                await self.step(emit, f"Searching Google for {q}", query=q)
                for r in await search.search(q, num=10):
                    self._add_url(cands, r.url, r.title, r.snippet, q, "search", r.extra)
        else:
            grid = build_grid()
            for _ in range(min(seed_budget, len(grid))):
                q = grid[frontier.cursor % len(grid)]
                frontier.cursor = (frontier.cursor + 1) % len(grid)
                used += 1
                page = frontier.pages.get(q, 0)
                tbs = TBS_RECENT if used % TBS_EVERY == 0 else None
                await self.step(emit, f"Searching Google for {q}", query=q)
                results = await search.search(q, num=10, page=page, tbs=tbs)
                self._advance_page(frontier, q, page, results)
                for r in results:
                    self._add_url(cands, r.url, r.title, r.snippet, q, "search", r.extra)

        parents = self._crt_parents(cands, frontier)
        if parents:
            await self.step(emit, f"Checking certificate logs for {len(parents)} official domains", domains=parents)
        looked = await _cert_lookups(parents, CRT_STEP_BUDGET_S)
        already = 0
        for parent, names in looked:  # parent order, so the leads come out the same every run
            for cert in names or []:
                host = _clean_host(cert.name)
                if not host or not scoring.is_official(host):
                    continue
                url = f"https://{host}/"
                if scoring.url_score(url).terms:  # gambling-style label in the name
                    if _bare(host) in frontier.known_hosts:
                        already += 1  # reported by an earlier hunt: only new names are news
                        continue
                    self._add_url(cands, url, host, "", f"crt.sh {parent}", "crtsh")
        if already:
            await self.step(emit, f"Certificate logs: skipped {already} gambling-named host(s) reported in earlier hunts")
        skipped = sum(1 for _, names in looked if names is None)
        if skipped:
            await self.step(
                emit, f"crt.sh: {skipped} of {len(parents)} domains did not answer in time; skipped"
            )

        self._score_all(cands, weights)
        sweep_domains: list[str] = []
        for c in sorted(cands.values(), key=lambda c: -c.score):
            if c.score >= SWEEP_THRESHOLD and c.domain not in sweep_domains:
                sweep_domains.append(c.domain)
        for domain in sweep_domains[:MAX_SWEEP_DOMAINS]:
            await self.step(emit, f"Reading the sitemap and robots.txt of {domain}", domain=domain)
            sw = await sitemap.sweep(domain, max_urls=500)
            for url in sw.suspicious_urls:
                self._add_url(cands, url, "", "", f"sitemap {domain}", "sitemap")

        if use_commoncrawl:  # one call, capped
            await self.step(emit, "Checking the Common Crawl archive for spam pages on official domains")
            for r in await commoncrawl.cc_search("*.gov.in/*", limit=200):
                self._add_url(cands, r.url, r.title, r.snippet, "common crawl", "commoncrawl", r.extra)

        self._score_all(cands, weights)
        verdicts: dict[str, _Verdict] = await self._judge(self._top(cands.values()), emit)

        # Pivots: brands from spam pages first, then the spam phrases the judge quoted.
        # Both use whatever search budget is left after the grid.
        now = datetime.now(UTC)
        pivots = self._pivot_plan(cands, verdicts, frontier, now)
        for pivot in pivots[: min(MAX_PIVOTS, max(0, max_queries - used))]:
            used += 1
            if pivot.brand_key:
                frontier.brands_done[pivot.brand_key] = now.isoformat()
            await self.step(emit, f"Pivoting: searching for {pivot.label} seen on {_host(pivot.origin)}", query=pivot.query)
            new_keys: list[str] = []
            for r in await search.search(pivot.query, num=10):
                key = self._add_url(
                    cands, r.url, r.title, r.snippet, pivot.query, "pivot", r.extra, pivot_from=pivot.origin
                )
                if key:
                    new_keys.append(key)
            if new_keys:
                self._score_all(cands, weights)
                fresh = [cands[k] for k in new_keys if k in cands]
                verdicts.update(await self._judge(self._top(fresh), emit))

        findings: list[Finding] = []
        for c in cands.values():
            v = verdicts.get(c.key)
            if not v or not v.is_spam:
                continue
            severity = round(v.confidence * 100 * c.weight) if v.via == "ai" else c.score
            severity = max(0, min(100, severity))
            reasons = list(c.reasons)
            reasons.append(f"AI judge confidence {v.confidence:.2f}" if v.via == "ai" else "rule score (AI unavailable)")
            head = c.reasons[0] if c.reasons else "matches gambling spam terms"
            findings.append(
                Finding(
                    agent=self.name,
                    kind="suspect_url",
                    severity=severity,
                    summary=f"Possible gambling spam on {c.domain}: {head}.",
                    evidence=[c.url],
                    url=c.url,
                    data={
                        "source": c.source,
                        "score": severity,
                        "reasons": reasons,
                        "query": c.query,
                        "domain": c.domain,
                        "pivot_from": c.pivot_from,
                        "judged_by": v.via,
                        "new_site": _bare(c.domain) not in frontier.known_hosts,  # before this hunt records it
                    },
                )
            )
        findings.sort(key=lambda f: (not f.data["new_site"], -f.severity))

        sites = {_bare(f.data["domain"]) for f in findings}
        new_sites = {_bare(f.data["domain"]) for f in findings if f.data["new_site"]}
        frontier.known_hosts.update(sites)
        await self.step(
            emit,
            f"Found {len(findings)} likely spam page(s) on {len(sites)} site(s), "
            f"{len(new_sites)} new, from {len(cands)} leads",
        )
        return findings

    async def validate_sources(
        self, known_urls: list[str] | None = None, emit: Emitter | None = None
    ) -> dict[str, float]:
        """Day-one test: for each known hacked URL, does each source find it? Saves weights for hunt().

        Hit rate = share of known URLs a source surfaces (exact URL for search, sitemap and Common Crawl;
        host for crt.sh). crt.sh is queried for subdomains, so an apex host such as 'x.ac.in' can
        never hit there. The weight is max(WEIGHT_FLOOR, hit rate).
        """
        emit = emit or null_emitter(self.name)
        urls = list(known_urls) if known_urls is not None else list(KNOWN_CASES)
        hits = dict.fromkeys(SOURCES, 0)
        n = 0
        # crt.sh lookups for every distinct parent up front, a few at a time (no budget: a validation run
        # should measure the source, not cut it short). A failed lookup counts as a miss, as before.
        parents = list(dict.fromkeys(_parent(h) for h in (_host(u) for u in urls) if h))
        crt_by_parent = dict(await _cert_lookups(parents, None)) if parents else {}
        for url in urls:
            host = _host(url)
            if not host:
                continue
            n += 1
            target = _norm(url)
            await self.step(emit, f"Checking which sources find {host}", host=host)

            found = await search.site_search(host, VALIDATION_TERMS, num=20)
            hits["search"] += any(_norm(r.url) == target for r in found)

            names = crt_by_parent.get(_parent(host)) or []
            hits["crtsh"] += any(_clean_host(c.name) == host for c in names)

            sw = await sitemap.sweep(host, max_urls=500)
            hits["sitemap"] += any(_norm(u) == target for u in [*sw.urls, *sw.suspicious_urls])

            cc = await commoncrawl.cc_search(f"{host}/*", limit=200)
            hits["commoncrawl"] += any(_norm(r.url) == target for r in cc)

        rates = {s: (hits[s] / n if n else 0.0) for s in SOURCES}
        if n == 0:
            return rates
        weights = {s: round(max(WEIGHT_FLOOR, rate), 3) for s, rate in rates.items()}
        path = self._weights_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "measured_at": datetime.now(UTC).isoformat(),
            "known_urls": n,
            "hit_rates": {s: round(r, 3) for s, r in rates.items()},
            "weights": weights,
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        await self.step(emit, f"Saved source weights from {n} known cases", weights=weights)
        return rates

    # Helpers ---------------------------------------------------------------------------------

    def _weights_path(self) -> Path:
        return self.settings.cache_dir / "hunter" / WEIGHTS_FILE

    def _frontier_path(self) -> Path:
        return self.settings.cache_dir / "hunter" / FRONTIER_FILE

    def _load_weights(self) -> dict[str, float]:
        try:
            data = json.loads(self._weights_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        raw = data.get("weights", {}) if isinstance(data, dict) else {}
        return {k: float(v) for k, v in raw.items() if k in SOURCES and isinstance(v, int | float)}

    def _advance_page(self, frontier: _Frontier, query: str, page: int, results: list) -> None:
        """Decide the next results page for a grid query from what this page returned.

        A host not yet known keeps the page (there is fresh material here). Otherwise, when most
        official results were already known, or a deeper page came back empty, go one page deeper,
        wrapping back to page 0 after MAX_PAGE.
        """
        hosts = [_bare(_host(r.url)) for r in results if scoring.is_official(r.url)]
        # Known = reported before, or returned by an earlier grid query (clean sites Google keeps showing
        # would otherwise pin a query to page 0 forever).
        known = frontier.known_hosts | set(frontier.seen_hosts)
        fresh = [h for h in dict.fromkeys(hosts) if h not in known]
        frontier.seen_hosts.extend(fresh)
        if fresh:
            return
        known_share = (sum(h in known for h in hosts) / len(hosts)) if hosts else 0.0
        if known_share >= PAGE_KNOWN_SHARE or (not results and page > 0):
            nxt = page + 1
            frontier.pages[query] = 0 if nxt > MAX_PAGE else nxt

    def _pivot_plan(
        self,
        cands: dict[str, _Candidate],
        verdicts: dict[str, _Verdict],
        frontier: _Frontier,
        now: datetime,
    ) -> list[_Pivot]:
        plan: list[_Pivot] = []
        seen_brands: set[str] = set()
        for c in list(cands.values()):
            v = verdicts.get(c.key)
            if not (v and v.is_spam):
                continue
            for brand in extract_brands(c.title):
                key = brand.lower()
                if key in seen_brands or self._brand_recent(frontier, key, now):
                    continue
                seen_brands.add(key)
                query = f'"{brand}" ({BRAND_SITES})'
                plan.append(_Pivot(query=query, origin=c.url, label=f"brand {brand}", brand_key=key))
        seen_phrases: set[str] = set()
        for c in cands.values():
            v = verdicts.get(c.key)
            if v and v.is_spam and v.pivot:
                phrase = v.pivot.strip()[:80]
                if len(phrase) >= 6 and phrase.lower() not in seen_phrases:
                    seen_phrases.add(phrase.lower())
                    plan.append(_Pivot(query=f'"{phrase}"', origin=c.url, label="a spam phrase"))
        return plan

    @staticmethod
    def _brand_recent(frontier: _Frontier, key: str, now: datetime) -> bool:
        stamp = frontier.brands_done.get(key)
        if not stamp:
            return False
        try:
            when = datetime.fromisoformat(stamp)
        except ValueError:
            return False
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        return now - when < BRAND_COOLDOWN

    def _crt_parents(self, cands: dict[str, _Candidate], frontier: _Frontier | None = None) -> list[str]:
        seen: list[str] = []
        for c in cands.values():
            parent = _parent(c.domain)
            if parent.count(".") >= 2 and parent not in seen:  # never query a bare suffix like gov.in
                seen.append(parent)
        parents = seen[:MAX_CRT_SEEN_DOMAINS]
        # A different slice of the state portals each hunt, so hunts move across the country.
        start = frontier.portal_cursor % len(STATE_PORTALS) if frontier else 0
        turn = [STATE_PORTALS[(start + i) % len(STATE_PORTALS)] for i in range(min(PORTALS_PER_HUNT, len(STATE_PORTALS)))]
        if frontier:
            frontier.portal_cursor = (start + len(turn)) % len(STATE_PORTALS)
        parents += [p for p in turn if p not in parents]
        return parents

    def _add_url(
        self,
        cands: dict[str, _Candidate],
        url: str,
        title: str,
        snippet: str,
        query: str,
        source: str,
        extra: dict | None = None,
        pivot_from: str | None = None,
    ) -> str | None:
        """Add one lead. Drops non-official and duplicate URLs. Returns the key if added."""
        if not url:
            return None
        domain = _host(url)
        if not domain or not scoring.is_official(domain):
            return None
        key = _norm(url)
        if key in cands:
            return None
        cands[key] = _Candidate(
            url=url,
            domain=domain,
            title=title or "",
            snippet=snippet or "",
            query=query,
            source=source,
            extra=dict(extra or {}),
            pivot_from=pivot_from,
        )
        return key

    def _score_all(self, cands: dict[str, _Candidate], weights: dict[str, float]) -> None:
        for c in cands.values():
            sc = scoring.suspicion_score(c.title, c.snippet, c.url, extra=c.extra)
            c.base = sc.score
            c.reasons = list(sc.reasons)
            key = "search" if c.source == "pivot" else c.source
            c.weight = weights.get(key, 1.0)

    def _top(self, items, n: int = JUDGE_TOP_N) -> list[_Candidate]:
        ranked = sorted(items, key=lambda c: -c.score)
        return [c for c in ranked if c.score > 0][:n]

    async def _judge(self, items: list[_Candidate], emit: Emitter) -> dict[str, _Verdict]:
        if not items:
            return {}
        await self.step(emit, f"Asking the AI judge to review {len(items)} top leads")
        rows = [
            {"url": c.url, "title": c.title, "snippet": c.snippet, "rule_score": c.score, "reasons": c.reasons}
            for c in items
        ]
        try:
            judged = await self.llm.judge(
                prompts.SYSTEM,
                prompts.build_user(rows),
                schemas.HuntJudgement,
                tier="fast",
                purpose="hunter-judge",
                emit=emit,
            )
        except LLMError as e:
            log.warning("hunter judge unavailable, using rule scores: %s", e)
            await self.step(emit, "AI judge unavailable; using rule scores instead")
            return {c.key: _rule_verdict(c) for c in items}
        by_url = {it.url: it for it in judged.items}
        out: dict[str, _Verdict] = {}
        for c in items:
            it = by_url.get(c.url)
            if it is None:  # the model skipped this one: use the rules for it
                out[c.key] = _rule_verdict(c)
            else:
                out[c.key] = _Verdict(bool(it.is_spam), float(it.confidence), it.pivot_phrase, "ai")
        return out

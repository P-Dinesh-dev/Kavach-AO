"""Hunter: finds gambling spam injected into official Indian sites.

Output is leads only (`suspect_url`). Chameleon re-checks each lead live before anything is reported.
Pipeline: search seeds -> certificate logs -> plain-code scoring -> sitemap sweep (suspicious domains)
-> optional Common Crawl -> AI judge on the top leads -> pivot searches on spam phrases -> judge again.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import tools.commoncrawl as commoncrawl
import tools.crtsh as crtsh
import tools.scoring as scoring
import tools.search as search
import tools.sitemap as sitemap
from agents.core import BaseAgent, Emitter, Finding, LLMError, null_emitter
from agents.hunter import prompts, schemas
from agents.hunter.seeds import KNOWN_CASES, STATE_PORTALS, build_seeds

log = logging.getLogger("kavach.hunter")

SOURCES: tuple[str, ...] = ("search", "crtsh", "sitemap", "commoncrawl")
JUDGE_TOP_N = 15  # only the highest-scoring leads reach the AI judge
SPAM_FALLBACK = 60  # rules-only mode: a score at or above this counts as spam
SWEEP_THRESHOLD = 40  # a domain with a lead at or above this gets a sitemap sweep
MAX_SWEEP_DOMAINS = 3
MAX_CRT_SEEN_DOMAINS = 3  # parents taken from search results; state portals are always added
PIVOT_RESERVE = 2  # search budget kept back for pivots when max_queries allows it
MAX_PIVOTS = 2
WEIGHT_FLOOR = 0.2  # a source that found nothing in validation is down-weighted, not dropped
VALIDATION_TERMS = ["togel", "slot", "satta", "casino", "rummy", "teen patti", "apk", "gacor"]
WEIGHTS_FILE = "source_weights.json"


def _host(url: str) -> str:
    return (urlsplit(url.strip()).hostname or "").lower()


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
        """Find likely spam pages on official domains. `max_queries` caps search calls (SerpAPI quota)."""
        queries = list(seeds) if seeds else build_seeds()
        weights = self._load_weights()
        reserve = PIVOT_RESERVE if max_queries >= 4 else 0
        seed_budget = max(0, max_queries - reserve)
        cands: dict[str, _Candidate] = {}
        used = 0

        for q in queries:
            if used >= seed_budget:
                break
            used += 1
            await self.step(emit, f"Searching Google for {q}", query=q)
            for r in await search.search(q, num=10):
                self._add_url(cands, r.url, r.title, r.snippet, q, "search", r.extra)

        parents = self._crt_parents(cands)
        if parents:
            await self.step(emit, f"Checking certificate logs for {len(parents)} official domains", domains=parents)
        for parent in parents:
            for cert in await crtsh.cert_names(parent):
                host = _clean_host(cert.name)
                if not host or not scoring.is_official(host):
                    continue
                url = f"https://{host}/"
                if scoring.url_score(url).terms:  # gambling-style label in the name
                    self._add_url(cands, url, host, "", f"crt.sh {parent}", "crtsh")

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

        # Pivot: search each distinctive spam phrase found by the judge, within the remaining budget.
        phrases: list[tuple[str, str]] = []
        seen_phrases: set[str] = set()
        for c in cands.values():
            v = verdicts.get(c.key)
            if v and v.is_spam and v.pivot:
                phrase = v.pivot.strip()[:80]
                if len(phrase) >= 6 and phrase.lower() not in seen_phrases:
                    seen_phrases.add(phrase.lower())
                    phrases.append((phrase, c.url))
        for phrase, origin in phrases[: min(MAX_PIVOTS, max(0, max_queries - used))]:
            q = f'"{phrase}"'
            used += 1
            await self.step(emit, f"Pivoting: searching for a spam phrase seen on {_host(origin)}", query=q)
            new_keys: list[str] = []
            for r in await search.search(q, num=10):
                key = self._add_url(cands, r.url, r.title, r.snippet, q, "pivot", r.extra, pivot_from=origin)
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
                    },
                )
            )
        findings.sort(key=lambda f: -f.severity)
        await self.step(emit, f"Found {len(findings)} likely spam page(s) from {len(cands)} leads")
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
        for url in urls:
            host = _host(url)
            if not host:
                continue
            n += 1
            target = _norm(url)
            await self.step(emit, f"Checking which sources find {host}", host=host)

            found = await search.site_search(host, VALIDATION_TERMS, num=20)
            hits["search"] += any(_norm(r.url) == target for r in found)

            names = await crtsh.cert_names(_parent(host))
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

    def _load_weights(self) -> dict[str, float]:
        try:
            data = json.loads(self._weights_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        raw = data.get("weights", {}) if isinstance(data, dict) else {}
        return {k: float(v) for k, v in raw.items() if k in SOURCES and isinstance(v, int | float)}

    def _crt_parents(self, cands: dict[str, _Candidate]) -> list[str]:
        seen: list[str] = []
        for c in cands.values():
            parent = _parent(c.domain)
            if parent.count(".") >= 2 and parent not in seen:  # never query a bare suffix like gov.in
                seen.append(parent)
        parents = seen[:MAX_CRT_SEEN_DOMAINS]
        parents += [p for p in STATE_PORTALS if p not in parents]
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


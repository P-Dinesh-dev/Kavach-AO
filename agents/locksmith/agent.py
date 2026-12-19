"""Locksmith: passive check of one official domain for how an attacker got in or could stay.

Reads only public certificate logs, DNS records, the homepage and its headers. It never logs in,
probes, or fetches gambling-named hosts. Dangling subdomains are checked by DNS first and by one
GET only when the name points at a third-party host.

It also reads the homepage of each live subdomain once, as Googlebot, because spam is often injected
into a department or placement subdomain rather than the main site (found on anits.edu.in, Dec 2026).
It also reads the inner pages linked from the main homepage, because spam words are often slipped into
ordinary paragraphs of a few inner pages while the homepage stays clean (found on anits.org, Dec 2026).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from dataclasses import dataclass, field
from urllib.parse import urldefrag, urljoin, urlsplit

import tools.crtsh as crtsh
import tools.diff as diff_tool
import tools.dns as dns_tool
import tools.fingerprint as fingerprint_tool
import tools.http as http_tool
import tools.scoring as scoring_tool
import tools.sitemap as sitemap_tool
from agents.core import BaseAgent, Emitter, Finding, LLMError
from agents.core.base import scan_budget
from agents.locksmith import outdated, prompts, schemas, signatures
from tools.models import FetchResult

log = logging.getLogger("kavach.locksmith")

MAX_NAMES_RESOLVED = 150
MAX_HTTP_CHECKS = 20
MAX_SUSPICIOUS_FINDINGS = 20
MAX_CONTENT_SWEEP = 40  # live subdomain homepages read once as Googlebot
CONTENT_SWEEP_CONCURRENCY = 8
CONTENT_SWEEP_TIMEOUT_S = 20.0
QUICK_CONTENT_SWEEP_TIMEOUT_S = 12.0
# Each server gets one request every 2 s (DomainThrottle, shared with the other agents), so ~15 pages fit the scan's
# page budget: the most suspicious inner pages first, then the site's own sitemap entries.
MAX_PAGE_SWEEP = 80  # inner pages linked from the main homepage, read once as Googlebot (Deep scan)
QUICK_MAX_PAGE_SWEEP = 12  # Quick scan: what fits ~30 s at one request per 2 s per server
SITEMAP_BUDGET_S = 15.0  # robots.txt + the site's own sitemaps, read in parallel with the homepage
MAX_SITEMAP_PAGES = 30
QUICK_MAX_SITEMAP_PAGES = 6  # sitemap entries added to the inner-page sweep, spam-named ones first
# Each sweep gets its own wall-clock budget inside the agent's time limit; pages not read in time are
# listed as unchecked (never "clean") instead of failing the whole agent (svpec.edu.in, Dec 2026).
SUB_SWEEP_BUDGET_S = 60.0
QUICK_SUB_SWEEP_BUDGET_S = 25.0
PAGE_SWEEP_BUDGET_S = 75.0
QUICK_PAGE_SWEEP_BUDGET_S = 30.0
# Every page read of one run (certificate names, DNS, subdomain and inner-page sweeps) must finish within this
# many seconds of the run start. The orchestrator kills the whole agent at 240 s, which would turn every
# finding into one "retry later", so the sweeps leave room for the homepage checks and the AI ranking.
READ_BUDGET_S = 150.0
QUICK_READ_BUDGET_S = 50.0  # Quick scan (< 2 min); Deep scans use the full 150 s  # whole scan < 2 min; was 150 s (Dec 2026 scans took 2-6 min)
# Name parts that make a subdomain look like gambling spam. Only used to decide which subdomains are read first.
_BETTING_WORDS = (
    "bet", "casino", "slot", "win", "toto", "gacor", "judi", "togel", "satta", "matka", "rummy", "jackpot",
    "dpboss", "poker", "lotto", "apk",
)
_SKIP_PAGE = re.compile(
    r"\.(?:pdf|jpe?g|png|gif|svg|webp|ico|docx?|xlsx?|pptx?|zip|rar|7z|apk|exe|mp[34]|css|js|woff2?)$", re.I
)
_SKIP_ACTION = re.compile(r"log(?:in|out)|sign(?:in|out|up)|wp-admin|admin|cart|checkout|delete", re.I)
ENTRY_SEVERITY_CAP = 80
REQUIRED_HEADERS = (
    "strict-transport-security",
    "content-security-policy",
    "x-frame-options",
    "x-content-type-options",
)


@dataclass
class _Dangling:
    name: str
    provider: str
    method: str  # "nxdomain" | "fingerprint"
    cname: str
    evidence: str


@dataclass
class _SubSpam:
    name: str
    url: str
    terms: list[str]
    hidden_blocks: int
    links: list[str]  # foreign domains linked from the page (link-farm evidence)
    excerpt: str
    digest: str = ""  # hash of the visible text, to group hosts serving the same page
    also: list[str] = field(default_factory=list)  # other subdomains serving the identical page


@dataclass
class _Signals:
    domain: str
    flagged: dict[str, str] = field(default_factory=dict)  # gambling-style name -> term
    dangling: list[_Dangling] = field(default_factory=list)
    old_software: outdated.OutdatedHit | None = None
    header_gaps: list[str] = field(default_factory=list)  # data only, never a finding
    server: str | None = None
    unchecked: list[str] = field(default_factory=list)  # checks that failed: never report clean
    coverage: list[str] = field(default_factory=list)  # partly done but most of it checked: said, not blocking
    sub_spam: list[_SubSpam] = field(default_factory=list)  # live subdomains serving injected spam
    page_spam: list[_SubSpam] = field(default_factory=list)  # inner pages with planted gambling text
    spam_sitemaps: list[str] = field(default_factory=list)  # sitemap files whose own names are gambling spam

    def has_signal(self) -> bool:
        return bool(self.flagged or self.dangling or self.old_software or self.sub_spam or self.page_spam
                    or self.spam_sitemaps)


async def _gather_within(coros: list, budget_s: float) -> tuple[list, int]:
    """Run the coroutines together for at most budget_s. Returns (finished results, number cut off)."""
    if not coros:
        return [], 0
    tasks = [asyncio.ensure_future(c) for c in coros]
    done, pending = await asyncio.wait(tasks, timeout=budget_s)
    for t in pending:
        t.cancel()
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
    results = [t.result() for t in tasks if t in done and not t.cancelled() and t.exception() is None]
    return results, len(pending)


def _left(deadline: float, own_budget_s: float) -> float:
    """Seconds a sweep may use: its own budget, capped by what is left of the run's read budget."""
    return max(0.0, min(own_budget_s, deadline - time.monotonic()))


def _has_html(res: FetchResult | None) -> bool:
    return res is not None and bool(res.html)


async def _fetch_desktop(name: str) -> tuple[str, FetchResult]:
    return name, await http_tool.fetch(f"https://{name}/", profile="desktop")


def _suspicion_rank(name: str, third_party: set[str]) -> int:
    """Lower is read first: betting-like name parts, then hosts that point at a third-party service, then the rest."""
    if any(word in name for word in _BETTING_WORDS):
        return 0
    return 1 if name in third_party else 2


def _link_suspicion(url: str) -> int:
    """How spam-like a link looks, for reading order only (never evidence): betting words, long query strings,
    random-looking or very deep paths first."""
    parts = urlsplit(url)
    text = (parts.path + "?" + parts.query).lower()
    score = 0
    if any(w in text for w in _BETTING_WORDS):
        score += 4
    if re.search(r"[a-z0-9]{12,}", parts.path.lower()) and re.search(r"\d", parts.path):
        score += 1  # random-looking slugs such as /rummy-game-1bP2Nw.htm
    if parts.query and len(parts.query) > 30:
        score += 1
    if parts.path.count("/") >= 5:
        score += 1
    return score


def inner_links(html: str, base_url: str, domain: str, limit: int = MAX_PAGE_SWEEP) -> list[str]:
    """Same-site page links from the homepage, without files, fragments or login pages.

    The most spam-like links come first (otherwise page order), so pages left unread at the time limit
    are the least likely to matter."""
    site = domain.lower().removeprefix("www.")
    seen: set[str] = set()
    out: list[str] = []
    for href in re.findall(r"""href\s*=\s*["']([^"'#]+)""", html or "", re.I):
        url = urldefrag(urljoin(base_url, href.strip()))[0]
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().removeprefix("www.")
        path = parts.path or "/"
        if parts.scheme not in ("http", "https") or host != site:
            continue
        if path == "/" and not parts.query or _SKIP_PAGE.search(path) or _SKIP_ACTION.search(path):
            continue
        key = path.rstrip("/") + ("?" + parts.query if parts.query else "")
        if key in seen:
            continue
        seen.add(key)
        out.append(url)
    out.sort(key=_link_suspicion, reverse=True)  # stable: equal scores keep page order
    return out[:limit]


def _clean_domain(target: str) -> str:
    t = target.strip()
    t = (urlsplit(t).hostname or "") if "://" in t else t.split("/")[0]
    t = t.strip().lower().rstrip(".")
    if t.startswith("www."):
        t = t[4:]
    return t if "." in t else ""


def _clean_name(name: str) -> str:
    return name.strip().lower().lstrip("*.").rstrip(".")


def _rule_rank(sig: _Signals) -> list[dict]:
    """Fallback ranking when the AI is unavailable. Same shape as EntryVector."""
    ranked: list[dict] = []
    for d in sig.dangling:
        ranked.append(
            {
                "vector": f"Unclaimed host: {d.name} points at {d.provider}",
                "likelihood": 0.9,
                "why": "Anyone can claim the empty third-party resource and serve pages under this official name.",
                "fix": "Delete the DNS record, or re-claim the resource on the provider's account you control.",
            }
        )
    if sig.old_software:
        hit = sig.old_software
        ranked.append(
            {
                "vector": f"Outdated {hit.cms} {hit.version}",
                "likelihood": hit.severity / 100,
                "why": f"Public exploits and vulnerable plugins exist for {hit.cms} releases before {hit.min_safe}.",
                "fix": f"Upgrade {hit.cms} to {hit.min_safe} or later, and update every plugin and theme.",
            }
        )
    if sig.flagged:
        names = ", ".join(sorted(sig.flagged)[:3])
        ranked.append(
            {
                "vector": f"Gambling-named subdomain already exists: {names}",
                "likelihood": 0.6,
                "why": "A rogue name under the official domain points to a past compromise or DNS takeover.",
                "fix": "Review DNS zone changes and registrar logins, then remove every record you do not recognise.",
            }
        )
    if sig.sub_spam:
        names = ", ".join(x.name for x in sig.sub_spam[:3])
        ranked.append(
            {
                "vector": f"Compromised subdomain site(s): {names}",
                "likelihood": 0.8,
                "why": "A separately hosted department or placement site was hacked and serves gambling spam "
                "under the official name; these smaller sites are often less patched than the main site.",
                "fix": "Take the affected subdomain sites offline or restore them from a clean backup, change "
                "their admin and FTP passwords, and update their CMS and plugins.",
            }
        )
    if sig.page_spam:
        pages = ", ".join(urlsplit(x.url).path for x in sig.page_spam[:3])
        ranked.append(
            {
                "vector": f"Planted gambling text in site pages: {pages}",
                "likelihood": 0.8,
                "why": "Someone with write access to the site's CMS or database slipped gambling keywords into "
                "ordinary paragraphs so search engines rank the college's pages for gambling searches.",
                "fix": "Remove the planted words, check the CMS and database for other edited pages, change every "
                "admin and database password, and update the CMS and its plugins.",
            }
        )
    if sig.spam_sitemaps:
        names = ", ".join(urlsplit(u).path for u in sig.spam_sitemaps[:3])
        ranked.append(
            {
                "vector": f"Spam sitemap registered on the site: {names}",
                "likelihood": 0.75,
                "why": "Someone with write access to the web server added a gambling-named sitemap so Google "
                "discovers and indexes the planted pages; site owners never create these.",
                "fix": "Delete the sitemap file and its robots.txt line, find the planted pages it lists, change "
                "every admin, FTP and hosting password, and update the CMS and plugins.",
            }
        )
    if sig.header_gaps:
        ranked.append(
            {
                "vector": "Missing browser security headers",
                "likelihood": 0.15,
                "why": "Without these headers, injected content is easier to load and to frame.",
                "fix": "Add HSTS, a Content-Security-Policy, X-Frame-Options and X-Content-Type-Options.",
            }
        )
    return sorted(ranked, key=lambda r: -r["likelihood"])


def _signal_lines(sig: _Signals) -> list[str]:
    lines = [f"Certificate-log name with gambling term '{t}': {n}" for n, t in sorted(sig.flagged.items())]
    lines += [f"DNS: {d.name} points at {d.provider} ({d.evidence})" for d in sig.dangling]
    if sig.old_software:
        h = sig.old_software
        lines.append(f"Software: {h.cms} {h.version} (safe from {h.min_safe})")
    lines += [f"Injected spam on subdomain {x.url}: {', '.join(x.terms)}" for x in sig.sub_spam]
    lines += [f"Planted gambling text on page {x.url}: {', '.join(x.terms)}" for x in sig.page_spam]
    lines += [f"Site's own robots.txt/sitemap index lists a spam-named sitemap: {u}" for u in sig.spam_sitemaps]
    if sig.header_gaps:
        lines.append(f"Missing security headers: {', '.join(sig.header_gaps)}")
    if sig.server:
        lines.append(f"Server header: {sig.server}")
    return lines


class LocksmithAgent(BaseAgent):
    name = "locksmith"

    async def run(self, target: str, emit: Emitter) -> list[Finding]:
        domain = _clean_domain(target)
        if not domain:
            raise ValueError(f"not a domain: {target!r}")
        sig = _Signals(domain=domain)
        url = f"https://{domain}/"
        read_budget = scan_budget(self.ctx, READ_BUDGET_S, QUICK_READ_BUDGET_S)
        deadline = time.monotonic() + read_budget

        # 1. Certificate logs: gambling-style names under the domain.
        await self.step(emit, f"Reading public certificate logs for {domain}", domain=domain)
        certs, crt_error = await crtsh.cert_names_checked(domain)
        if crt_error:
            sig.unchecked.append("certificate logs (crt.sh)")
            await self.step(emit, f"Certificate logs unavailable ({crt_error[:60]}); subdomain check incomplete")
        names = sorted({_clean_name(c.name) for c in certs if c.name} - {""})
        names = [n for n in names if n == domain or n.endswith("." + domain)]
        for n in names:
            term = signatures.gambling_term(n)
            if term:
                sig.flagged[n] = term
        names.sort(key=lambda n: n not in sig.flagged)  # flagged names first when truncating

        # 2. DNS: names that point at third-party hosts, and whether those hosts are gone.
        dns_errors = 0
        resolved = names[:MAX_NAMES_RESOLVED]
        to_fetch: list[tuple[str, signatures.Provider, str]] = []
        live_names: list[str] = []
        if resolved:
            await self.step(emit, f"Checking where {len(resolved)} names point (DNS)")
            infos = await dns_tool.resolve_many(resolved, concurrency=10)
            for info in infos:
                if info.error:
                    dns_errors += 1
                elif not info.nxdomain and (info.a or info.aaaa or info.cname) and info.name not in sig.flagged:
                    live_names.append(info.name)
                provider, cname = signatures.provider_for(info.cname)
                if provider is None:
                    continue
                if info.nxdomain:
                    sig.dangling.append(
                        _Dangling(info.name, provider.name, "nxdomain", cname, f"CNAME {cname} does not resolve")
                    )
                elif info.name not in sig.flagged:  # never fetch gambling-named hosts
                    to_fetch.append((info.name, provider, cname))

        # 2b. Content of every live subdomain's homepage, as Googlebot sees it. Read first and kept in `pages`,
        # so the dangling check below reuses these pages instead of fetching the same hosts again.
        pages: dict[str, FetchResult] = {}
        third_party = {name for name, _provider, _cname in to_fetch}
        ordered = sorted(live_names, key=lambda n: (_suspicion_rank(n, third_party), n))
        if ordered:
            await self._sweep_subdomains(ordered[:MAX_CONTENT_SWEEP], sig, emit, pages, deadline)

        if to_fetch:
            batch = to_fetch[:MAX_HTTP_CHECKS]
            reads = {name: pages.get(f"https://{name}/") for name, _p, _c in batch}
            missing = [name for name, res in reads.items() if not _has_html(res)]
            if missing:
                await self.step(emit, f"Checking {len(missing)} subdomains that point at third-party hosts")
                fetched, cut = await _gather_within(
                    [_fetch_desktop(name) for name in missing], _left(deadline, read_budget)
                )
                if cut:
                    sig.unchecked.append(f"{cut} subdomain(s) for the takeover check (time limit)")
                for name, res in fetched:
                    reads[name] = res
            for name, provider, cname in batch:
                res = reads.get(name)
                html = res.html if res is not None and res.html else ""
                hit = signatures.fingerprint_hit(html, provider)
                if hit:
                    sig.dangling.append(
                        _Dangling(name, provider.name, "fingerprint", cname, f'page says "{hit}"')
                    )

        # 2c. Inner pages linked from the main homepage, as Googlebot sees them.
        await self._sweep_pages(url, domain, sig, emit, pages, deadline)

        # 3. Homepage, headers and software version (passive).
        await self.step(emit, f"Reading the homepage and software version of {domain}")
        home = await http_tool.fetch(url, profile="desktop")
        fp = await fingerprint_tool.fingerprint(url)
        headers = {k.lower(): v for k, v in home.headers.items()} if home.ok else {}
        sig.header_gaps = [h for h in REQUIRED_HEADERS if home.ok and h not in headers]
        sig.server = headers.get("server") or fp.server
        sig.old_software = outdated.assess(fp.cms, fp.cms_version)

        findings: list[Finding] = []
        for n, term in list(sig.flagged.items())[:MAX_SUSPICIOUS_FINDINGS]:
            findings.append(
                Finding(
                    agent=self.name,
                    kind="suspicious_subdomain",
                    severity=75,
                    summary=f"Certificate logs list {n}, a name with the gambling term '{term}'.",
                    evidence=[f"crt.sh certificate name: {n}"],
                    url=f"https://{n}/",
                    data={"name": n, "term": term},
                )
            )
        for d in sig.dangling:
            findings.append(
                Finding(
                    agent=self.name,
                    kind="dangling_subdomain",
                    severity=85,
                    summary=f"{d.name} points at {d.provider}, which is unclaimed, so anyone could take it over.",
                    evidence=[d.evidence],
                    url=f"https://{d.name}/",
                    data={"name": d.name, "provider": d.provider, "method": d.method, "cname": d.cname},
                )
            )
        for sub in sig.sub_spam:
            evidence = [f"gambling terms on {sub.url}: {', '.join(sub.terms)}"]
            if sub.hidden_blocks:
                evidence.append(f"{sub.hidden_blocks} hidden block(s): {sub.excerpt}")
            if sub.links:
                evidence.append("links to: " + ", ".join(sub.links))
            also = f" (the same page is also served on {len(sub.also)} more host(s))" if sub.also else ""
            if sub.also:
                evidence.append("same page on: " + ", ".join(sub.also[:10]))
            findings.append(
                Finding(
                    agent=self.name,
                    kind="injected_spam",
                    severity=85,
                    summary=f"Subdomain {sub.name} serves injected gambling spam "
                    f"({', '.join(sub.terms[:4])}) to Google{also}.",
                    evidence=evidence,
                    url=sub.url,
                    data={"subdomain": sub.name, "terms": sub.terms, "hidden_blocks": sub.hidden_blocks,
                          "links": sub.links, "also_on": sub.also, "source": "subdomain sweep"},
                )
            )
        for page in sig.page_spam:
            evidence = [f"gambling terms on {page.url}: {', '.join(page.terms)}"]
            if page.excerpt:
                evidence.append(f"text: \"{page.excerpt}\"")
            if page.links:
                evidence.append("links to: " + ", ".join(page.links))
            findings.append(
                Finding(
                    agent=self.name,
                    kind="injected_spam",
                    severity=80,
                    summary=f"The page {urlsplit(page.url).path} on {domain} carries planted gambling text "
                    f"({', '.join(page.terms[:4])}).",
                    evidence=evidence,
                    url=page.url,
                    data={"page": page.url, "terms": page.terms, "hidden_blocks": page.hidden_blocks,
                          "links": page.links, "excerpt": page.excerpt, "source": "page sweep"},
                )
            )
        if sig.old_software:
            h = sig.old_software
            findings.append(
                Finding(
                    agent=self.name,
                    kind="outdated_software",
                    severity=h.severity,
                    summary=f"The site runs {h.cms} {h.version}, older than the safe line {h.min_safe}.",
                    evidence=[f"homepage generator: {h.cms} {h.version}"],
                    url=url,
                    data={"cms": h.cms, "version": h.version, "min_safe": h.min_safe},
                )
            )

        if not sig.has_signal():
            inconclusive = home.timed_out or (bool(resolved) and dns_errors == len(resolved))
            if inconclusive:
                return [
                    Finding(
                        agent=self.name,
                        kind="retry_later",
                        severity=0,
                        summary=f"Checks for {domain} timed out or failed; retry later (not clean).",
                        url=url,
                    )
                ]
            if sig.unchecked:
                findings.append(
                    Finding(
                        agent=self.name,
                        kind="retry_later",
                        severity=0,
                        summary=f"Nothing found for {domain}, but {', '.join(sig.unchecked)} could not be checked; "
                        "retry later (not clean).",
                        url=url,
                        data={"unchecked": sig.unchecked, "header_gaps": sig.header_gaps, "server": sig.server},
                    )
                )
                return findings
            findings.append(
                Finding(
                    agent=self.name,
                    kind="clean",
                    severity=0,
                    summary=f"No gambling-named subdomains, unclaimed hosts or outdated software found for {domain}."
                    + (f" Coverage: {'; '.join(sig.coverage)}." if sig.coverage else ""),
                    url=url,
                    data={"header_gaps": sig.header_gaps, "server": sig.server, "coverage": sig.coverage},
                )
            )
            return findings

        if sig.unchecked:  # some checks ran out of time: say so, even though other signals were found
            findings.append(
                Finding(
                    agent=self.name,
                    kind="retry_later",
                    severity=0,
                    summary=f"Some checks for {domain} could not finish ({'; '.join(sig.unchecked)}); "
                    "retry later (not clean).",
                    url=url,
                    data={"unchecked": sig.unchecked},
                )
            )
        findings.append(await self._entry_point(sig, emit))
        return findings

    async def _sweep_subdomains(
        self, names: list[str], sig: _Signals, emit: Emitter, pages: dict[str, FetchResult], deadline: float
    ) -> None:
        """Read each live subdomain's homepage once as Googlebot and record injected gambling spam.

        Every page read is kept in `pages` (by URL) so later checks in the same run reuse it.
        """
        await self.step(emit, f"Reading the homepages of {len(names)} live subdomains as Google sees them")
        sem = asyncio.Semaphore(CONTENT_SWEEP_CONCURRENCY)

        async def one(name: str) -> _SubSpam | None:
            url = f"https://{name}/"
            async with sem:
                try:
                    res = await asyncio.wait_for(
                        http_tool.fetch_seen(url, timeout=self._content_timeout()), 2 * self._content_timeout() + 5
                    )
                except Exception:  # noqa: BLE001 - an unreachable subdomain is not evidence either way
                    return None
            pages[url] = res
            html = res.html or ""
            if not html:
                return None
            blocks = diff_tool.hidden_spam_blocks(html, url)
            # Strong gambling terms are required, in visible text or in a hidden block: ordinary words
            # such as "slot" or "scatter" on a department page never count on their own.
            terms = scoring_tool.page_spam_terms(diff_tool.visible_text(html) + " " + " ".join(blocks))
            if not terms:
                return None
            excerpt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", " ".join(blocks))).strip()[:200]
            digest = hashlib.sha256(diff_tool.visible_text(html).encode("utf-8", "ignore")).hexdigest()
            return _SubSpam(name, url, terms, len(blocks), diff_tool.outbound_domains(html, url)[:10], excerpt,
                            digest)

        results, cut = await _gather_within([one(n) for n in names], _left(deadline, scan_budget(self.ctx, SUB_SWEEP_BUDGET_S, QUICK_SUB_SWEEP_BUDGET_S)))
        if cut:
            sig.unchecked.append(f"{cut} of {len(names)} subdomain homepages (time limit)")
        # One finding per distinct page: cPanel hosts (mail., webmail., cpanel. ...) often serve the same
        # hacked homepage, which is one infection, not eight (atri.edu.in, Dec 2026).
        groups: dict[str, _SubSpam] = {}
        for r in results:
            if r is None:
                continue
            first = groups.get(r.digest)
            if first is None:
                groups[r.digest] = r
            else:
                first.also.append(r.name)
        for g in groups.values():
            hosts = [g.name, *g.also]
            primary = next((n for n in (sig.domain, f"www.{sig.domain}") if n in hosts), g.name)
            if primary != g.name:
                g.also = [g.name, *[n for n in g.also if n != primary]]
                g.name, g.url = primary, f"https://{primary}/"
        sig.sub_spam = list(groups.values())
        if sig.sub_spam:
            await self.step(emit, f"Found injected spam on {len(sig.sub_spam)} subdomain(s): "
                            + ", ".join(s.name for s in sig.sub_spam[:5]))

    async def _sweep_pages(
        self,
        home_url: str,
        domain: str,
        sig: _Signals,
        emit: Emitter,
        pages: dict[str, FetchResult],
        deadline: float,
    ) -> None:
        """Read the inner pages linked from the homepage, plus the site's own sitemap entries, once as Googlebot
        and record planted gambling text."""
        site_map = asyncio.create_task(self._sitemap_pages(domain, emit, sig))
        home = pages.get(home_url)  # already read by the subdomain sweep when the apex host was live
        if home is None:
            try:
                home = await asyncio.wait_for(
                    http_tool.fetch_seen(home_url, timeout=self._content_timeout()), 2 * self._content_timeout() + 5
                )
            except Exception:  # noqa: BLE001 - no homepage: only the sitemap entries are left to follow
                home = None
            if home is not None:
                pages[home_url] = home
        if home is None:
            home = FetchResult(url=home_url, final_url=home_url, status=0, html="", profile="googlebot")
        links = inner_links(home.html or "", home.final_url or home_url, domain)
        from_sitemap = await site_map
        links = list(dict.fromkeys([*from_sitemap, *links]))[: scan_budget(self.ctx, MAX_PAGE_SWEEP, QUICK_MAX_PAGE_SWEEP)
                                                                 + scan_budget(self.ctx, MAX_SITEMAP_PAGES, QUICK_MAX_SITEMAP_PAGES)]
        if not links:
            return
        # A site that refused the fake Googlebot on its homepage refuses it everywhere: read the inner
        # pages straight away as the phone visitor, one request per page instead of two.
        blocked = home.profile != "googlebot"
        view = "a phone visitor from Google" if blocked else "Google"
        await self.step(emit, f"Reading {len(links)} inner pages of {domain} as {view} sees them")
        sem = asyncio.Semaphore(CONTENT_SWEEP_CONCURRENCY)

        async def read(url: str):
            if blocked:
                return await http_tool.fetch(url, profile="mobile_google", timeout=self._content_timeout())
            return await http_tool.fetch_seen(url, timeout=self._content_timeout())

        async def one(url: str) -> _SubSpam | None:
            async with sem:
                try:
                    res = await asyncio.wait_for(read(url), 2 * self._content_timeout() + 5)
                except Exception:  # noqa: BLE001 - an unreachable page is not evidence either way
                    return None
            html = res.html or ""
            terms, blocks = diff_tool.planted_spam(html, url)
            if not terms:
                return None
            if blocks:
                excerpt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", " ".join(blocks))).strip()[:200]
            else:
                excerpt = scoring_tool.injected_excerpt(diff_tool.visible_text(html))
            return _SubSpam(urlsplit(url).path or "/", url, terms, len(blocks),
                            diff_tool.outbound_domains(html, url)[:10], excerpt)

        results, cut = await _gather_within([one(u) for u in links], _left(deadline, scan_budget(self.ctx, PAGE_SWEEP_BUDGET_S, QUICK_PAGE_SWEEP_BUDGET_S)))
        if cut:
            note = f"{len(links) - cut} of {len(links)} inner pages read ({cut} not reached in the time budget)"
            # Most pages read: a stated coverage note. Most pages missed: not enough to call the site clean.
            # Deep scan: any unread page means 'retry later', never clean. Quick scan: most pages read is a stated
            # coverage note instead.
            quick_ok = scan_budget(self.ctx, False, True) and cut * 2 <= len(links)
            (sig.coverage if quick_ok else sig.unchecked).append(note)
        sig.page_spam = [r for r in results if r is not None]
        if sig.page_spam:
            await self.step(emit, f"Found planted gambling text on {len(sig.page_spam)} page(s): "
                            + ", ".join(s.name for s in sig.page_spam[:5]))

    def _content_timeout(self) -> float:
        return float(scan_budget(self.ctx, CONTENT_SWEEP_TIMEOUT_S, QUICK_CONTENT_SWEEP_TIMEOUT_S))

    async def _sitemap_pages(self, domain: str, emit: Emitter, sig: _Signals) -> list[str]:
        """Page URLs from the site's own robots.txt and sitemaps (passive: only those public files are read).

        Spam-named entries come first. Spam-named sitemap files are recorded as a signal and never fetched."""
        try:
            read = await asyncio.wait_for(sitemap_tool.read_site(domain), SITEMAP_BUDGET_S)
        except Exception:  # noqa: BLE001 - no sitemap is not evidence either way
            return []
        sig.spam_sitemaps = read.suspicious_sitemaps[:10]
        ranked = sorted(read.urls, key=lambda u: -sitemap_tool.path_score(u).score)
        picked = ranked[: scan_budget(self.ctx, MAX_SITEMAP_PAGES, QUICK_MAX_SITEMAP_PAGES)]
        odd = sum(1 for u in picked if sitemap_tool.path_score(u).score > 0)
        await self.step(
            emit,
            f"Sitemaps: read {len(read.sitemaps)} file(s), {len(read.urls)} page(s) listed, "
            f"{odd} with spam-like names, {len(sig.spam_sitemaps)} spam-named sitemap(s)",
        )
        return picked

    async def _entry_point(self, sig: _Signals, emit: Emitter) -> Finding:
        rules = _rule_rank(sig)
        lines = _signal_lines(sig)
        await self.step(emit, "Ranking likely entry points from all the signals")
        source = "rules"
        ranked = rules
        try:
            res = await self.llm.judge(
                prompts.SYSTEM,
                prompts.build_user(sig.domain, lines),
                schemas.EntryPoints,
                tier="strong",
                purpose="locksmith-entry-points",
                emit=emit,
            )
            if res.ranked:
                ranked = [r.model_dump() for r in sorted(res.ranked, key=lambda r: -r.likelihood)]
                source = "ai"
        except LLMError as e:
            log.warning("locksmith ranking unavailable, using rules: %s", e)
            await self.step(emit, "AI ranking unavailable; using rule-based ranking instead")

        top = ranked[0]
        severity = min(ENTRY_SEVERITY_CAP, round(max(r["likelihood"] for r in ranked) * 100))
        return Finding(
            agent=self.name,
            kind="entry_point",
            severity=severity,
            summary=f"Most likely way in: {top['vector']}.",
            evidence=lines,
            url=f"https://{sig.domain}/",
            data={
                "ranked": ranked,
                "source": source,
                "header_gaps": sig.header_gaps,
                "server": sig.server,
            },
        )

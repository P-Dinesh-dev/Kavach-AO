"""Chameleon: shows one URL to three kinds of visitor and reports cloaking, injected spam or redirect hijacks.

Plain HTTP runs first (Googlebot, Mobile-Google and Desktop views). When a live desktop is
available, each view is also opened in a remote browser for screenshots and JS redirect hops.
An AI judge reads a compact summary; simple rules are the fallback and a sanity check.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, cast
from urllib.parse import unquote, urlparse

from agents.core import BaseAgent, Emitter, Finding
from agents.core.base import scan_budget
from tools.models import Profile

from .prompts import CHAMELEON_SYSTEM, memory_block, verdict_user_prompt
from .schemas import CloakingVerdict

log = logging.getLogger("kavach.chameleon")

BROWSER_PASS_BUDGET_S = 600.0  # Deep scan: the three live desktop views take the time they need
QUICK_BROWSER_PASS_BUDGET_S = 45.0  # Quick scan (< 2 min)
CHAMELEON_BUDGET_S = 900.0
QUICK_CHAMELEON_BUDGET_S = 65.0  # Quick scan: the whole agent, inside the 80 s checker cap
AI_VERDICT_RESERVE_S = 17.0  # kept for the AI judge after the live views

_CLF: Any = None


def _classifier() -> Any:
    """The trained spam classifier, loaded once. None when no model file is installed (tests, fresh setups)."""
    global _CLF
    if _CLF is None:
        try:
            from agents.classifier.predict import SpamClassifier

            clf = SpamClassifier()
            if not clf.load():
                return None
            _CLF = clf
        except Exception as e:  # noqa: BLE001 - advisory only
            log.warning("spam classifier unavailable (%s)", type(e).__name__)
            return None
    return _CLF

# Similarity needed to mention a past spam page in the AI prompt. Measured on 14 Dec: pages from the same spam
# network (rs9 casino, ltyx44) score 0.60-0.70 against each other by title and spam words, so 0.78 found nothing.
# Memory only adds context to the prompt; it never changes the rule-based decision.
RECALL_MIN_SCORE = 0.6
PROFILE_ORDER = ("desktop", "googlebot", "mobile_google")
LABELS = {"desktop": "Desktop", "googlebot": "Googlebot", "mobile_google": "Mobile-Google"}
JUDGE_CHAR_LIMIT = 6000
SPAM_KINDS = frozenset({"cloaking", "injected_spam", "redirect_hijack"})
DIFF_KINDS = SPAM_KINDS  # findings that carry the view diffs in data["diffs"]
MAX_DIFF_HUNKS = 60
FINDING_KIND = {
    "cloaking": "cloaking",
    "injected_spam": "injected_spam",
    "redirect_hijack": "redirect_hijack",
    "unsure": "suspect_url",  # a lead a human should look at, not a confirmed finding
    "clean": "clean",
}


# --- pure helpers -------------------------------------------------------------------------


def normalize_target(target: str) -> str:
    """Accept a bare domain ("example.gov.in") or a URL. A bare domain becomes https://domain/."""
    raw = target.strip()
    if not re.match(r"^https?://", raw, re.I):
        raw = "https://" + raw
    parts = urlparse(raw)
    return parts._replace(path=parts.path or "/").geturl()


def host_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def same_site(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain) or domain.endswith("." + host)


def strip_echoed_path(text: str, url: str) -> str:
    """A soft-404 site may repeat the requested path in its title. Remove those words before the spam scan."""
    path = unquote(urlparse(url).path).strip("/")
    if not path:
        return text
    variants = {path, *(seg for seg in path.split("/") if len(seg) >= 4)}
    for variant in sorted(variants, key=len, reverse=True):
        tokens = [t for t in re.split(r"[-_\s/]+", variant) if t]
        if not tokens:
            continue
        pattern = r"[-_\s]+".join(re.escape(t) for t in tokens)
        text = re.sub(pattern, " ", text, flags=re.I)
    return text


def _http_failed(r: Any) -> bool:
    """True when this view did not answer: timeout, network error, no result, or a 5xx."""
    if r is None or r.timed_out or r.error is not None:
        return True
    return r.status is None or r.status >= 500


def _failure_reason(r: Any) -> str:
    if r is None:
        return "no response"
    if r.timed_out:
        return "timed out"
    if r.error:
        return str(r.error)[:120]
    return f"HTTP {r.status}"


@dataclass
class View:
    profile: str
    status: int | None
    final_url: str
    title: str
    spam_terms: list[str]
    hidden_blocks: list[str]
    outbound: list[str]
    http_chain: list[str]
    http_failed: bool
    failure: str = ""
    browser_hops: list[str] = field(default_factory=list)
    screenshot: str | None = None

    @property
    def full_chain(self) -> list[str]:
        """HTTP redirect chain followed by any extra hops the live browser saw (JS redirects)."""
        seq = list(self.http_chain)
        for url in self.browser_hops:
            if not seq or seq[-1] != url:
                seq.append(url)
        return seq

    @property
    def final_host(self) -> str:
        chain = self.full_chain
        return host_of(chain[-1]) if chain else host_of(self.final_url)


def build_view(profile: str, r: Any, url: str, soft: Any, diff: Any, scoring: Any) -> View:
    if r is None:
        return View(profile, None, "", "", [], [], [], [], True, failure="no response")
    html = r.html or ""
    scan_text = f"{r.title}\n{diff.visible_text(html) if html else ''}"
    if soft is not None and soft.echoes_path:
        scan_text = strip_echoed_path(scan_text, url)
    terms = scoring.page_spam_terms(scan_text) if scan_text.strip() else []
    hidden = list(diff.hidden_spam_blocks(html, r.final_url or url)) if html else []
    outbound = list(diff.outbound_domains(html, r.final_url or url)) if html else []
    chain: list[str] = []
    for h in r.redirect_chain:
        if not chain or chain[-1] != h.url:
            chain.append(h.url)
        # meta-refresh / JS hops are recorded but not followed: keep where they point
        if getattr(h, "via", "http") in ("meta", "js") and h.location and chain[-1] != h.location:
            chain.append(h.location)
    if r.final_url and r.final_url not in chain:
        chain.append(r.final_url)
    failed = _http_failed(r)
    return View(
        profile=profile,
        status=r.status,
        final_url=r.final_url,
        title=r.title,
        spam_terms=list(terms),
        hidden_blocks=hidden,
        outbound=outbound,
        http_chain=chain,
        http_failed=failed,
        failure=_failure_reason(r) if failed else "",
    )


def external_domains(view: View, origin_host: str, is_official: Callable[[str], bool]) -> list[str]:
    return [d for d in view.outbound if d and not same_site(d, origin_host) and not is_official(d)]


@dataclass
class RuleVerdict:
    kind: str
    confidence: float
    explanation: str
    evidence: list[str]
    has_signal: bool  # any spam term, hidden spam block or hijack seen in any view


def detect_all(
    views: dict[str, View], origin_host: str, is_official: Callable[[str], bool], url_score: Callable[[str], Any]
) -> list[RuleVerdict]:
    """Every behaviour the plain-code rules can confirm, strongest first. Empty list = no signal."""
    d, g, m = views["desktop"], views["googlebot"], views["mobile_google"]
    ok_views = [v for v in views.values() if not v.http_failed]
    spam_views = [v for v in ok_views if v.spam_terms]
    hidden_views = [v for v in views.values() if v.hidden_blocks]
    found: list[RuleVerdict] = []

    if g.spam_terms and not d.spam_terms and not g.http_failed and not d.http_failed:
        found.append(RuleVerdict(
            "cloaking", 0.85,
            f"Googlebot sees spam terms ({', '.join(g.spam_terms[:5])}) that the desktop view does not.",
            [f"googlebot spam terms: {', '.join(g.spam_terms[:8])}"], True,
        ))

    m_end = m.full_chain[-1] if m.full_chain else ""
    d_end = d.full_chain[-1] if d.full_chain else ""
    if not m.http_failed and m_end and m_end != d_end:
        m_host = host_of(m_end)
        off_site = bool(m_host) and not same_site(m_host, origin_host) and not is_official(m_host)             and m_host != d.final_host
        try:
            spammy_path = url_score(m_end).score >= 30
        except Exception:
            spammy_path = False
        if off_site or spammy_path:
            why = f"to {m_host}, which is not an official site" if off_site else f"to {m_end}"
            found.append(RuleVerdict(
                "redirect_hijack", 0.85,
                f"Phone visitors arriving from Google are redirected {why}; desktop visitors are not.",
                [f"redirect: {' -> '.join(m.full_chain)}"], True,
            ))

    if d.spam_terms or hidden_views or (len(ok_views) >= 2 and len(spam_views) == len(ok_views)):
        found.append(RuleVerdict(
            "injected_spam", 0.8,
            "Spam terms or hidden spam blocks are present in the page served to normal visitors.",
            [f"{LABELS[v.profile]} spam terms: {', '.join(v.spam_terms[:6])}" for v in spam_views]
            + [f"{LABELS[v.profile]} hidden spam blocks: {len(v.hidden_blocks)}" for v in hidden_views],
            True,
        ))
    return found


def rules_verdict(
    views: dict[str, View], origin_host: str, is_official: Callable[[str], bool],
    url_score: Callable[[str], Any] | None = None,
) -> RuleVerdict:
    """The single strongest rule verdict (kept for the AI cross-check and older callers)."""
    found = detect_all(views, origin_host, is_official, url_score or (lambda _u: _ZERO_SCORE))
    if found:
        return found[0]
    return RuleVerdict(
        "clean", 0.7, "No spam terms, hidden spam blocks, cloaking or off-site redirect in any view.", [], False,
    )


class _ZeroScore:
    score = 0


_ZERO_SCORE = _ZeroScore()


@dataclass
class Decision:
    kind: str  # cloaking | injected_spam | redirect_hijack | clean | unsure
    confidence: float
    explanation: str
    key_evidence: list[str]
    source: str  # "ai" | "rules"
    note: str = ""


def decide(ai: CloakingVerdict | None, rules: RuleVerdict) -> Decision:
    """AI verdict first. Rules override a clean/unsure AI answer when they see spam, and never let
    an AI spam claim stand when the rules found no signal at all."""
    if ai is None:
        return Decision(rules.kind, rules.confidence, rules.explanation, rules.evidence, "rules")
    if ai.kind in ("clean", "unsure") and rules.kind in SPAM_KINDS:
        return Decision(
            rules.kind, rules.confidence, rules.explanation, rules.evidence, "rules",
            note=f"AI judge said {ai.kind}, but the rules found {rules.kind}; trusting the rules.",
        )
    if ai.kind == "clean":
        return Decision("clean", ai.confidence, ai.explanation or rules.explanation, ai.key_evidence, "ai")
    if ai.kind == "unsure" and not rules.has_signal:
        return Decision(
            "clean", rules.confidence, rules.explanation, [], "rules",
            note=f"AI judge was unsure ({ai.explanation[:160]}), but no spam term, hidden block or redirect "
            "was seen in any view; reported clean.",
        )
    if ai.kind in SPAM_KINDS and not rules.has_signal:
        return Decision(
            "unsure", ai.confidence, ai.explanation, ai.key_evidence, "ai",
            note=f"AI judge said {ai.kind}, but the rules found no spam terms, hidden blocks or redirects; marked unsure.",
        )
    if ai.kind in SPAM_KINDS:
        return Decision(ai.kind, ai.confidence, ai.explanation, ai.key_evidence, "ai")
    return Decision("unsure", ai.confidence, ai.explanation, ai.key_evidence, "ai")


def severity_for(kind: str, views: dict[str, View]) -> int:
    if kind == "cloaking":
        return min(95, 80 + 3 * len(views["googlebot"].spam_terms))
    if kind == "redirect_hijack":
        return min(95, 85 + 2 * len(views["mobile_google"].spam_terms))
    if kind == "injected_spam":
        terms = {t for v in views.values() for t in v.spam_terms}
        links = {d for v in views.values() for d in v.outbound}
        return min(90, 70 + 2 * len(terms) + 2 * min(len(links), 5))
    if kind == "unsure":
        return 35
    return 0


def _view_diffs(results: dict[str, Any], diff: Any) -> list[dict[str, Any]]:
    """Sentence diffs of Googlebot and Mobile-Google against the Desktop view (empty when Desktop has no HTML)."""
    from tools.textdiff import view_diff

    desktop = results.get("desktop")
    if desktop is None or not desktop.html:
        return []
    desktop_text = diff.visible_text(desktop.html)
    out: list[dict[str, Any]] = []
    for p in ("googlebot", "mobile_google"):
        other = results.get(p)
        if other is None or not other.html:
            continue
        out.append(
            view_diff(
                desktop_text,
                diff.visible_text(other.html),
                a_label=LABELS["desktop"],
                b_label=LABELS[p],
                max_lines=MAX_DIFF_HUNKS,
            )
        )
    return out


def _clean_excerpt(block: str, limit: int) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", block)).strip()[:limit]


def judge_payload(url: str, views: dict[str, View], comparisons: dict[str, Any], soft: Any) -> str:
    """Compact JSON for the AI judge. Shrinks itself until it fits the character budget."""
    budget = JUDGE_CHAR_LIMIT - len(verdict_user_prompt(""))

    def build(excerpt: int, items: int) -> str:
        views_json = {}
        for p in PROFILE_ORDER:
            v = views[p]
            views_json[LABELS[p]] = {
                "status": v.status,
                "failed": v.http_failed,
                "final_host": v.final_host,
                "title": v.title[:160],
                "redirect_chain": v.full_chain[-6:] if len(v.full_chain) > 1 else [],
                "spam_terms": v.spam_terms[:items + 4],
                "hidden_blocks": len(v.hidden_blocks),
                "hidden_excerpt": [_clean_excerpt(b, excerpt) for b in v.hidden_blocks[:items]],
                "outbound_domains": v.outbound[:items + 4],
            }
        payload = {
            "url": url,
            "soft404": {
                "site_echoes_requested_paths": bool(soft and soft.echoes_path),
                "site_returns_200_for_nonsense_paths": bool(soft and soft.is_soft404),
            },
            "similarity_to_desktop": {LABELS[p]: round(c.similarity, 2) for p, c in comparisons.items()},
            "views": views_json,
        }
        return json.dumps(payload, ensure_ascii=False)

    for excerpt, items in ((200, 3), (80, 2), (40, 1)):
        text = build(excerpt, items)
        if len(text) <= budget:
            return text
    return build(20, 0)[:budget]


# --- agent --------------------------------------------------------------------------------


class ChameleonAgent(BaseAgent):
    name = "chameleon"

    async def run(self, target: str, emit: Emitter) -> list[Finding]:
        from tools import diff, http, scoring

        url = normalize_target(target)
        host = host_of(url)
        self._deadline = time.monotonic() + scan_budget(self.ctx, CHAMELEON_BUDGET_S, QUICK_CHAMELEON_BUDGET_S)

        await self.step(emit, f"Fetching {url} as Googlebot, Mobile-Google and Desktop visitors in parallel")
        fetched, soft = await asyncio.gather(http.fetch_all_profiles(url), self._soft404(host, emit))
        results = {p: fetched.get(cast(Profile, p)) for p in PROFILE_ORDER}

        if all(_http_failed(r) for r in results.values()):
            return [self._unreachable(url, host, results)]

        await self.step(emit, "Scanning each view for spam terms and hidden spam blocks")
        views = {p: build_view(p, results[p], url, soft, diff, scoring) for p in PROFILE_ORDER}

        await self.step(emit, "Comparing the Googlebot and Mobile-Google views with the Desktop view")
        comparisons = self._compare(results, diff)

        await self._browser_pass(url, views, emit)

        memory_text = await self._memory_context(host, views, emit)
        ai = await self._ai_verdict(judge_payload(url, views, comparisons, soft), emit, memory_text)
        detected = detect_all(views, host, scoring.is_official, scoring.url_score)
        rules = rules_verdict(views, host, scoring.is_official, scoring.url_score)
        decision = decide(ai, rules)
        findings = [self._finding(url, host, views, comparisons, soft, ai, rules, decision, scoring.is_official)]
        if decision.kind in SPAM_KINDS:
            for extra in detected:
                if extra.kind == decision.kind:
                    continue
                extra_decision = Decision(extra.kind, extra.confidence, extra.explanation, extra.evidence, "rules")
                findings.append(
                    self._finding(url, host, views, comparisons, soft, ai, extra, extra_decision, scoring.is_official)
                )
        diffs = _view_diffs(results, diff)
        for f in findings:
            if f.kind in DIFF_KINDS and diffs:
                f.data["diffs"] = diffs  # what Googlebot and Mobile-Google show that the desktop view does not
        scores = await self._classify(results, diff, emit)
        if scores:
            for f in findings:
                f.data["classifier"] = scores  # the trained EN/HI/TE model's view of each visitor's page
        return findings

    async def _classify(self, results: dict[str, Any], diff: Any, emit: Emitter) -> dict[str, Any]:
        """Score each view's visible text with the trained spam classifier (R2). A second, measured opinion
        next to the rules and the AI judge; it never changes the verdict. {} when no model is installed."""
        clf = _classifier()
        if clf is None:
            return {}
        out: dict[str, Any] = {}
        for profile in PROFILE_ORDER:
            r = results.get(profile)
            html = getattr(r, "html", "") or ""
            if not html:
                continue
            try:
                text = diff.visible_text(html)
                pred = await asyncio.to_thread(clf.predict, text[:20000])
            except Exception as e:  # noqa: BLE001 - the classifier is advisory
                log.warning("classifier failed on %s view (%s)", profile, type(e).__name__)
                continue
            if pred:
                out[profile] = {
                    "p_spam": round(float(pred["p_spam"]), 3),
                    "label": pred["label"],
                    "lang": pred.get("lang"),
                    "top_terms": [t for t, _ in (pred.get("top_terms") or [])][:5],
                }
        if out:
            gb = out.get("googlebot") or next(iter(out.values()))
            await self.step(
                emit,
                f"Classifier ({gb.get('lang') or '?'}): Googlebot view p(spam)={gb['p_spam']:.2f}, "
                + ", ".join(f"{LABELS[p]} {v['p_spam']:.2f}" for p, v in out.items() if p != "googlebot"),
            )
        return out

    async def _soft404(self, host: str, emit: Emitter) -> Any:
        from tools import soft404

        await self.step(emit, f"Checking how {host} answers a made-up page, to rule out soft-404 echoes")
        try:
            return await soft404.check(host)
        except Exception as e:  # a failed soft-404 probe only loses the echo check
            await self.step(emit, f"Soft-404 check skipped ({type(e).__name__})")
            return None

    def _compare(self, results: dict[str, Any], diff: Any) -> dict[str, Any]:
        out: dict[str, Any] = {}
        desktop = results.get("desktop")
        if desktop is None or not desktop.html:
            return out
        for p in ("googlebot", "mobile_google"):
            other = results.get(p)
            if other is not None and other.html:
                out[p] = diff.compare(desktop, other)
        return out

    async def _browser_pass(self, url: str, views: dict[str, View], emit: Emitter) -> None:
        browser = self.ctx.browser
        live = False
        if browser is not None:
            try:
                live = await browser.available()
            except Exception:
                live = False
        if not live or browser is None:
            await self.step(emit, "Live desktop offline: using plain HTTP only")
            return
        # Leave room for the AI verdict after the live views (whole scan < 2 min).
        own = getattr(self, "_deadline", time.monotonic() + CHAMELEON_BUDGET_S) - AI_VERDICT_RESERVE_S
        deadline = min(time.monotonic() + scan_budget(self.ctx, BROWSER_PASS_BUDGET_S, QUICK_BROWSER_PASS_BUDGET_S), own)
        for profile in PROFILE_ORDER:
            label = LABELS[profile]
            left = deadline - time.monotonic()
            if left < 5:
                await self.step(emit, f"{label} live view skipped (scan time budget); keeping the HTTP result")
                continue
            await self.step(emit, f"Opening the page as {label} in a live desktop")

            async def visit(profile: str = profile) -> None:
                async with browser.session("chameleon", emit, cast(Profile, profile)) as session:
                    hops = await session.goto(url)
                    views[profile].browser_hops = [h.url for h in hops]
                    await session.scroll(240)
                    views[profile].screenshot = await session.screenshot(f"chameleon-{profile}")

            try:
                await asyncio.wait_for(visit(), left)
            except Exception as e:  # keep the HTTP result for this view
                await self.step(emit, f"{label} live view failed ({type(e).__name__}); keeping the HTTP result")

    async def _memory_context(self, host: str, views: dict[str, View], emit: Emitter) -> str:
        """Earlier scans of this site and similar spam pages elsewhere, for the AI prompt only.
        Silent when there is no memory or nothing relevant; any failure is logged and ignored."""
        memory = self.ctx.extra.get("memory")
        if memory is None:
            return ""
        try:
            history = await memory.about(host, limit=5)
            title = (views["googlebot"].title or views["desktop"].title or "").strip()
            terms = sorted({t for v in views.values() for t in v.spam_terms})
            query = " ".join([title, *terms]).strip()
            similar = await memory.recall(query, kind="spam_page", exclude_subject=host, k=3, min_score=RECALL_MIN_SCORE) if query else []
        except Exception as e:  # noqa: BLE001 - memory is optional context
            log.warning("memory lookup skipped (%s)", type(e).__name__)
            return ""
        if not history and not similar:
            return ""

        def day(iso: str) -> str:
            try:
                return datetime.fromisoformat(iso).strftime("%d %b").lstrip("0")
            except ValueError:
                return "an earlier scan"

        flagged = [m for m in history if m.kind == "spam_page" or "verdict red" in m.content]
        parts: list[str] = []
        if flagged:
            parts.append(f"this site was flagged before on {day(flagged[0].last_seen)}")
        elif history:
            parts.append(f"Kavach checked this site before on {day(history[0].last_seen)}")
        hosts = sorted({m.subject for m in similar})
        if similar:
            parts.append(f"{len(similar)} similar spam page(s) seen on other sites ({', '.join(hosts[:3])})")
        await self.step(emit, "Memory: " + "; ".join(parts), similar=len(similar), history=len(history))
        return memory_block(
            [f"{day(m.last_seen)}: {m.content[:160]}" for m in history[:3]],
            [f"{m.subject}: {m.content[:160]}" for m in similar],
        )

    async def _ai_verdict(self, payload: str, emit: Emitter, memory_text: str = "") -> CloakingVerdict | None:
        await self.step(emit, "Asking the AI judge whether the three views differ in a suspicious way")
        try:
            return await self.llm.judge(
                CHAMELEON_SYSTEM,
                verdict_user_prompt(payload, memory_text),
                CloakingVerdict,
                tier="strong",
                purpose="chameleon verdict",
                emit=emit,
            )
        except Exception as e:  # any model failure falls back to the rules
            await self.step(emit, f"AI judge unavailable ({type(e).__name__}): using the rule-based verdict")
            return None

    def _unreachable(self, url: str, host: str, results: dict[str, Any]) -> Finding:
        reasons = {LABELS[p]: _failure_reason(r) if r is not None else "no response" for p, r in results.items()}
        return Finding(
            agent=self.name,
            kind="retry_later",
            severity=0,
            summary=f"{host} did not answer any visitor view (timeouts or network errors). "
            "Retry later; this is not a clean result.",
            evidence=[f"{label}: {reason}" for label, reason in reasons.items()],
            url=url,
            data={"profiles": reasons},
        )

    def _finding(
        self,
        url: str,
        host: str,
        views: dict[str, View],
        comparisons: dict[str, Any],
        soft: Any,
        ai: CloakingVerdict | None,
        rules: RuleVerdict,
        decision: Decision,
        is_official: Callable[[str], bool],
    ) -> Finding:
        failed = [LABELS[p] for p, v in views.items() if v.http_failed]
        ok_count = len(views) - len(failed)
        data: dict[str, Any] = {
            "profiles": {
                p: {
                    "status": v.status,
                    "final_url": v.final_url,
                    "title": v.title[:200],
                    "spam_terms": v.spam_terms,
                    "hidden_blocks": len(v.hidden_blocks),
                    "screenshot": v.screenshot,
                }
                for p, v in views.items()
            },
            "ai": ai.model_dump() if ai is not None else None,
            "rules": {"kind": rules.kind, "confidence": rules.confidence, "explanation": rules.explanation},
            "decision": {
                "kind": decision.kind,
                "source": decision.source,
                "confidence": decision.confidence,
                "note": decision.note,
            },
            "soft404": {
                "echoes_path": bool(soft and soft.echoes_path),
                "is_soft404": bool(soft and soft.is_soft404),
            },
            "similarity": {LABELS[p]: round(c.similarity, 3) for p, c in comparisons.items()},
        }

        if decision.kind == "clean" and failed:
            # A missing view means cloaking cannot be ruled out. Never report that as clean.
            return Finding(
                agent=self.name,
                kind="retry_later",
                severity=0,
                summary=f"Only {ok_count} of 3 visitor views loaded for {host} ({', '.join(failed)} failed). "
                "Cannot call it clean; retry later.",
                url=url,
                data=data,
            )

        blocked = [LABELS[p] for p, v in views.items() if v.status in (401, 403, 429)]
        if blocked:
            data["blocked_views"] = blocked
        if decision.kind == "clean" and len(blocked) == len(views):
            # Every view got a refusal page, so nothing of the real site was seen. Never call that clean.
            codes = sorted({str(v.status) for v in views.values()})
            return Finding(
                agent=self.name,
                kind="retry_later",
                severity=0,
                summary=f"{host} refused every visitor view (HTTP {', '.join(codes)}), so none of its pages "
                "could be checked. Cannot call it clean; retry later.",
                url=url,
                data=data,
            )
        if decision.kind == "clean" and blocked:
            summary = (
                f"No cloaking, injected spam or hijacking found on {host}. The site refused the "
                f"{' and '.join(blocked)} view (HTTP {views[[p for p in views if LABELS[p] in blocked][0]].status}), "
                "so spam shown only to that visitor type could not be checked."
            )
        elif decision.kind == "clean":
            summary = f"No cloaking, injected spam or hijacking found on {host} (3 of 3 visitor views checked)."
        elif decision.kind == "cloaking":
            summary = f"Googlebot is shown spam on {host} that normal visitors do not see (cloaking)."
        elif decision.kind == "redirect_hijack":
            chain = views["mobile_google"].full_chain
            summary = (
                f"Phone visitors arriving from Google are redirected from {host} to "
                f"{chain[-1] if chain else views['mobile_google'].final_host}."
            )
        elif decision.kind == "injected_spam":
            summary = f"Spam words or hidden links are injected into {host}."
        else:
            summary = f"Possible spam on {host}, but the evidence is not conclusive; a person should check it."

        return Finding(
            agent=self.name,
            kind=FINDING_KIND[decision.kind],
            severity=severity_for(decision.kind, views),
            summary=summary,
            evidence=self._evidence(views, host, decision, is_official),
            url=url,
            data=data,
        )

    def _evidence(
        self, views: dict[str, View], host: str, decision: Decision, is_official: Callable[[str], bool]
    ) -> list[str]:
        evidence: list[str] = [s for p in PROFILE_ORDER if (s := views[p].screenshot)]
        for p in PROFILE_ORDER:
            chain = views[p].full_chain
            if len(chain) > 1:
                evidence.append("redirect: " + " -> ".join(chain))
        if decision.kind in SPAM_KINDS:
            for p in PROFILE_ORDER:
                v = views[p]
                if v.spam_terms or v.hidden_blocks:
                    for dom in external_domains(v, host, is_official)[:5]:
                        line = f"outbound link: https://{dom}/"
                        if line not in evidence:
                            evidence.append(line)
        evidence.extend(e[:200] for e in decision.key_evidence[:5])
        return evidence[:30]

"""Rule-based, explainable risk score for one scan. No LLM is involved.

Rules (see `risk_score`):
- Confirming findings set the base: the highest severity among them.
- Each extra independent confirming agent adds AGENT_BONUS, capped at 100.
- Weak kinds (ownership tokens, outdated software, entry points) are visible
  but cannot make a site red on their own: alone they are capped at WEAK_ONLY_CAP.
- Findings that are not evidence of compromise (suspect_url, report, clean,
  retry_later) are never scored.
- green needs at least one checker that returned `clean`; if no checker
  finished, the result is unknown.
"""

from __future__ import annotations

from collections.abc import Iterable

from agents.core import Finding, Verdict

CONFIRMING_KINDS = frozenset(
    {
        "cloaking",
        "injected_spam",
        "redirect_hijack",
        "indexed_spam",  # only when the page is still live, see _category
        "dangling_subdomain",
        "suspicious_subdomain",
    }
)
WEAK_KINDS = frozenset({"ownership_token", "outdated_software", "entry_point"})
UNSCORED_KINDS = frozenset({"suspect_url", "report", "clean", "retry_later"})

AGENT_BONUS = 5
WEAK_ONLY_CAP = 69
RED_FROM = 70
AMBER_FROM = 35


def _category(f: Finding) -> str | None:
    """'confirm', 'weak', or None (not scored)."""
    if f.kind == "indexed_spam":
        # Search snippets can be stale. Count them only when the page is still live.
        # Librarian marks liveness per page (data["pages"][i]["live"]); a top-level flag also counts.
        pages = f.data.get("pages") or []
        live = bool(f.data.get("live")) or any(isinstance(p, dict) and p.get("live") for p in pages)
        return "confirm" if live else None
    if f.kind in CONFIRMING_KINDS:
        return "confirm"
    if f.kind in UNSCORED_KINDS:
        return None
    # Weak kinds, and any kind not listed yet (e.g. lookalike_domain): amber at most.
    return "weak"


def _headline(level: str, target: str, weak_only: bool = False) -> str:
    if level == "red":
        return f"{target} is showing gambling or scam content to visitors or search engines."
    if level == "amber" and weak_only:
        return (f"No hacked content was found on {target}, but it has security weaknesses "
                "the administrator should fix soon.")
    if level == "amber":
        return f"{target} shows signs of hacking that the site administrator should check soon."
    if level == "green":
        return f"No signs of hacking were found on {target} in the checks that finished."
    return f"We could not finish checking {target}; the checks should be run again later."


def risk_score(target: str, findings: Iterable[Finding]) -> Verdict:
    items = list(findings)
    confirm = [f for f in items if _category(f) == "confirm"]
    weak = [f for f in items if _category(f) == "weak"]
    clean_agents = {f.agent for f in items if f.kind == "clean"}

    if confirm:
        agents = {f.agent for f in confirm}
        top = max(f.severity for f in [*confirm, *weak])
        score = min(100, top + AGENT_BONUS * (len(agents) - 1))
    elif weak:
        score = min(WEAK_ONLY_CAP, max(f.severity for f in weak))
    else:
        score = 0

    if score >= RED_FROM:
        level = "red"
    elif score >= AMBER_FROM:
        level = "amber"
    elif clean_agents:
        level = "green"
    else:
        level = "unknown"

    return Verdict(
        target=target,
        risk_score=score,
        level=level,  # type: ignore[arg-type]
        headline=_headline(level, target, weak_only=not confirm),
        findings=items,
    )

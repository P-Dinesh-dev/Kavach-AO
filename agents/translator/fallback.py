"""Deterministic English report, used when the LLM is unavailable. Also supplies the
candidate fix steps that the LLM prompt is given.

Named `fallback.py` (not `templates.py`) so it does not clash with the `templates/` folder.
"""

from __future__ import annotations

from datetime import UTC, datetime

from agents.core import Finding, Verdict

HEADINGS = ("What we found", "Why it matters", "What to do now", "How to report")

COMPROMISE_KINDS = frozenset({"cloaking", "injected_spam", "redirect_hijack", "indexed_spam"})
DOMAIN_KINDS = frozenset({"dangling_subdomain", "suspicious_subdomain"})

_WHY_BAD = (
    "Visitors to this site, including citizens looking for official services, can be sent to "
    "gambling or scam pages without knowing it. Google may warn users about the site or remove "
    "it from search results until it is cleaned."
)
_WHY_GREEN = (
    "No hacking signs were found in the checks that finished, so nothing urgent needs fixing. "
    "Keep the software updated and check again after any change to the site."
)
_WHY_UNKNOWN = (
    "The checks could not finish, so we cannot yet say whether the site is clean. "
    "Nothing has been confirmed either way."
)


def fix_steps(findings: list[Finding]) -> list[str]:
    """Plain-English fix steps tailored to the kinds present, in the order they should be done."""
    kinds = {f.kind for f in findings}
    steps: list[str] = []
    compromised = bool(kinds & (COMPROMISE_KINDS | DOMAIN_KINDS))
    if compromised:
        steps.append(
            "Change the admin, hosting, FTP or SSH and database passwords, delete any admin user "
            "you do not recognise, and rotate any API keys."
        )
    if kinds & COMPROMISE_KINDS:
        steps.append(
            "Look through the site's files and database for pages, scripts or links you did not "
            "add, especially words such as slot, togel, judi, casino or rummy. Keep a copy, then remove them."
        )
        steps.append(
            "Check .htaccess, wp-config.php and the theme's functions.php (or the main files of your "
            "CMS) for code you did not add, and restore them from a clean backup."
        )
    if "ownership_token" in kinds or "indexed_spam" in kinds:
        steps.append(
            "In Google Search Console, remove any owner you do not recognise, and delete any "
            "unfamiliar google...html verification files from the website's main folder."
        )
    if kinds & DOMAIN_KINDS:
        steps.append(
            "Ask your DNS or hosting provider to delete subdomain records that point to services "
            "you no longer use, and remove any subdomain you do not recognise."
        )
    if "outdated_software" in kinds or "entry_point" in kinds:
        steps.append(
            "Update the CMS, plugins and theme to their latest versions, and delete the ones you do not use."
        )
    if kinds & COMPROMISE_KINDS:
        steps.append(
            "After cleaning, ask Google to review the site: open Search Console, go to Security and "
            "Manual Actions, and request a review."
        )
    return steps


def fallback_report(site: str, verdict: Verdict, findings: list[Finding]) -> str:
    """Plain English report with exactly the HEADINGS, built from the findings only."""
    checked = datetime.now(UTC).strftime("%d %B %Y")
    level = verdict.level
    lines: list[str] = [HEADINGS[0]]
    lines.append(f"Website: {site}")
    lines.append(f"Overall result: {level.upper()} (risk {verdict.risk_score} out of 100). {verdict.headline}")
    for f in findings:
        if f.kind == "report":
            continue
        if f.kind == "retry_later":
            lines.append(f"- Could not finish checking ({f.agent}). Try again later.")
        elif f.kind == "clean":
            lines.append(f"- Checked by {f.agent}: no problems found.")
        else:
            address = f" Address: {f.url}." if f.url else ""
            lines.append(f"- {f.summary}{address}")
    lines.append("")

    lines.append(HEADINGS[1])
    lines.append({"red": _WHY_BAD, "amber": _WHY_BAD, "green": _WHY_GREEN}.get(level, _WHY_UNKNOWN))
    lines.append("")

    lines.append(HEADINGS[2])
    if level in ("red", "amber"):
        steps = fix_steps(findings) or ["Ask a web developer to review the site and check it again."]
        lines.extend(f"{i}. {step}" for i, step in enumerate(steps, start=1))
    elif level == "green":
        lines.append("No action is needed now. Check the site again after any update.")
    else:
        lines.append("Run the check again later.")
    lines.append("")

    lines.append(HEADINGS[3])
    if level in ("red", "amber"):
        lines.append(
            "Report this to CERT-In at incident@cert-in.org.in. Give them the website address, the "
            f"date checked ({checked}) and the screenshots from this report. Kavach can also prepare "
            "an evidence pack with a draft email for you to review before you send it."
        )
    else:
        lines.append(
            "No report is needed now. If you see unfamiliar pages or links on the site, report them "
            "to CERT-In at incident@cert-in.org.in."
        )
    return "\n".join(lines).strip() + "\n"

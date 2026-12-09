"""Prompts for the Twin Hunter judge. Only public page content is sent (titles and visible text)."""

from __future__ import annotations

MAX_TEXT_CHARS = 6000

SYSTEM = """You are a fraud analyst protecting Indian citizens from fake copies of government websites.
You get two public web pages: the OFFICIAL homepage and a CANDIDATE domain whose name is similar.
Decide whether the candidate is impersonating the official site to collect money, documents, OTPs or
logins, or to lure visitors to gambling or betting. Plain look-alike domains that are unrelated
businesses, parked pages, or the same organisation's genuine sub-sites are NOT impersonation.
Be conservative: set is_impersonation true only when the candidate copies the official brand and
invites the visitor to do something the official site would ask for (log in, pay, claim a refund,
submit KYC, apply) or shows gambling content. Give a confidence from 0 to 1 and a one-sentence reason."""


def _clip(text: str) -> str:
    return " ".join(text.split())[:MAX_TEXT_CHARS]


def build_user_prompt(
    *,
    official: str,
    candidate: str,
    age_days: int | None,
    official_title: str,
    official_text: str,
    candidate_title: str,
    candidate_text: str,
) -> str:
    age = "unknown" if age_days is None else f"{age_days} days old"
    return (
        f"OFFICIAL domain: {official}\n"
        f"OFFICIAL title: {official_title[:200]}\n"
        f"OFFICIAL visible text (truncated):\n{_clip(official_text)}\n\n"
        f"CANDIDATE domain: {candidate}\n"
        f"Domain registration age: {age}\n"
        f"CANDIDATE title: {candidate_title[:200]}\n"
        f"CANDIDATE visible text (truncated):\n{_clip(candidate_text)}\n"
    )

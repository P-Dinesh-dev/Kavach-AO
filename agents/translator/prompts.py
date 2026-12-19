"""Prompts for the Translator. Only our own findings are sent to the model, never page content beyond
the short summaries the checkers already wrote."""

from __future__ import annotations

from agents.core import Finding, Verdict

from .fallback import HEADINGS, fix_steps

MAX_PROMPT_CHARS = 6000

ENGLISH_SYSTEM = f"""You write a short security note for the administrator of an Indian government or college website. The reader is NOT technical.

Rules:
- Plain English and short sentences. If you must use a technical term, explain it in a few words (for example: "redirect: visitors are silently sent to another site").
- Use exactly these four headings, each on its own line, in this order: {" / ".join(HEADINGS)}
- Under "What we found": one bullet per finding, using only the facts given. Do not add facts. When the facts include
  "Most likely way in", "Where the malicious code most likely is" and "Why it stayed hacked", add them as the last
  bullets, keeping "most likely" (only the site's own server logs can confirm the way in).
- Never write our internal labels: no agent names (Chameleon, Librarian, Locksmith, Victim Simulator, Hunter, Translator) and no finding codes in brackets (such as [indexed_spam] or retry_later). Describe what was checked instead, for example "a check of how the page looks to Google and to visitors".
- Put the problems first. A check that found nothing on one page goes after them, worded so it does not read as "the site is fine" (for example: "the home page looked normal to visitors, but ..."). A check that could not finish should be described as "could not be completed; it will be retried".
- Under "Why it matters": say that citizens can be sent to gambling or scam sites and that Google may flag or remove the site.
- Under "What to do now": a numbered list (1., 2., 3.). Keep the candidate steps that fit the findings, in the order given, and rewrite them in plain words.
- Under "How to report": CERT-In at incident@cert-in.org.in, with the website address, the date checked and the screenshots.
- Never tell the reader to open, click or download anything from the suspicious pages. Refer to gambling sites by domain only.
- If the overall result is green or unknown, say so plainly. Never say the site is safe.
- No greetings, no emoji, no markdown tables. At most 450 words."""

TELUGU_SYSTEM = (
    "You translate an English security note into Telugu (te-IN) for a non-technical website administrator. "
    "Keep the meaning of the headings (Telugu wording is fine), keep the numbered list, and keep all URLs, "
    "email addresses, domain names and the words CERT-In, Google and Search Console unchanged. "
    "Output only the Telugu translation."
)


def _digest(site: str, verdict: Verdict, findings: list[Finding]) -> str:
    lines = [
        f"Website: {site}",
        f"Overall result: {verdict.level.upper()} (risk {verdict.risk_score} out of 100)",
        f"Headline: {verdict.headline}",
        "Findings:",
    ]
    for f in findings:
        if f.kind == "report":
            continue
        if f.kind == "root_cause":
            rc = f.data or {}
            lines.append(f"- Type of compromise: {rc.get('compromise_label')}")
            for c in (rc.get("entry") or [])[:2]:
                lines.append(f"- Most likely way in ({c.get('confidence')} confidence): {c.get('vector')}: {c.get('detail')}")
            for loc in (rc.get("malware_location") or [])[:2]:
                lines.append(f"- Where the malicious code most likely is: {loc}")
            for why in (rc.get("why_unfixed") or [])[:3]:
                lines.append(f"- Why it stayed hacked: {why}")
            continue
        url = f" | address: {f.url}" if f.url else ""
        lines.append(f"- [{f.kind}] {f.agent}: {f.summary}{url}")
    steps = fix_steps(findings)
    if steps:
        lines.append("Candidate fix steps (keep the relevant ones, in this order):")
        lines.extend(f"- {s}" for s in steps)
    text = "\n".join(lines)
    return text[:MAX_PROMPT_CHARS]


def english_prompt(site: str, verdict: Verdict, findings: list[Finding]) -> tuple[str, str]:
    """(system, user) for the streamed English report."""
    return ENGLISH_SYSTEM, _digest(site, verdict, findings)

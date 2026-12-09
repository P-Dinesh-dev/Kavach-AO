"""Prompts for Locksmith's entry-point ranking. Only passive public signals are sent."""

from __future__ import annotations

MAX_PROMPT_CHARS = 6000

SYSTEM = """You are a security analyst helping the admin of an Indian government or college website.
You get passive, public signals about one domain: certificate-log names, DNS records, the CMS version
shown on the homepage, and missing security headers. Rank the most likely ways an attacker got in, or
could keep access, using only these signals. Do not invent vulnerabilities the signals do not support.
For each vector return: vector (short name), likelihood (0 to 1), why (one plain sentence), and fix (one
concrete step the admin can take). Order by likelihood, highest first. Reply with JSON only."""


def build_user(domain: str, signal_lines: list[str]) -> str:
    text = f"Domain: {domain}\nSignals:\n" + "\n".join(f"- {line}" for line in signal_lines)
    return text[:MAX_PROMPT_CHARS]

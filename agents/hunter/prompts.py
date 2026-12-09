"""Prompts for Hunter's AI judge. Only public search data (title, snippet, URL) is sent."""

from __future__ import annotations

MAX_PROMPT_CHARS = 6000

SYSTEM = """You judge search results for hacked Indian government, college and research websites.
Spam means: gambling or betting (satta, matka, togel, slot, casino, rummy, teen patti, aviator),
or a fake "App Store" or "Free Android Game" page pushing gambling apps, sitting on an official site.
A normal government or college page is NOT spam, even if it mentions sports or games in passing.
For each candidate return:
- is_spam: true only if the page text shows gambling or betting spam.
- confidence: 0 to 1.
- pivot_phrase: one distinctive sentence or template phrase copied word for word from the snippet or
  title that a spammer would reuse on other sites (at most 80 characters), or null.
Do not invent text. Reply with JSON only."""


def build_user(rows: list[dict]) -> str:
    """rows: dicts with url, title, snippet, rule_score, reasons. Truncated to MAX_PROMPT_CHARS."""
    parts = ["Candidate pages (public search data only):"]
    total = len(parts[0])
    for i, row in enumerate(rows, 1):
        block = (
            f"[{i}] url: {row['url']}\n"
            f"    title: {str(row.get('title', ''))[:200]}\n"
            f"    snippet: {str(row.get('snippet', ''))[:300]}\n"
            f"    rule_score: {row.get('rule_score', 0)}\n"
            f"    reasons: {'; '.join(row.get('reasons', []))[:200]}"
        )
        if total + len(block) > MAX_PROMPT_CHARS:
            break
        parts.append(block)
        total += len(block)
    return "\n".join(parts)

"""Sentence-level diff of the visible text of two views of one page (for example Desktop vs Googlebot).

Pure and offline. The output is bounded so it can sit in a finding's data: at most `max_lines` hunks and
lists, and every string is cut to MAX_STR_CHARS. Spam terms are found in the lines that only the second
view has, using the same scoring rules as the rest of Kavach.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from tools.scoring import page_spam_terms

MAX_COMPARE_CHARS = 20_000
MAX_STR_CHARS = 300
MAX_PIECE_CHARS = 200
DEFAULT_MAX_LINES = 60
_SPLIT = re.compile(r"(?<=[.!?\u0964])\s+|\s*[|\u2022\u00b7]\s*|\n+")


def _pieces(text: str) -> list[str]:
    """Sentences, with runs longer than MAX_PIECE_CHARS cut at word boundaries so one change does not
    make a whole page look new."""
    out: list[str] = []
    for part in _SPLIT.split(text[:MAX_COMPARE_CHARS]):
        part = part.strip()
        while len(part) > MAX_PIECE_CHARS:
            cut = part.rfind(" ", 0, MAX_PIECE_CHARS)
            cut = cut if cut > 0 else MAX_PIECE_CHARS
            out.append(part[:cut].strip())
            part = part[cut:].strip()
        if part:
            out.append(part)
    return out


def _clip(text: str) -> str:
    return text if len(text) <= MAX_STR_CHARS else text[: MAX_STR_CHARS - 1] + "\u2026"


def _unique(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _select(ops: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Keep changed hunks first, then equal context, in page order, up to `limit`."""
    if len(ops) <= limit:
        return ops
    changed = [i for i, h in enumerate(ops) if h["op"] != "equal"][:limit]
    keep = set(changed)
    for i in range(len(ops)):
        if len(keep) >= limit:
            break
        keep.add(i)
    return [ops[i] for i in sorted(keep)]


def view_diff(
    a_text: str,
    b_text: str,
    *,
    a_label: str,
    b_label: str,
    max_lines: int = DEFAULT_MAX_LINES,
) -> dict[str, Any]:
    """Compact diff of visible text: how alike the two views are, what only B shows, and spam words in B's additions.

    similarity: SequenceMatcher ratio over sentences (1.0 when the texts are identical or both empty).
    added / removed: distinct sentences that appear only in B / only in A.
    hunks: opcodes over the sentence lists (equal|insert|delete|replace), changed ones kept first.
    """
    limit = max(0, max_lines)
    a_parts = _pieces(a_text)
    b_parts = _pieces(b_text)
    matcher = SequenceMatcher(None, a_parts, b_parts, autojunk=False)
    similarity = 1.0 if not a_parts and not b_parts else round(matcher.ratio(), 4)

    a_set = set(a_parts)
    b_set = set(b_parts)
    added = _unique([s for s in b_parts if s not in a_set])
    removed = _unique([s for s in a_parts if s not in b_set])

    hunks = [
        {
            "op": tag,
            "a": _clip("\n".join(a_parts[i1:i2])),
            "b": _clip("\n".join(b_parts[j1:j2])),
        }
        for tag, i1, i2, j1, j2 in matcher.get_opcodes()
    ]
    spam = page_spam_terms(" ".join(added)) if added else []

    return {
        "a": a_label,
        "b": b_label,
        "similarity": similarity,
        "added": [_clip(s) for s in added[:limit]],
        "removed": [_clip(s) for s in removed[:limit]],
        "hunks": _select(hunks, limit),
        "spam_terms_added": spam[:limit],
    }

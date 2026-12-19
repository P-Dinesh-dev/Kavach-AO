"""Text normalisation and script detection for the classifier.

Two views of every page are used on purpose:

* `canonical(text)`: Unicode NFKC, lower-case, zero-width characters removed, whitespace collapsed.
  This is the readable text.
* `folded(text)`: the canonical text with common leetspeak digits/symbols and Latin look-alike
  letters from other scripts (Cyrillic, Greek) mapped back to Latin. Spam writers use these to dodge
  keyword filters ("sl0t", "s\u0430tta" with a Cyrillic a), so the folded view is kept as a separate
  signal instead of replacing the original.

`model_text(text)` joins both views. Devanagari and Telugu text is left alone by the folding, so the
same n-grams work across scripts.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from typing import Literal

Script = Literal["en", "hi", "te", "mixed"]

# Zero-width characters: U+200B-U+200D and U+FEFF as specified, plus word joiner U+2060 and soft hyphen U+00AD,
# which are used the same way by obfuscated spam.
ZERO_WIDTH_CHARS: tuple[str, ...] = ("\u200b", "\u200c", "\u200d", "\ufeff", "\u2060", "\u00ad")
_ZERO_WIDTH_RE = re.compile("[" + "".join(ZERO_WIDTH_CHARS) + "]")
_SPACE_RE = re.compile(r"\s+")

LEET_MAP: dict[str, str] = {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "@": "a", "$": "s"}
_LEET_TABLE = str.maketrans(LEET_MAP)

# Partial list of Cyrillic and Greek letters that look like Latin ones. Enough for the common substitutions.
HOMOGLYPHS: dict[str, str] = {
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x", "у": "y", "і": "i", "ј": "j", "ѕ": "s",
    "ԁ": "d", "һ": "h", "ԛ": "q", "ԝ": "w", "ɡ": "g",
    "α": "a", "ε": "e", "ι": "i", "ο": "o", "ρ": "p", "τ": "t", "υ": "u", "ν": "v", "κ": "k",
}  # fmt: skip
# Keys are lower-case because `folded` runs after `canonical` has lower-cased the text.
_HOMOGLYPH_TABLE = str.maketrans(HOMOGLYPHS)

MAX_MODEL_CHARS = 20_000

_DEVANAGARI = (0x0900, 0x097F)
_TELUGU = (0x0C00, 0x0C7F)


def canonical(text: str) -> str:
    """NFKC, lower-case, zero-width characters removed, whitespace collapsed."""
    if not text:
        return ""
    value = unicodedata.normalize("NFKC", text)
    value = _ZERO_WIDTH_RE.sub("", value).lower()
    return _SPACE_RE.sub(" ", value).strip()


def leet(text: str) -> str:
    """Map leetspeak digits and symbols to letters. Only ASCII characters change."""
    return text.translate(_LEET_TABLE)


def folded(text: str) -> str:
    """Adversarial-robust view: canonical text with look-alike letters and leetspeak mapped back."""
    value = canonical(text).translate(_HOMOGLYPH_TABLE)
    return _SPACE_RE.sub(" ", leet(value)).strip()


def model_text(text: str) -> str:
    """Input for the model: the canonical text, plus the folded view when it differs."""
    base = canonical(text)[:MAX_MODEL_CHARS]
    alt = folded(text)[:MAX_MODEL_CHARS]
    if not alt or alt == base:
        return base
    return f"{base} {alt}"


def model_texts(texts: Iterable[str]) -> list[str]:
    """Vectorised `model_text`. Module-level so a fitted pipeline can be pickled."""
    return [model_text(t) for t in texts]


def script_counts(text: str) -> dict[str, int]:
    """Letter counts by script: Latin (ASCII/Latin-1/Latin Extended), Devanagari, Telugu."""
    counts = {"en": 0, "hi": 0, "te": 0}
    for ch in text:
        if not ch.isalpha():
            continue
        code = ord(ch)
        if _DEVANAGARI[0] <= code <= _DEVANAGARI[1]:
            counts["hi"] += 1
        elif _TELUGU[0] <= code <= _TELUGU[1]:
            counts["te"] += 1
        elif code < 0x0250:
            counts["en"] += 1
    return counts


def detect_script(text: str) -> Script:
    """Language tag from the scripts used. A script counts when it has at least 10% of the letters
    (and at least 3 letters). No script present (or only Latin) gives "en". Romanised Hindi or Telugu
    is written in Latin letters and so is tagged "en"."""
    counts = script_counts(text or "")
    total = sum(counts.values())
    if total == 0:
        return "en"
    present = [name for name, n in counts.items() if n >= 3 and n >= 0.1 * total]
    if not present:
        return "en"
    if len(present) == 1:
        return present[0]  # type: ignore[return-value]
    return "mixed"


def script_mix(texts: Sequence[str]) -> dict[str, int]:
    """How many texts fall into each language tag. Used for the model card and the metadata."""
    tally: dict[str, int] = {"en": 0, "hi": 0, "te": 0, "mixed": 0}
    for text in texts:
        tally[detect_script(text)] += 1
    return tally

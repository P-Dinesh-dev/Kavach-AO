"""Page comparison: text similarity (rapidfuzz) and screenshot perceptual-hash distance (imagehash)."""

from __future__ import annotations

import re

from rapidfuzz import fuzz

COMPARE_CHARS = 2000
_SCRIPT_STYLE = re.compile(r"<(script|style|noscript)\b.*?</\1\s*>", re.I | re.S)
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


def visible_text(html: str) -> str:
    """Rough visible text: drop scripts/styles and tags. Only used for comparison, not for display."""
    text = _SCRIPT_STYLE.sub(" ", html or "")
    text = _TAG.sub(" ", text)
    return _SPACE.sub(" ", text).strip()


def page_signature(title: str, text: str) -> str:
    return f"{title} {text}"[:COMPARE_CHARS].lower()


def text_similarity(signature_a: str, signature_b: str) -> float:
    """0..1 similarity of two page signatures built with `page_signature`."""
    if not signature_a or not signature_b:
        return 0.0
    return fuzz.ratio(signature_a, signature_b) / 100.0


def phash_distance(path_a: str, path_b: str) -> int | None:
    """Hamming distance of perceptual hashes (0 = identical look). Sync: call via asyncio.to_thread."""
    try:
        import imagehash
        from PIL import Image

        with Image.open(path_a) as img_a, Image.open(path_b) as img_b:
            return int(imagehash.phash(img_a) - imagehash.phash(img_b))
    except Exception:  # noqa: BLE001 - a missing or unreadable screenshot just means "no hash"
        return None

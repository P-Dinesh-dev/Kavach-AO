"""PII guard: masks Indian personal details in text before it is sent to a hosted model, and restores them after.

Detected types and placeholders: EMAIL, PHONE (Indian mobile), AADHAAR (Verhoeff-checked), PAN, CARD (Luhn-checked
payment card), UPI (name@handle with a known UPI handle), IFSC. The same value always gets the same placeholder
within one call; numbering is per type, in order of first appearance.

Kavach's evidence is its URLs and host names, so http(s) URLs and www. addresses are never altered. Digit runs that
fail their checksum (order numbers, timestamps, random 12-digit ids) are left alone.

Counts and placeholders only: nothing in this module logs or stores the values it finds, except the in-memory
mapping that the caller needs in order to restore the answer.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

PLACEHOLDER_TYPES = ("EMAIL", "PHONE", "AADHAAR", "PAN", "CARD", "UPI", "IFSC")

# Full placeholder, e.g. "[EMAIL_1]". Used by restore().
_PLACEHOLDER_RE = re.compile(r"\[(EMAIL|PHONE|AADHAAR|PAN|CARD|UPI|IFSC)_(\d+)\]")
# A placeholder that may still be arriving in a stream, e.g. "[", "[EMA", "[EMAIL_1".
_PARTIAL_RE = re.compile(r"\[[A-Z]{0,10}(?:_\d{0,6})?")

UPI_HANDLES = (
    "okaxis", "oksbi", "okhdfcbank", "okicici", "ybl", "ibl", "axl", "paytm", "upi", "apl", "ptyes", "ptsbi",
    "axisbank", "hdfcbank", "icici", "sbi", "pingpay", "airtel", "jio", "fbl", "aubank", "kotak", "rbl",
    "idfcbank", "barodampay", "cnrb", "yesbankltd", "waaxis", "wahdfcbank", "wasbi", "waicici",
)

_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![A-Za-z0-9-])")
_UPI_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9][A-Za-z0-9._-]{1,63}@(?:"
    + "|".join(sorted(UPI_HANDLES, key=len, reverse=True))
    # A full stop that ends the sentence is fine ("pay fees@oksbi."); one followed by more of a domain is an email.
    + r")(?![A-Za-z0-9_-])(?!\.[A-Za-z0-9])",
    re.IGNORECASE,
)
_PHONE_RE = re.compile(r"(?<![0-9A-Za-z])(?:(?:\+|00)?91[ -]?|0)?[6-9][0-9]{4}[ -]?[0-9]{5}(?![0-9A-Za-z])")
_AADHAAR_RE = re.compile(r"(?<![0-9])[2-9][0-9]{3}[ -]?[0-9]{4}[ -]?[0-9]{4}(?![ -]?[0-9])")
_CARD_RE = re.compile(r"(?<![0-9])[0-9](?:[ -]?[0-9]){12,18}(?![0-9])")
_PAN_RE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{5}[0-9]{4}[A-Z](?![A-Za-z0-9])")
_IFSC_RE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{4}0[A-Z0-9]{6}(?![A-Za-z0-9])")

# Verhoeff tables (dihedral group D5), as published by Verhoeff (1969).
_V_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_V_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)
_V_INV = (0, 4, 3, 2, 1, 5, 6, 7, 8, 9)


def verhoeff_valid(digits: str) -> bool:
    """True when a digit string (check digit last) passes the Verhoeff checksum."""
    if not digits or not digits.isdigit():
        return False
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _V_D[c][_V_P[i % 8][int(ch)]]
    return c == 0


def verhoeff_check_digit(payload: str) -> str:
    """The digit that makes `payload + digit` pass verhoeff_valid. Used to build test numbers."""
    if not payload.isdigit():
        raise ValueError("payload must be digits")
    c = 0
    for i, ch in enumerate(reversed(payload)):
        c = _V_D[c][_V_P[(i + 1) % 8][int(ch)]]
    return str(_V_INV[c])


def luhn_valid(digits: str) -> bool:
    if not digits.isdigit() or not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


@dataclass
class Redaction:
    """Result of one redaction. `mapping` maps placeholder -> original value; `counts` maps type -> number of
    distinct values masked. `text` is the masked text (empty for the multi-text helpers, which return lists)."""

    text: str
    mapping: dict[str, str] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)


# (type, pattern, validator, identity key, priority). A lower priority number wins when two matches overlap.
_DIGITS_ONLY = re.compile(r"\D")


def _validate_card(value: str) -> bool:
    return luhn_valid(_DIGITS_ONLY.sub("", value))


def _validate_aadhaar(value: str) -> bool:
    digits = _DIGITS_ONLY.sub("", value)
    return digits[0] in "23456789" and verhoeff_valid(digits)


def _key_digits(value: str) -> str:
    return _DIGITS_ONLY.sub("", value)


def _key_phone(value: str) -> str:
    return _DIGITS_ONLY.sub("", value)[-10:]


_DETECTORS: tuple[tuple[str, re.Pattern[str], Any, Any, int], ...] = (
    ("UPI", _UPI_RE, None, str.lower, 0),
    ("EMAIL", _EMAIL_RE, None, str.lower, 1),
    ("CARD", _CARD_RE, _validate_card, _key_digits, 2),
    ("AADHAAR", _AADHAAR_RE, _validate_aadhaar, _key_digits, 3),
    ("IFSC", _IFSC_RE, None, str.upper, 4),
    ("PAN", _PAN_RE, None, str.upper, 5),
    ("PHONE", _PHONE_RE, None, _key_phone, 6),
)


def _find(text: str) -> list[tuple[int, int, str, str, str]]:
    """Non-overlapping PII spans as (start, end, type, original value, identity key), in text order."""
    protected = [(m.start(), m.end()) for m in _URL_RE.finditer(text)]
    candidates: list[tuple[int, int, int, str, str, str]] = []
    for kind, pattern, validator, keyfn, priority in _DETECTORS:
        for m in pattern.finditer(text):
            value = m.group(0)
            if validator is not None and not validator(value):
                continue
            start, end = m.start(), m.end()
            if any(start < p_end and p_start < end for p_start, p_end in protected):
                continue
            candidates.append((priority, start, end, kind, value, keyfn(value)))
    accepted: list[tuple[int, int, str, str, str]] = []
    for _prio, start, end, kind, value, key in sorted(candidates, key=lambda c: (c[0], c[1])):
        if any(start < a_end and a_start < end for a_start, a_end, *_ in accepted):
            continue
        accepted.append((start, end, kind, value, key))
    accepted.sort(key=lambda a: a[0])
    return accepted


class _Redactor:
    """Masks many texts with one shared mapping, so the same value gets the same placeholder everywhere."""

    def __init__(self) -> None:
        self.mapping: dict[str, str] = {}
        self.counts: dict[str, int] = {}
        self._by_value: dict[tuple[str, str], str] = {}

    def apply(self, text: str) -> str:
        spans = _find(text)
        if not spans:
            return text
        parts: list[str] = []
        last = 0
        for start, end, kind, value, key in spans:
            parts.append(text[last:start])
            parts.append(self._placeholder(kind, key, value))
            last = end
        parts.append(text[last:])
        return "".join(parts)

    def _placeholder(self, kind: str, key: str, value: str) -> str:
        known = self._by_value.get((kind, key))
        if known is not None:
            return known
        number = self.counts.get(kind, 0) + 1
        self.counts[kind] = number
        placeholder = f"[{kind}_{number}]"
        self._by_value[(kind, key)] = placeholder
        self.mapping[placeholder] = value
        return placeholder


def redact(text: str) -> Redaction:
    """Mask PII in one text."""
    red = _Redactor()
    masked = red.apply(text)
    return Redaction(text=masked, mapping=dict(red.mapping), counts=dict(red.counts))


def redact_all(texts: Sequence[str]) -> tuple[list[str], Redaction]:
    """Mask several texts with one shared mapping. The Redaction's text is empty; use the returned list."""
    red = _Redactor()
    masked = [red.apply(t) for t in texts]
    return masked, Redaction(text="", mapping=dict(red.mapping), counts=dict(red.counts))


def redact_messages(messages: list[dict]) -> tuple[list[dict], Redaction]:
    """Mask the string `content` of chat messages, with one shared mapping. Non-string content is passed through."""
    red = _Redactor()
    out: list[dict] = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, str):
            out.append({**message, "content": red.apply(content)})
        else:
            out.append(dict(message))
    return out, Redaction(text="", mapping=dict(red.mapping), counts=dict(red.counts))


def restore(text: str, mapping: Mapping[str, str]) -> str:
    """Put the original values back in place of their placeholders. Unknown placeholders are left as they are."""
    if not mapping or "[" not in text:
        return text
    return _PLACEHOLDER_RE.sub(lambda m: mapping.get(m.group(0), m.group(0)), text)


def _safe_cut(buffer: str) -> int:
    """How much of `buffer` can be emitted now. A trailing partial placeholder is held back."""
    idx = buffer.rfind("[")
    if idx == -1:
        return len(buffer)
    tail = buffer[idx:]
    if "]" not in tail and _PARTIAL_RE.fullmatch(tail):
        return idx
    return len(buffer)


class StreamRestorer:
    """Restores placeholders in a stream of chunks. A placeholder split across chunks is held until it is complete."""

    def __init__(self, mapping: Mapping[str, str] | None = None) -> None:
        self._mapping = dict(mapping or {})
        self._buffer = ""

    def feed(self, chunk: str) -> str:
        self._buffer += chunk
        cut = _safe_cut(self._buffer)
        ready, self._buffer = self._buffer[:cut], self._buffer[cut:]
        return restore(ready, self._mapping)

    def flush(self) -> str:
        ready, self._buffer = self._buffer, ""
        return restore(ready, self._mapping)

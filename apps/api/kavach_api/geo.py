"""Heuristic state and sector guesses from a domain name. Used only for the public regional stats.

Guesses are from the name alone (no lookups). Full state names match as substrings of a label (min 5 letters),
abbreviations only as whole labels, so "wb.gov.in" -> West Bengal but "webinar.ac.in" -> None.
"""

from __future__ import annotations

import re

# (state or UT name, full-name fragments, whole-label abbreviations)
_STATES: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("Andhra Pradesh", ("andhrapradesh", "andhra"), ("ap",)),
    ("Arunachal Pradesh", ("arunachal",), ("ar",)),
    ("Assam", ("assam",), ("as",)),
    ("Bihar", ("bihar",), ("br",)),
    ("Chhattisgarh", ("chhattisgarh", "chattisgarh"), ("cg",)),
    ("Goa", (), ("ga", "goa")),
    ("Gujarat", ("gujarat", "gujrat"), ("gj",)),
    ("Haryana", ("haryana",), ("hr",)),
    ("Himachal Pradesh", ("himachal",), ("hp",)),
    ("Jharkhand", ("jharkhand",), ("jh",)),
    ("Karnataka", ("karnataka", "karnatak"), ("ka",)),
    ("Kerala", ("kerala",), ("kl",)),
    ("Madhya Pradesh", ("madhyapradesh",), ("mp",)),
    ("Maharashtra", ("maharashtra", "mahaonline", "maharashtr"), ("mh", "maha")),
    ("Manipur", ("manipur",), ("mn",)),
    ("Meghalaya", ("meghalaya",), ("ml",)),
    ("Mizoram", ("mizoram",), ("mz",)),
    ("Nagaland", ("nagaland",), ("nl",)),
    ("Odisha", ("odisha", "orissa"), ("od",)),
    ("Punjab", ("punjab",), ("pb",)),
    ("Rajasthan", ("rajasthan",), ("rj", "raj")),
    ("Sikkim", ("sikkim",), ("sk",)),
    ("Tamil Nadu", ("tamilnadu", "tamilnad"), ("tn",)),
    ("Telangana", ("telangana",), ("ts", "tg")),
    ("Tripura", ("tripura",), ("tr",)),
    ("Uttar Pradesh", ("uttarpradesh",), ("up",)),
    ("Uttarakhand", ("uttarakhand", "uttaranchal"), ("uk", "ut")),
    ("West Bengal", ("westbengal",), ("wb",)),
    # Union territories
    ("Andaman and Nicobar Islands", ("andaman",), ("an",)),
    ("Chandigarh", ("chandigarh",), ("ch",)),
    ("Dadra and Nagar Haveli and Daman and Diu", ("dadra", "daman"), ("dn",)),
    ("Delhi", ("delhi", "ndmc"), ("dl",)),
    ("Jammu and Kashmir", ("jammu", "kashmir"), ("jk",)),
    ("Ladakh", ("ladakh",), ("la",)),
    ("Lakshadweep", ("lakshadweep",), ("ld",)),
    ("Puducherry", ("puducherry", "pondicherry"), ("py",)),
)

_SECTOR_SUFFIXES: tuple[tuple[str, str], ...] = (
    ("ac.in", "education"),
    ("edu.in", "education"),
    ("res.in", "research"),
    ("gov.in", "government"),
    ("nic.in", "government"),
)

_LABEL_SPLIT = re.compile(r"[^a-z]+")


def _labels(domain: str) -> list[str]:
    host = (domain or "").strip().lower().strip(".")
    if "://" in host:
        host = host.split("://", 1)[1]
    host = host.split("/", 1)[0].split(":", 1)[0]
    return [label for label in host.split(".") if label]


def guess_state(domain: str | None) -> str | None:
    """'odisha.gov.in' -> 'Odisha', 'mahaonline.gov.in' -> 'Maharashtra'. None when nothing matches."""
    if not domain:
        return None
    labels = _labels(domain)
    tokens: list[str] = []
    for label in labels:
        tokens.extend(t for t in _LABEL_SPLIT.split(label) if t)
    # Full names first (substring of a label, 5+ letters or an exact fragment), then whole-token abbreviations.
    for name, fragments, _ in _STATES:
        for fragment in fragments:
            if any(fragment in label for label in labels):
                return name
    for name, _, abbreviations in _STATES:
        for abbr in abbreviations:
            if abbr in tokens:
                return name
    return None


def guess_sector(domain: str | None) -> str:
    """'x.ac.in' -> 'education', 'x.res.in' -> 'research', 'x.gov.in' / 'x.nic.in' -> 'government', else 'other'."""
    host = ".".join(_labels(domain or ""))
    for suffix, sector in _SECTOR_SUFFIXES:
        if host == suffix or host.endswith("." + suffix):
            return sector
    return "other"

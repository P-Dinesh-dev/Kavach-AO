"""Look-alike domain candidates for an official site. Pure functions: no network.

Example: `incometax.gov.in` -> brand `incometax` -> `incometax-refund.in`, `incometaxgds.com`,
`incometx.in` (omission), `indiap0st.in` (homoglyph), ...
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

SUFFIX_WORDS: tuple[str, ...] = (
    "refund", "gds", "online", "portal", "gov", "india", "verify", "kyc", "apply",
)
TLDS: tuple[str, ...] = (".in", ".com", ".org", ".net", ".online", ".site", ".co.in", ".xyz", ".top")

# Multi-label public suffixes that official Indian sites live under.
OFFICIAL_SUFFIXES: tuple[str, ...] = ("gov.in", "nic.in", "ac.in", "edu.in", "res.in")
_MULTI_LABEL_SUFFIXES = {*OFFICIAL_SUFFIXES, "co.in", "org.in", "net.in", "ernet.in"}

# Homoglyph pairs from the research notes: 0/o, 1/l, rn/m (checked both ways).
_HOMOGLYPHS: tuple[tuple[str, str], ...] = (("o", "0"), ("0", "o"), ("l", "1"), ("1", "l"), ("rn", "m"), ("m", "rn"))

_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")

# Kind order inside one TLD: exact brand first, then the realistic phishing names, then typos.
_KIND_RANK = {"exact": 0, "suffix": 1, "homoglyph": 2, "typo": 3}


@dataclass(frozen=True)
class Candidate:
    domain: str
    label: str
    kind: str  # exact | suffix | homoglyph | typo


def normalise_domain(value: str) -> str:
    """'https://Incometax.gov.in/x' -> 'incometax.gov.in'."""
    d = value.strip().lower()
    d = re.sub(r"^[a-z]+://", "", d)
    d = d.split("/", 1)[0].split(":", 1)[0].rstrip(".")
    return d.removeprefix("www.")


def brand_token(official: str) -> str:
    """The brand label of an official domain: `online.ndmc.gov.in` -> `ndmc`, `indiapost.gov.in` -> `indiapost`."""
    d = normalise_domain(official)
    for suffix in OFFICIAL_SUFFIXES:
        if d.endswith("." + suffix):
            d = d[: -(len(suffix) + 1)]
            break
    else:
        if "." in d:
            d = d.rsplit(".", 1)[0]
    brand = d.split(".")[-1]
    if not brand:
        raise ValueError(f"cannot find a brand token in {official!r}")
    return brand


def registrable(name: str) -> str:
    """Registrable domain of a host name (heuristic: handles the Indian multi-label suffixes)."""
    labels = normalise_domain(name.lstrip("*")).split(".")
    if len(labels) >= 3 and ".".join(labels[-2:]) in _MULTI_LABEL_SUFFIXES:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def is_self_or_subdomain(name: str, official: str) -> bool:
    n, o = normalise_domain(name), normalise_domain(official)
    return n == o or n.endswith("." + o)


def _homoglyph_variants(label: str) -> list[str]:
    out: list[str] = []
    for src, dst in _HOMOGLYPHS:
        start = label.find(src)
        while start != -1:
            out.append(label[:start] + dst + label[start + len(src):])
            start = label.find(src, start + 1)
    return out


def _typo_variants(label: str) -> list[str]:
    out: list[str] = []
    if len(label) >= 5:  # omission only for names long enough to stay recognisable
        out.extend(label[:i] + label[i + 1:] for i in range(len(label)))
    out.extend(label[:i] + label[i + 1] + label[i] + label[i + 2:] for i in range(len(label) - 1))
    return out


def _labels(brand: str, suffixes: tuple[str, ...]) -> list[tuple[str, str]]:
    """(label, kind) pairs, de-duplicated, first kind wins."""
    seen: dict[str, str] = {}

    def add(label: str, kind: str) -> None:
        if label not in seen and _LABEL_RE.match(label) and label != brand:
            seen[label] = kind

    seen[brand] = "exact"
    for word in suffixes:
        for sep in ("-", ""):
            add(f"{brand}{sep}{word}", "suffix")
    for variant in _homoglyph_variants(brand):
        add(variant, "homoglyph")
    for variant in _typo_variants(brand):
        add(variant, "typo")
    return list(seen.items())


def generate(
    official: str, *, tlds: tuple[str, ...] = TLDS, suffixes: tuple[str, ...] = SUFFIX_WORDS
) -> list[Candidate]:
    """All look-alike candidates, most dangerous first.

    Ordering is TLD-major (`.in` before `.com`), then kind (exact, suffix, homoglyph, typo), so a
    short DNS budget spends itself on the most realistic names first. The official domain and its
    subdomains are never returned.
    """
    brand = brand_token(official)
    labels = _labels(brand, suffixes)
    rows: list[tuple[tuple[int, int, int], Candidate]] = []
    for label_index, (label, kind) in enumerate(labels):
        for tld_index, tld in enumerate(tlds):
            domain = f"{label}{tld}"
            if is_self_or_subdomain(domain, official):
                continue
            key = (tld_index, _KIND_RANK[kind], label_index)
            rows.append((key, Candidate(domain=domain, label=label, kind=kind)))
    rows.sort(key=lambda r: r[0])
    return [c for _, c in rows]


def candidate_domains(official: str, limit: int | None = None) -> list[str]:
    names = [c.domain for c in generate(official)]
    return names if limit is None else names[:limit]


def filter_cert_names(names: list[str], official: str, is_official: Callable[[str], bool]) -> list[str]:
    """Keep registrable domains from certificate names that look like the brand but are not official.

    `is_official` is `tools.scoring.is_official` (passed in so tests need no tools package).
    Wildcards, the official domain, its subdomains and other official sites are dropped.
    """
    brand = brand_token(official)
    out: list[str] = []
    seen: set[str] = set()
    for raw in names:
        name = normalise_domain(raw.lstrip("*"))
        if not name or any(ch in name for ch in " @/"):
            continue
        if is_self_or_subdomain(name, official) or brand not in name:
            continue
        reg = registrable(name)
        if reg in seen or is_self_or_subdomain(reg, official) or is_official(reg):
            continue
        seen.add(reg)
        out.append(reg)
    return out

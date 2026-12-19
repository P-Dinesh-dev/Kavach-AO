"""Hunter search seeds and the day-one validation cases.

KNOWN_CASES are real hacked URLs from HANDOVER section 5. They are used only by
`HunterAgent.validate_sources` to measure which source finds what. Hunter never reports them.
"""

from __future__ import annotations

import re

OFFICIAL_SUFFIXES: tuple[str, ...] = ("gov.in", "nic.in", "ac.in", "edu.in", "res.in")

# Spam vocabulary from HANDOVER section 4 (Indonesian and Indian gambling terms, APK lures).
KEYWORD_GROUPS: tuple[str, ...] = (
    '"slot gacor"',
    "togel",
    '"teen patti" apk',
    '"satta matka"',
    '"Free" "Android" "Game"',
    "rummy",
    "casino",
    "aviator",
    '"situs toto"',
    '"toto macau"',
    '"link alternatif"',
    '"bandar togel"',
    '"rtp live"',
    '"slot dana"',
    "maxwin",
    '"togel online"',
    'kasino OR nettikasino OR kasyno',  # European casino link spam (tnurbantree.tn.gov.in, Dec 2026)
    '"casino bonus" OR "free spins"',
)

# Parent domains for certificate-log checks, in addition to domains seen in results.
# Kept small: gov.in and nic.in are far too large to query.
# Every hunt checks a few of these in turn (see PORTALS_PER_HUNT in the Hunter), so successive hunts cover
# every state and union territory instead of re-reading the same five portals.
STATE_PORTALS: tuple[str, ...] = (
    "odisha.gov.in",
    "maharashtra.gov.in",
    "mahaonline.gov.in",
    "bihar.gov.in",
    "delhi.gov.in",
    "up.gov.in",
    "rajasthan.gov.in",
    "mp.gov.in",
    "tn.gov.in",
    "kerala.gov.in",
    "karnataka.gov.in",
    "telangana.gov.in",
    "ap.gov.in",
    "wb.gov.in",
    "gujarat.gov.in",
    "punjab.gov.in",
    "haryana.gov.in",
    "assam.gov.in",
    "jharkhand.gov.in",
    "cgstate.gov.in",
    "uk.gov.in",
    "hp.gov.in",
    "goa.gov.in",
    "tripura.gov.in",
    "manipur.gov.in",
    "meghalaya.gov.in",
    "nagaland.gov.in",
    "mizoram.gov.in",
    "sikkim.gov.in",
    "arunachalpradesh.gov.in",
    "jk.gov.in",
    "chandigarh.gov.in",
    "py.gov.in",
)

# VALIDATION ONLY. Never auto-reported.
KNOWN_CASES: tuple[str, ...] = (
    "https://sujogportal.odisha.gov.in/banpur",
    "https://online.ndmc.gov.in/matkas-suresh-raina-87-apk-788t5",
    "https://klscollege.ac.in/kls_admin/studymaterial/caritogel/",
    "https://kbpcoes.edu.in/amp/",
)


def build_grid() -> list[str]:
    """Full suffix x keyword query grid. Consecutive entries vary both the suffix and the keyword.

    Every (suffix, keyword) pair appears exactly once. Hunter walks this list with a persistent
    cursor, so each hunt starts where the previous one stopped.
    """
    n = len(OFFICIAL_SUFFIXES)
    grid: list[str] = []
    for offset in range(n):
        for i, keyword in enumerate(KEYWORD_GROUPS):
            suffix = OFFICIAL_SUFFIXES[(i + offset) % n]
            grid.append(f"site:{suffix} {keyword}")
    return grid


def build_seeds() -> list[str]:
    """Kept for callers that want the whole grid; same list as build_grid()."""
    return build_grid()


# Words that already make a seed a spam search, so it runs exactly as typed.
_SPAM_WORDS = (
    "slot", "gacor", "togel", "toto", "satta", "matka", "rummy", "casino", "aviator", "teen patti",
    "bet", "judi", "poker", "jackpot", "apk", "rtp", "lottery",
)
_SEED_SUFFIX_ORDER: tuple[str, ...] = ("ac.in", "edu.in", "gov.in", "res.in", "nic.in")


def expand_seed(seed: str, budget: int) -> list[str]:
    """Search queries for one hunt seed, at most `budget` of them.

    - A seed that is already a search (has "site:", quotes or a gambling word) runs as typed.
    - A domain ("iitb.ac.in") becomes site:<domain> + each gambling keyword group.
    - A name ("iit", "nit warangal") becomes <name> + site:<official suffix> + each keyword group, so the
      seed narrows the hunt instead of replacing it ("iit" alone found only IIT homepages, Dec 2026).
    """
    s = " ".join(seed.split())
    if not s or budget <= 0:
        return []
    low = s.lower()
    if "site:" in low or '"' in s or any(w in low for w in _SPAM_WORDS):
        return [s]
    if re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", low) and "." in low:
        return [f"site:{low} {kw}" for kw in KEYWORD_GROUPS][:budget]
    out: list[str] = []
    for i, kw in enumerate(KEYWORD_GROUPS):
        suffix = _SEED_SUFFIX_ORDER[i % len(_SEED_SUFFIX_ORDER)]
        out.append(f"{s} site:{suffix} {kw}")
        if len(out) >= budget:
            break
    return out


def expand_seeds(seeds: list[str], budget: int) -> list[str]:
    """Queries for several seeds, sharing the budget round-robin so each seed gets its turn."""
    per = [expand_seed(s, budget) for s in seeds if s and s.strip()]
    out: list[str] = []
    i = 0
    while len(out) < budget and any(i < len(q) for q in per):
        for q in per:
            if i < len(q) and len(out) < budget:
                out.append(q[i])
        i += 1
    return out


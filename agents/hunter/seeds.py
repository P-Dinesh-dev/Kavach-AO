"""Hunter search seeds and the day-one validation cases.

KNOWN_CASES are real hacked URLs from HANDOVER section 5. They are used only by
`HunterAgent.validate_sources` to measure which source finds what. Hunter never reports them.
"""

from __future__ import annotations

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
)

# Parent domains for certificate-log checks, in addition to domains seen in results.
# Kept small: gov.in and nic.in are far too large to query.
STATE_PORTALS: tuple[str, ...] = (
    "odisha.gov.in",
    "maharashtra.gov.in",
    "mahaonline.gov.in",
    "bihar.gov.in",
    "delhi.gov.in",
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

"""Plain-code suspicion scoring. Runs before any AI call, so every point is explainable.

Term lists come from HANDOVER.md section 5 (field research, Dec 2026) and the plan's
suspicion rules: gambling words, app-store-style ratings on official domains, money bait
("real money", "bonus", "withdraw", "APK"), odd URL paths, and departments unrelated to games.
"""

from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

from tools._util import host_of
from tools.models import Score

# Indonesian slot/toto spam (seen in the KLS and KBP link farms)
_ID_TERMS = ("gacor", "togel", "maxwin", "situs slot", "slot88", "slot online", "toto", "judi", "rtp live", "bandar")
# Indian betting and rummy spam (seen on NDMC and Odisha pages)
_IN_TERMS = ("rummy", "satta", "matka", "teen patti", "aviator", "dpboss", "betting", "casino")
# European casino link spam (seen on tnurbantree.tn.gov.in, Dec 2026: a Finnish "bonus weekend" casino promo)
_EU_TERMS = ("kasino", "nettikasino", "kasyno", "spielothek", "apuestas")
GAMBLING_TERMS: tuple[str, ...] = _ID_TERMS + _IN_TERMS + _EU_TERMS
ADULT_TERMS: tuple[str, ...] = ("porn", "xvideos", "xnxx")
MONEY_TERMS: tuple[str, ...] = ("real money", "earn money", "bonus", "withdraw", "free spins", "jackpot")
APP_TERMS: tuple[str, ...] = ("apk", "app store", "apps on google play")

SPAM_TERMS: tuple[str, ...] = GAMBLING_TERMS + ADULT_TERMS + MONEY_TERMS + APP_TERMS

_CATEGORY: dict[str, str] = {
    **dict.fromkeys(GAMBLING_TERMS, "gambling"),
    **dict.fromkeys(ADULT_TERMS, "adult"),
    **dict.fromkeys(MONEY_TERMS, "money"),
    **dict.fromkeys(APP_TERMS, "app"),
}

_WORD_PATTERNS: dict[str, re.Pattern[str]] = {
    term: re.compile(
        r"(?<![a-z0-9])" + r"\s+".join(re.escape(part) for part in term.split()) + r"(?![a-z0-9])",
        re.IGNORECASE,
    )
    for term in SPAM_TERMS
}

OFFICIAL_SUFFIXES = (".gov.in", ".nic.in", ".ac.in", ".edu.in", ".res.in")
_OFFICIAL_BARE = frozenset({"gov.in", "nic.in", "ac.in", "edu.in", "res.in"})

# Department topics with nothing to do with games. Used only when spam is already present.
DEPARTMENT_WORDS: tuple[str, ...] = (
    "health", "police", "education", "school", "college", "university", "revenue", "tax",
    "transport", "municipal", "panchayat", "hospital", "court", "agriculture", "water",
)  # fmt: skip

# An app-store style line: "Free · Android · Game", "Android · Game", "Google Play", "App Store"
_APP_STORE_LINE = re.compile(
    r"(?:free|android|ios)\s*·|·\s*(?:android|ios|game|app)|google play|app store", re.IGNORECASE
)

# Odd paths from the plan: /apps-..., /casino-..., /matka_..., etc.
_ODD_PATH = re.compile(
    r"/(?:apps?|casino|slots?|games?|bet|betting|rummy|matka|togel|gacor|judi|apk)[-_]", re.IGNORECASE
)
_RANDOM_TOKEN = re.compile(r"^(?=.*\d)(?=.*[a-z])[a-z0-9]{5,10}$", re.IGNORECASE)

URL_SUSPICIOUS_MIN = 40  # url_score at or above this counts as suspicious in sitemap sweeps


def _compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _unique(items: list[str]) -> list[str]:
    seen: list[str] = []
    for item in items:
        if item not in seen:
            seen.append(item)
    return seen


def spam_terms(text: str) -> list[str]:
    """Spam terms found as whole words (case-insensitive), in list order, without repeats."""
    if not text:
        return []
    return [term for term in SPAM_TERMS if _WORD_PATTERNS[term].search(text)]


STRONG_TERMS: frozenset[str] = frozenset(GAMBLING_TERMS + ADULT_TERMS)


def strong_terms(terms: list[str]) -> list[str]:
    """Only gambling/adult terms. Money and app words ("apk", "app store", "bonus") appear on honest
    government pages (app download links, scam warnings), so on their own they are not spam."""
    return [t for t in terms if t in STRONG_TERMS]


def page_spam_terms(text: str) -> list[str]:
    """Spam terms for a whole page: all matched terms, but only if at least one is a strong term."""
    terms = spam_terms(text)
    return terms if strong_terms(terms) else []


# Indonesian slot words with no ordinary meaning on an Indian site, so even one in a page's own text
# was planted there (anits.org, Dec 2026: "the National Service Scheme Togel Online"). "toto" and
# "bandar" are left out: one is a name, the other is Hindi and Telugu for "port".
INJECTED_TERMS: tuple[str, ...] = (
    "gacor", "togel", "maxwin", "situs slot", "slot88", "slot online", "judi", "rtp live",
)  # fmt: skip


def injected_terms(text: str) -> list[str]:
    """Planted-only slot words found in the text, in list order."""
    if not text:
        return []
    return [term for term in INJECTED_TERMS if _WORD_PATTERNS[term].search(text)]


def injected_excerpt(text: str, before: int = 100, after: int = 60) -> str:
    """The text around the first planted slot word, or "" when there is none."""
    for term in INJECTED_TERMS:
        m = _WORD_PATTERNS[term].search(text or "")
        if m:
            return text[max(0, m.start() - before): m.end() + after].strip()
    return ""


def is_official(domain: str) -> bool:
    """True for Indian government, NIC, college and university domains. Accepts a URL or a host."""
    host = host_of(domain)
    return host in _OFFICIAL_BARE or host.endswith(OFFICIAL_SUFFIXES)


def _url_parts(url: str) -> tuple[list[str], bool, bool]:
    """(terms found in the URL, odd path?, random-looking slug?)."""
    raw = unquote(url or "").lower()
    if not raw:
        return [], False, False
    tokens = [t for t in re.split(r"[^a-z0-9]+", raw) if t]
    # Whole runs of up to 3 neighbouring tokens ("teen-patti" -> "teenpatti"). A term must never straddle a
    # separator: "celebrations-at-tank" must not read as "satta", nor "giga-corridor" as "gacor".
    runs = {"".join(tokens[i:j]) for i in range(len(tokens)) for j in range(i + 1, min(i + 3, len(tokens)) + 1)}
    keys = [(term, _compact(term)) for term in SPAM_TERMS]
    long_keys = [k for _, k in keys if len(k) >= 5]

    def glued(key: str, token: str) -> bool:
        """Spam slugs glue words ("sattamatka", "slotgacor"): a term inside a longer token counts only when it
        starts or ends the token, or the token holds a second spam term. "itisattari" (an ITI in Goa) is not
        "satta" (Dec 2026 false alarm)."""
        if key not in token:
            return False
        if token.startswith(key) or token.endswith(key):
            return True
        return any(other != key and other in token for other in long_keys)

    terms: list[str] = []
    for term, key in keys:
        if len(key) >= 5:
            if key in runs or any(glued(key, token) for token in tokens):
                terms.append(term)
        elif key in tokens:
            terms.append(term)
    path = urlsplit(raw).path or ""
    odd = bool(_ODD_PATH.search(path))
    random_slug = any(_RANDOM_TOKEN.match(token) for token in re.split(r"[-_]", path.rsplit("/", 1)[-1]) if token)
    return _unique(terms), odd, random_slug


def url_score(url: str) -> Score:
    """Suspicion from the URL alone. Used by sitemap sweeps and Common Crawl filtering."""
    terms, odd, random_slug = _url_parts(url)
    score = 0
    reasons: list[str] = []
    strong = [t for t in terms if _CATEGORY[t] in ("gambling", "adult")]
    money = [t for t in terms if _CATEGORY[t] == "money"]
    apps = [t for t in terms if _CATEGORY[t] == "app"]
    if strong:
        score += min(80, 50 + 15 * (len(strong) - 1))
        reasons.append(f"gambling or adult words in URL ({', '.join(strong[:5])})")
    if money:
        score += min(20, 10 * len(money))
        reasons.append(f"money-bait words in URL ({', '.join(money[:5])})")
    if apps:
        score += 30
        reasons.append(f"APK or app-store words in URL ({', '.join(apps[:5])})")
    if odd:
        score += 20
        reasons.append("odd URL path (apps-/casino-/matka- style)")
    if random_slug:
        score += 5
        reasons.append("random-looking URL slug")
    return Score(score=min(100, score), reasons=reasons, terms=terms)


def _rich_text(extra: dict | None) -> str:
    if not extra:
        return ""
    line = extra.get("rich_line")
    if line:
        return str(line)
    extensions = extra.get("extensions")
    if isinstance(extensions, list):
        return " · ".join(str(e) for e in extensions)
    return ""


def suspicion_score(title: str, snippet: str, url: str, extra: dict | None = None) -> Score:
    """Score a search result or page summary from 0 to 100, with the reasons spelled out."""
    rich = _rich_text(extra)
    text = " ".join(part for part in (title or "", snippet or "", rich) if part)
    url_terms, odd, random_slug = _url_parts(url)
    terms = _unique(spam_terms(text) + url_terms)
    strong = [t for t in terms if _CATEGORY[t] in ("gambling", "adult")]
    money = [t for t in terms if _CATEGORY[t] == "money"]
    apps = [t for t in terms if _CATEGORY[t] == "app"]
    host = host_of(url)
    official = is_official(host)
    score = 0
    reasons: list[str] = []

    if strong:
        score += min(60, 35 + 10 * (len(strong) - 1))
        reasons.append(f"gambling or adult words ({', '.join(strong[:5])})")
    if money:
        score += min(20, 10 * len(money))
        reasons.append(f"money-bait wording ({', '.join(money[:5])})")
    if apps:
        score += 25
        reasons.append(f"APK or app-store wording ({', '.join(apps[:5])})")
    if official and _APP_STORE_LINE.search(f"{title or ''} {rich}"):
        score += 30
        shown = (rich or title or "")[:80]
        reasons.append(f"app-store style rating on an official domain: '{shown}'")
    if odd:
        score += 15
        reasons.append("odd URL path")
    if random_slug:
        score += 5
        reasons.append("random-looking URL slug")
    if official and (strong or apps):
        score += 20
        reasons.append("spam on an official government or education domain")
        topic_text = f"{host} {title or ''}".lower()
        topics = [w for w in DEPARTMENT_WORDS if w in topic_text]
        if topics:
            score += 10
            reasons.append(f"department topic unrelated to games ({', '.join(topics[:3])})")
    return Score(score=min(100, score), reasons=reasons, terms=terms)

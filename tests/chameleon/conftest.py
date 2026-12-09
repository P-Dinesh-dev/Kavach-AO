"""Offline setup for Chameleon tests.

- Real network tools are replaced by guards: any call that reaches the network fails the test loudly.
- tools.scoring and tools.diff get small deterministic fakes, so the tests do not depend on their wording.
"""

from __future__ import annotations

import difflib
import importlib
import re
from urllib.parse import urlparse

import pytest

from tools.models import DiffResult, Score, Soft404Result


class OfflineViolation(BaseException):
    """Raised when a test reaches a tool that was not faked. BaseException so agents cannot swallow it."""


SPAM_TERMS = [
    "gacor", "togel", "maxwin", "slot", "satta", "matka", "rummy",
    "casino", "betting", "apk", "teen patti", "aviator", "toto",
]
OFFICIAL_SUFFIXES = (".gov.in", ".nic.in", ".ac.in", ".edu.in", ".res.in")


def fake_spam_terms(text: str) -> list[str]:
    low = text.lower()
    return [t for t in SPAM_TERMS if re.search(r"\b" + re.escape(t) + r"\b", low)]


def fake_visible_text(html: str) -> str:
    no_hidden = re.sub(r'<div class="sponsor"[^>]*>.*?</div>', " ", html, flags=re.S)
    return re.sub(r"<[^>]+>", " ", no_hidden)


STRONG = {"slot", "gacor", "togel", "maxwin", "rummy", "satta", "matka", "casino", "betting",
          "teen patti", "aviator", "toto"}


def fake_page_spam_terms(text: str) -> list[str]:
    terms = fake_spam_terms(text)
    return terms if any(t in STRONG for t in terms) else []


def fake_hidden_spam_blocks(html: str, base_url: str | None = None) -> list[str]:
    blocks = re.findall(r'<div class="sponsor"[^>]*>.*?</div>', html, flags=re.S)
    return [b for b in blocks if fake_spam_terms(b)]


def fake_outbound_domains(html: str, base: str) -> list[str]:
    base_host = (urlparse(base).hostname or "").lower()
    out: list[str] = []
    for host in re.findall(r'href="https?://([^/"\s]+)', html):
        host = host.lower()
        if host != base_host and host not in out:
            out.append(host)
    return out


def fake_compare(a, b) -> DiffResult:
    sim = difflib.SequenceMatcher(None, fake_visible_text(a.html), fake_visible_text(b.html)).ratio()
    return DiffResult(similarity=round(sim, 3), title_a=a.title, title_b=b.title)


def fake_is_official(domain: str) -> bool:
    d = domain.lower().rstrip(".")
    return d in {"gov.in", "nic.in", "ac.in", "edu.in", "res.in"} or d.endswith(OFFICIAL_SUFFIXES)


def fake_suspicion_score(title, snippet, url, extra=None) -> Score:
    terms = fake_spam_terms(f"{title} {snippet}")
    return Score(score=min(100, 35 * len(terms)), reasons=[f"spam term: {t}" for t in terms], terms=terms)


async def fake_soft404_check(domain: str, profile: str = "googlebot") -> Soft404Result:
    return Soft404Result(domain=domain, probe_url=f"https://{domain}/zq81", status=404)


def _guard(name: str):
    def guard(*args, **kwargs):
        raise OfflineViolation(f"{name} was called, but this test must stay offline")

    guard.__name__ = name
    return guard


FAKES: dict[tuple[str, str], object] = {
    ("tools.diff", "visible_text"): fake_visible_text,
    ("tools.diff", "hidden_spam_blocks"): fake_hidden_spam_blocks,
    ("tools.diff", "outbound_domains"): fake_outbound_domains,
    ("tools.diff", "compare"): fake_compare,
    ("tools.scoring", "spam_terms"): fake_spam_terms,
    ("tools.scoring", "page_spam_terms"): fake_page_spam_terms,
    ("tools.scoring", "is_official"): fake_is_official,
    ("tools.scoring", "suspicion_score"): fake_suspicion_score,
    ("tools.soft404", "check"): fake_soft404_check,
}

GUARDED: dict[str, tuple[str, ...]] = {
    "tools.http": ("fetch_all_profiles", "fetch"),
    "tools.soft404": ("check",),
    "tools.scoring": ("spam_terms", "page_spam_terms", "is_official", "suspicion_score"),
    "tools.diff": ("visible_text", "hidden_spam_blocks", "outbound_domains", "compare"),
}


@pytest.fixture(autouse=True)
def offline_tools(monkeypatch):
    for modname, names in GUARDED.items():
        module = importlib.import_module(modname)
        for name in names:
            monkeypatch.setattr(module, name, FAKES.get((modname, name), _guard(f"{modname}.{name}")))
    yield

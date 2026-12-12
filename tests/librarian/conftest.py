"""Offline setup for Librarian tests.

Real network tools are guarded (any unexpected call fails the test). Search and DNS get safe
defaults (no results, no TXT records); each test overrides what it needs.
"""

from __future__ import annotations

import importlib
import re
from urllib.parse import urlparse

import pytest

from tools.models import DnsInfo, Score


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


def fake_outbound_domains(html: str, base: str) -> list[str]:
    base_host = (urlparse(base).hostname or "").lower()
    out: list[str] = []
    for host in re.findall(r'href="https?://([^/"\s]+)', html):
        host = host.lower()
        if host != base_host and host not in out:
            out.append(host)
    return out


def fake_is_official(domain: str) -> bool:
    d = domain.lower().rstrip(".")
    return d in {"gov.in", "nic.in", "ac.in", "edu.in", "res.in"} or d.endswith(OFFICIAL_SUFFIXES)


def fake_suspicion_score(title, snippet, url, extra=None) -> Score:
    terms = fake_spam_terms(f"{title} {snippet}")
    return Score(score=min(100, 35 * len(terms)), reasons=[f"spam term: {t}" for t in terms], terms=terms)


async def empty_results(*args, **kwargs) -> list:
    return []


async def no_dns_records(name: str) -> DnsInfo:
    return DnsInfo(name=name)


def _guard(name: str):
    def guard(*args, **kwargs):
        raise OfflineViolation(f"{name} was called, but this test must stay offline")

    guard.__name__ = name
    return guard


FAKES: dict[tuple[str, str], object] = {
    ("tools.diff", "outbound_domains"): fake_outbound_domains,
    ("tools.diff", "visible_text"): lambda html: re.sub(r"<[^>]+>", " ", html),
    ("tools.scoring", "spam_terms"): fake_spam_terms,
    ("tools.scoring", "is_official"): fake_is_official,
    ("tools.scoring", "suspicion_score"): fake_suspicion_score,
    ("tools.search", "site_search"): empty_results,
    ("tools.search", "serp_search"): empty_results,
    ("tools.search", "search"): empty_results,
    ("tools.dns", "resolve"): no_dns_records,
}

GUARDED: dict[str, tuple[str, ...]] = {
    "tools.http": ("fetch", "fetch_all_profiles"),
    "tools.search": ("site_search", "serp_search", "search"),
    "tools.dns": ("resolve",),
    "tools.scoring": ("spam_terms", "is_official", "suspicion_score"),
    "tools.diff": ("visible_text", "outbound_domains"),
}


@pytest.fixture(autouse=True)
def offline_tools(monkeypatch):
    for modname, names in GUARDED.items():
        module = importlib.import_module(modname)
        for name in names:
            monkeypatch.setattr(module, name, FAKES.get((modname, name), _guard(f"{modname}.{name}")))
    yield

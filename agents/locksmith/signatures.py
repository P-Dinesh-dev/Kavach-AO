"""Passive signature tables for Locksmith.

Fingerprint texts are the unclaimed-resource pages providers serve. They are written from provider
behaviour as commonly documented; verify each one before relying on it in a report.
Providers with no reliable text are left empty, so only the NXDOMAIN check applies to them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Provider:
    name: str
    markers: tuple[str, ...]  # substrings of a CNAME target that identify the provider
    fingerprints: tuple[str, ...] = ()  # body text served when the resource is unclaimed


PROVIDERS: tuple[Provider, ...] = (
    Provider("GitHub Pages", ("github.io",), ("There isn't a GitHub Pages site here",)),
    Provider("Azure App Service", ("azurewebsites.net",), ("404 Web Site not found",)),
    Provider("Azure Cloud Services", ("cloudapp.net",)),
    Provider("Heroku", ("herokuapp.com",), ("No such app",)),
    Provider("AWS S3", ("s3.amazonaws.com", "s3-website"), ("NoSuchBucket",)),
    Provider("Azure Blob Storage", ("blob.core.windows.net",)),
    Provider("Azure Traffic Manager", ("trafficmanager.net",)),
    Provider("Netlify", ("netlify.app",)),
    Provider("Vercel", ("vercel.app",), ("DEPLOYMENT_NOT_FOUND",)),
    Provider("Pantheon", ("pantheonsite.io",), ("The gods are wise",)),
    Provider("WP Engine", ("wpengine.com",)),
    Provider("Ghost", ("ghost.io",)),
    Provider("Firebase", ("firebaseapp.com",)),
)

# Gambling-style name parts (plan + HANDOVER section 4).
GAMBLING_TERMS: tuple[str, ...] = ("satta", "dpboss", "casino", "slot", "bet", "rummy", "matka", "togel", "judi")

_SUBSTRING_TERMS = ("satta", "dpboss", "casino", "slot", "rummy", "matka", "togel")


def gambling_term(name: str) -> str | None:
    """Return the gambling term a DNS name carries, or None. Matches whole labels, so
    'judiciary' or 'betaportal' do not match."""
    for label in re.split(r"[.\-]", name.lower()):
        if not label:
            continue
        for term in _SUBSTRING_TERMS:
            if term in label:
                return term
        if label in ("bet", "bets", "betting") or re.fullmatch(r"bet\d+", label):
            return "bet"
        if label == "judi" or re.fullmatch(r"judi(?:online|slot|bola|qq|\d+)", label):
            return "judi"
    return None


def provider_for(cnames: list[str]) -> tuple[Provider | None, str]:
    """First CNAME target that points at a known third-party host."""
    for target in cnames:
        t = target.lower().rstrip(".")
        for provider in PROVIDERS:
            if any(marker in t for marker in provider.markers):
                return provider, t
    return None, ""


def fingerprint_hit(body: str, provider: Provider) -> str | None:
    lowered = body.lower()
    for text in provider.fingerprints:
        if text.lower() in lowered:
            return text
    return None

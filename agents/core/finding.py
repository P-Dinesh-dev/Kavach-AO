"""The Finding contract shared by every agent. Do not change field names without updating CONTRACT.md."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

# Known finding kinds. Agents may add new kinds; keep them snake_case.
FindingKind = Literal[
    "suspect_url",  # hunter: a ranked lead, not yet confirmed
    "cloaking",  # chameleon: different content per visitor type
    "injected_spam",  # chameleon/librarian: spam visible to everyone
    "redirect_hijack",  # chameleon: visitor redirected off-site
    "indexed_spam",  # librarian: spam pages in search results
    "ownership_token",  # librarian: planted Search Console / verification tokens
    "dangling_subdomain",  # locksmith: CNAME to unclaimed resource
    "suspicious_subdomain",  # locksmith: gambling-style subdomain name in CT logs
    "outdated_software",  # locksmith: old CMS / plugin
    "entry_point",  # locksmith: AI-ranked likely entry point
    "lookalike_domain",  # twin hunter
    "clean",  # an agent checked and found nothing
    "retry_later",  # timeout / unreachable: NOT clean
    "report",  # translator
]


class Finding(BaseModel):
    agent: str  # "chameleon"
    kind: str  # one of FindingKind (str so new kinds don't break validation)
    severity: int = Field(ge=0, le=100)  # 0-100
    summary: str  # one plain-English sentence
    evidence: list[str] = Field(default_factory=list)  # screenshot paths, URLs, redirect chains
    # Optional extras (not in the original plan contract, all defaulted):
    url: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Verdict(BaseModel):
    """Final scan verdict computed by the orchestrator from all findings."""

    target: str
    risk_score: int = Field(ge=0, le=100)
    level: Literal["green", "amber", "red", "unknown"]
    headline: str
    findings: list[Finding] = Field(default_factory=list)

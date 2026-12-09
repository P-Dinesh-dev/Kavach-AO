"""Result types returned by the plain-code tools. Agents depend only on these shapes."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Profile = Literal["googlebot", "mobile_google", "desktop"]


class Hop(BaseModel):
    url: str
    status: int | None = None
    location: str | None = None  # Location header, or JS/meta target for browser hops
    via: Literal["http", "meta", "js", "browser"] = "http"


class FetchResult(BaseModel):
    url: str
    profile: Profile
    final_url: str = ""
    status: int | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    content_type: str = ""
    html: str = ""  # decoded text, truncated to 3 MB; empty for non-HTML
    title: str = ""
    redirect_chain: list[Hop] = Field(default_factory=list)
    elapsed_ms: int = 0
    error: str | None = None
    timed_out: bool = False
    blocked_download: bool = False  # true when we refused a binary (APK, exe, zip)

    @property
    def ok(self) -> bool:
        return self.error is None and self.status is not None and self.status < 400


class SearchResult(BaseModel):
    query: str
    title: str
    url: str
    snippet: str = ""
    rank: int = 0
    source: Literal["serpapi", "brave", "commoncrawl", "sitemap", "crtsh", "pivot", "manual"] = "serpapi"
    extra: dict = Field(default_factory=dict)  # e.g. rich snippet: rating, "Free · Android · Game"


class CertName(BaseModel):
    name: str  # e.g. "satta.example.gov.in"
    issuer: str = ""
    not_before: str = ""
    first_seen: str = ""


class DnsInfo(BaseModel):
    name: str
    a: list[str] = Field(default_factory=list)
    aaaa: list[str] = Field(default_factory=list)
    cname: list[str] = Field(default_factory=list)
    ns: list[str] = Field(default_factory=list)
    mx: list[str] = Field(default_factory=list)
    txt: list[str] = Field(default_factory=list)
    nxdomain: bool = False
    error: str | None = None


class RdapInfo(BaseModel):
    domain: str
    registered: str | None = None  # ISO date
    age_days: int | None = None
    registrar: str | None = None
    nameservers: list[str] = Field(default_factory=list)
    error: str | None = None


class Fingerprint(BaseModel):
    url: str
    server: str | None = None
    powered_by: str | None = None
    generator: str | None = None  # <meta name="generator">
    cms: str | None = None  # "wordpress" | "joomla" | "drupal" | "laravel" | ...
    cms_version: str | None = None
    signals: list[str] = Field(default_factory=list)  # human-readable evidence lines


class Score(BaseModel):
    score: int = Field(ge=0, le=100)
    reasons: list[str] = Field(default_factory=list)
    terms: list[str] = Field(default_factory=list)  # gambling/spam terms found


class DiffResult(BaseModel):
    similarity: float  # 0..1 visible-text similarity
    title_a: str = ""
    title_b: str = ""
    spam_terms_a: list[str] = Field(default_factory=list)
    spam_terms_b: list[str] = Field(default_factory=list)
    new_link_domains_b: list[str] = Field(default_factory=list)  # outbound domains in b not in a
    final_host_a: str = ""
    final_host_b: str = ""
    summary: str = ""


class SweepResult(BaseModel):
    domain: str
    robots_txt: str = ""
    sitemaps: list[str] = Field(default_factory=list)
    urls: list[str] = Field(default_factory=list)
    suspicious_urls: list[str] = Field(default_factory=list)
    error: str | None = None


class Soft404Result(BaseModel):
    domain: str
    probe_url: str
    status: int | None = None
    echoes_path: bool = False  # page title/body repeats the made-up path
    is_soft404: bool = False  # 200 for a nonsense path

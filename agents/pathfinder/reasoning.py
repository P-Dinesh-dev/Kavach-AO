"""Pathfinder's reasoning: from what the other agents saw, plus passive forensic facts, work out

1. what kind of compromise this is,
2. how the attacker most likely got in (ranked, each with its evidence and a confidence),
3. where the malicious code most likely lives (so the owner knows which file to open),
4. why it was never fixed, and
5. what the owner should do, in order.

Pure functions over plain dicts (Finding.model_dump() and the forensic tools' model_dump()), so this is unit
tested offline and never touches the network. Nothing here is a guess dressed up as fact: every conclusion
carries the evidence lines it rests on, and a conclusion without evidence is not made.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

# --------------------------------------------------------------------------------------------- models


class Cause(BaseModel):
    """One candidate way in, with the evidence that supports it."""

    vector: str  # short label, e.g. "Known vulnerability in revslider 4.6"
    detail: str  # one plain sentence for the site administrator
    score: float = Field(ge=0.0, le=1.0)
    confidence: str  # "high" | "medium" | "low"
    evidence: list[str] = Field(default_factory=list)


class RootCause(BaseModel):
    site: str
    compromise_type: str  # see COMPROMISE_TYPES
    compromise_label: str
    flags: list[str] = Field(default_factory=list)  # reinfected, partly_cleaned, attacker_search_console, ...
    mechanism: list[str] = Field(default_factory=list)  # how the spam is served, plain sentences
    malware_location: list[str] = Field(default_factory=list)  # where to look first
    entry: list[Cause] = Field(default_factory=list)  # ranked, best first
    why_unfixed: list[str] = Field(default_factory=list)
    checklist: list[str] = Field(default_factory=list)
    hacked_hosts: list[dict[str, str]] = Field(default_factory=list)  # [{host, role, reason}]
    first_seen: str | None = None
    days_hidden: int | None = None
    spam_kit: dict[str, Any] = Field(default_factory=dict)  # title template, path prefixes, destinations
    systemic_keys: dict[str, list[str]] = Field(default_factory=dict)  # ip, asn_org, vendor, campaign, software
    evidence_count: int = 0


COMPROMISE_TYPES: dict[str, str] = {
    "subdomain_takeover": "Subdomain takeover (a forgotten DNS record points to a server the attacker claimed)",
    "hosting_account": "Hosting account compromise (the control panel / mail hosts are serving spam)",
    "server_compromise": "Server-side compromise (code on the web server decides who sees the spam)",
    "content_injection": "Content injection (spam written into the site's pages or templates)",
    "feature_abuse": "Feature abuse (a search page or open redirect is used to show attacker content)",
    "stale_index": "Already cleaned: only Google's old copies are left",
    "unknown": "Not enough evidence to classify",
}

CONFIRMED_KINDS = {"cloaking", "redirect_hijack", "injected_spam"}
_SERVICE_ROLES = {"service_panel"}
_FORGOTTEN_ROLES = {"staging", "legacy"}
_SEARCHY = re.compile(r"[?&](s|q|query|search|keyword|k)=|/search(/|\?|$)", re.I)


# ------------------------------------------------------------------------------------------- helpers


def _host(url: str | None) -> str:
    if not url:
        return ""
    h = urlsplit(url if "://" in url else f"https://{url}").hostname or ""
    return h.lower()


def _bare(host: str) -> str:
    return host.lower().removeprefix("www.")


def _by_kind(findings: list[dict[str, Any]], *kinds: str) -> list[dict[str, Any]]:
    return [f for f in findings if f.get("kind") in kinds]


def _confidence(score: float) -> str:
    return "high" if score >= 0.7 else "medium" if score >= 0.45 else "low"


def _profiles(f: dict[str, Any]) -> dict[str, dict[str, Any]]:
    p = (f.get("data") or {}).get("profiles")
    return p if isinstance(p, dict) else {}


def _indexed_pages(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pages: list[dict[str, Any]] = []
    for f in _by_kind(findings, "indexed_spam"):
        for p in (f.get("data") or {}).get("pages") or []:
            if isinstance(p, dict) and p.get("url"):
                pages.append(p)
    return pages


def spam_urls(findings: list[dict[str, Any]]) -> list[str]:
    """Every spam page URL the other agents reported, first-seen order, deduped."""
    out: list[str] = []
    for f in findings:
        kind = f.get("kind")
        if kind in CONFIRMED_KINDS or kind == "suspect_url":
            u = f.get("url") or ""
            page = (f.get("data") or {}).get("page")
            for x in (page, u):
                if isinstance(x, str) and "://" in x and x not in out and urlsplit(x).path not in ("", "/"):
                    out.append(x)
    for p in _indexed_pages(findings):
        if p["url"] not in out:
            out.append(p["url"])
    return out


def hacked_hosts(site: str, findings: list[dict[str, Any]]) -> list[str]:
    """Hosts on the site's own domain that served spam (confirmed or indexed), main host first."""
    base = _bare(site)
    seen: list[str] = []
    for f in findings:
        if f.get("kind") not in CONFIRMED_KINDS | {"indexed_spam", "dangling_subdomain", "suspicious_subdomain"}:
            continue
        for u in [f.get("url"), (f.get("data") or {}).get("page")]:
            h = _host(u if isinstance(u, str) else None)
            if h and (h == base or h.endswith("." + base) or _bare(h) == base) and h not in seen:
                seen.append(h)
    for p in _indexed_pages(findings):
        h = _host(p["url"])
        if h and (h == base or h.endswith("." + base)) and h not in seen:
            seen.append(h)
    seen.sort(key=lambda h: (_bare(h) != base, h))
    return seen


def spam_kit(findings: list[dict[str, Any]]) -> dict[str, Any]:
    """A fingerprint of the spam kit: the title template, the URL path prefixes and the casino destinations."""
    pages = _indexed_pages(findings)
    titles = [str(p.get("title") or "") for p in pages]
    tails: Counter[str] = Counter()
    for t in titles:
        parts = [x.strip() for x in t.split(" - ") if x.strip()]
        if len(parts) >= 2:
            tails[" - ".join(parts[1:2])] += 1
    template = next((t for t, n in tails.most_common(1) if n >= 2), None)
    prefixes: Counter[str] = Counter()
    for u in spam_urls(findings):
        seg = [s for s in urlsplit(u).path.split("/") if s]
        if len(seg) >= 2:
            prefixes[seg[0].lower()] += 1
    destinations: list[str] = []
    for f in _by_kind(findings, "redirect_hijack"):
        for prof in _profiles(f).values():
            h = _host(prof.get("final_url"))
            if h and h not in destinations and not h.endswith((".gov.in", ".nic.in", ".ac.in", ".edu.in", ".res.in")):
                destinations.append(h)
        fh = (f.get("data") or {}).get("final_host")
        if isinstance(fh, str) and fh and fh not in destinations:
            destinations.append(fh.lower())
    return {
        "title_template": template,
        "path_prefixes": [p for p, n in prefixes.most_common(4) if n >= 2],
        "destinations": destinations[:5],
        "pages_seen": len(pages),
    }


# ----------------------------------------------------------------------------------------- mechanism


def mechanism(findings: list[dict[str, Any]], kit: dict[str, Any]) -> tuple[list[str], dict[str, bool]]:
    """Plain sentences on how the spam is served, plus the facts behind them."""
    facts = {
        "ua_cloak": False,  # Googlebot gets spam HTML that a desktop visitor does not
        "referrer_redirect": False,  # phones from Google are redirected off-site, desktop visitors are not
        "visible_injection": False,  # spam visible to every visitor
        "doorway": False,  # many generated pages under shared paths / one title template
        "normal_404": False,  # the site's own visitors get a 404 or a challenge page on spam URLs
    }
    for f in _by_kind(findings, "cloaking", "redirect_hijack"):
        prof = _profiles(f)
        g, d, m = prof.get("googlebot") or {}, prof.get("desktop") or {}, prof.get("mobile_google") or {}
        if g.get("spam_terms") and not d.get("spam_terms"):
            facts["ua_cloak"] = True
        dh, mh = _host(d.get("final_url")), _host(m.get("final_url"))
        if mh and dh and mh != dh and not mh.endswith((".gov.in", ".nic.in", ".ac.in", ".edu.in", ".res.in")):
            facts["referrer_redirect"] = True
        if d.get("status") in (404, 403, 410) or "just a moment" in str(d.get("title") or "").lower():
            facts["normal_404"] = True
    if _by_kind(findings, "injected_spam"):
        facts["visible_injection"] = True
    if kit.get("title_template") or len(kit.get("path_prefixes") or []) >= 1 and kit.get("pages_seen", 0) >= 5:
        facts["doorway"] = True

    lines: list[str] = []
    if facts["ua_cloak"]:
        lines.append(
            "The server sends different HTML to Google's crawler than to a normal visitor, so the decision is made "
            "on the server before the page is sent (not by the browser)."
        )
    if facts["referrer_redirect"]:
        lines.append("Visitors arriving from a Google result on a phone are redirected to a gambling site; others are not.")
    if facts["normal_404"]:
        lines.append("The site's own staff and direct visitors get a 404 or an empty page on the same addresses.")
    if facts["doorway"]:
        tmpl = kit.get("title_template")
        pre = ", ".join(f"/{p}/" for p in kit.get("path_prefixes") or [])
        what = f'titled "... - {tmpl}"' if tmpl else "with machine-made titles"
        lines.append(
            f"Hundreds of fake pages {what}{f' under {pre}' if pre else ''} are generated on the fly: they are not "
            "real pages in the site's content system."
        )
    if facts["visible_injection"] and not facts["ua_cloak"]:
        lines.append("Gambling text is written into real pages and is visible to every visitor.")
    return lines, facts


def malware_location(facts: dict[str, bool], cms: str | None, server: str | None, roles: set[str]) -> list[str]:
    """Where to look first, from how the spam is served and what the site runs on."""
    out: list[str] = []
    if "service_panel" in roles:
        out.append(
            "The hosting account itself: the control-panel and mail hosts serve the spam, so check every site and "
            "file under that hosting account, not only the website."
        )
    if facts["ua_cloak"] or facts["doorway"] or facts["referrer_redirect"]:
        if cms == "wordpress":
            out.append(
                "A PHP loader that runs before WordPress: check .htaccess for RewriteRules you did not write, the top "
                "of index.php and wp-config.php, the theme's functions.php, mu-plugins, and any .php file inside "
                "wp-content/uploads (uploads should never contain PHP)."
            )
        elif server and "iis" in server.lower():
            out.append("web.config rewrite rules and global.asax / HTTP modules on the IIS server.")
        else:
            out.append(
                "Server-side code in the web root: .htaccess RewriteRules that send unknown addresses to a PHP file, "
                "and recently changed .php files near index.php."
            )
    if facts["visible_injection"]:
        target = "posts, pages and widget settings in the WordPress database" if cms == "wordpress" else "page content"
        out.append(f"The {target} and the theme's header/footer templates, where the gambling text is stored.")
    if facts["referrer_redirect"] and not facts["ua_cloak"]:
        out.append("An injected <script> in the theme header/footer or in database settings that redirects phones.")
    return out


# ------------------------------------------------------------------------------------------- causes


def rank_entry(
    findings: list[dict[str, Any]],
    software: dict[str, Any] | None,
    roles: dict[str, str],
    shared: dict[str, list[str]],
) -> list[Cause]:
    """Candidate ways in, best first. Only causes with evidence are listed."""
    causes: list[Cause] = []

    def add(vector: str, detail: str, score: float, evidence: list[str]) -> None:
        causes.append(Cause(vector=vector, detail=detail, score=round(min(score, 0.98), 2),
                            confidence=_confidence(score), evidence=evidence))

    for f in _by_kind(findings, "dangling_subdomain"):
        d = f.get("data") or {}
        add("Subdomain takeover through a stale DNS record",
            "A subdomain still points (CNAME) to an outside service nobody owns any more, so an attacker claimed it.",
            0.9, [str(f.get("summary") or ""), f"CNAME: {d.get('cname') or d.get('target') or 'see finding'}"])

    panel = [h for h, r in roles.items() if r in _SERVICE_ROLES]
    if panel:
        add("Hosting control-panel (cPanel) or mail account credentials",
            "Spam is served from the hosting control panel and mail hosts, which points to the hosting account login "
            "rather than a bug in the website.", 0.65, [f"hacked host {h} ({roles[h]})" for h in panel])

    for h, r in roles.items():
        if r in _FORGOTTEN_ROLES:
            add(f"Unmaintained {r} copy: {h}",
                f"{h} looks like a {r} copy of the site that nobody updates; old copies keep old, vulnerable code "
                "and often share the live site's passwords.", 0.55, [f"hacked host {h} is a {r} host"])

    for exp in (software or {}).get("exposures") or []:
        comp = exp.get("component") or {}
        name, ver, kind = comp.get("name"), comp.get("version"), comp.get("kind")
        if kind == "library":
            # Browser-side libraries (jQuery and the like) run in the visitor's browser: their flaws are XSS,
            # which cannot give an attacker write access to the server, so they are never the way in.
            continue
        cves = exp.get("cves") or []
        eol = exp.get("eol") or {}
        top = sorted(cves, key=lambda c: -(c.get("cvss") or 0))[:3]
        maxc = exp.get("max_cvss") or 0
        ev = [str(comp.get("evidence") or f"{name} {ver}")]
        ev += [f"{c.get('id')} (CVSS {c.get('cvss')}): {c.get('summary')}" for c in top]
        if eol.get("eol"):
            ev.append(f"{name} {eol.get('cycle')} out of support since {eol.get('eol_date') or 'an earlier date'}")
        if maxc >= 7.0:
            add(f"Known vulnerability in {name} {ver}",
                f"The site runs {name} {ver}, which has publicly known flaws ({', '.join(c.get('id', '') for c in top)}) "
                "that attackers scan the internet for.", 0.5 + min(maxc, 10) / 25 + (0.05 if eol.get("eol") else 0), ev)
        elif eol.get("eol") and kind in ("cms", "language", "server"):
            add(f"Unsupported {name} {ver}",
                f"{name} {ver} no longer gets security fixes, so any flaw found since is still open on this site.",
                0.45, ev)

    for f in _by_kind(findings, "outdated_software"):
        d = f.get("data") or {}
        if not any(c.vector.endswith(f"{d.get('cms')} {d.get('version')}") for c in causes):
            add(f"Outdated {d.get('cms')} {d.get('version')}",
                f"The site runs {d.get('cms')} {d.get('version')}, older than the safe line {d.get('min_safe')}.",
                0.45, [str(f.get("summary") or "")])

    for key, sites in shared.items():
        kind, _, value = key.partition(":")
        others = len(sites) - 1
        if others <= 0:
            continue
        if kind == "ip":
            add(f"Shared server with {others} other hacked site(s)",
                f"The site sits on server {value} with {others} other hacked official site(s); one weak site or one "
                "hosting login can expose every site on the server.", 0.5, [f"also on {value}: {', '.join(sites[:6])}"])
        elif kind == "vendor":
            add(f"Same web vendor as {others} other hacked site(s): {value}",
                "Sites built by the same vendor share code, plugins and often admin passwords.",
                0.4, [f"also built by {value}: {', '.join(sites[:6])}"])

    has_cms = any((c.get("kind") == "cms") for c in (software or {}).get("components") or [])
    if not causes and has_cms:
        add("Stolen or weak admin password",
            "No known software flaw is visible from outside; the usual cause then is a reused or weak admin password "
            "with no second factor.", 0.25, ["content system present, no known vulnerable component found"])
    if not causes:
        add("Not visible from outside",
            "The way in cannot be seen from outside the server; the site's own logs are needed (see the checklist).",
            0.1, [])
    causes.sort(key=lambda c: -c.score)
    return causes


def why_unfixed(
    findings: list[dict[str, Any]],
    facts: dict[str, bool],
    roles: dict[str, str],
    timeline: dict[str, Any] | None,
    history: list[dict[str, Any]],
    software: dict[str, Any] | None,
) -> tuple[list[str], list[str]]:
    """Reasons the site stayed hacked, and flags for the systemic view."""
    out: list[str] = []
    flags: list[str] = []
    if facts.get("ua_cloak") or facts.get("normal_404") or facts.get("referrer_redirect"):
        out.append("It is invisible to the people who run it: staff and direct visitors see a normal page or a 404; "
                   "only Google and phones arriving from Google see the spam.")
        flags.append("hidden_by_cloaking")
    if _by_kind(findings, "ownership_token"):
        out.append("The attacker added their own Google site-verification record, so they control how Google treats "
                   "the site and Google's hacked-site warnings may not reach the real owner.")
        flags.append("attacker_search_console")
    forgotten = [h for h, r in roles.items() if r in _FORGOTTEN_ROLES | _SERVICE_ROLES]
    if forgotten:
        out.append(f"The hacked host is not the main website ({', '.join(forgotten[:3])}), so nobody looks after it.")
        flags.append("unowned_asset")
    days = (timeline or {}).get("days_hidden")
    if isinstance(days, int) and days >= 30:
        out.append(f"It has been live for at least {days} days (first seen {(timeline or {}).get('first_seen')}).")
        flags.append("long_dwell")
    pages = _indexed_pages(findings)
    live = sum(1 for p in pages if p.get("live"))
    if pages and live < len(pages):
        if live == 0:
            out.append(f"All {len(pages)} spam pages Google lists are already gone: it was cleaned, but Google still "
                       "shows the old pages.")
            flags.append("cleaned_index_stale")
        else:
            out.append(f"{len(pages) - live} of {len(pages)} spam pages are already gone but {live} still answer: a "
                       "partial clean-up that removed pages but not the code that makes them.")
            flags.append("partly_cleaned")
    levels = [h.get("level") for h in history]
    if "green" in levels and levels and levels[-1] == "red" and levels.index("green") < len(levels) - 1:
        out.append("It was clean on an earlier check and is hacked again: the backdoor was never removed.")
        flags.append("reinfected")
    eols = [e for e in (software or {}).get("exposures") or [] if (e.get("eol") or {}).get("eol")]
    if eols:
        c = eols[0].get("component") or {}
        out.append(f"It runs software with no security support ({c.get('name')} {c.get('version')}), a sign that "
                   "nobody maintains the site after it was built.")
        flags.append("unmaintained_stack")
    return out, flags


def classify(
    findings: list[dict[str, Any]], facts: dict[str, bool], roles: dict[str, str]
) -> str:
    """The main compromise type."""
    if _by_kind(findings, "dangling_subdomain"):
        return "subdomain_takeover"
    if any(r in _SERVICE_ROLES for r in roles.values()):
        return "hosting_account"
    confirmed = bool(_by_kind(findings, *CONFIRMED_KINDS))
    pages = _indexed_pages(findings)
    if not confirmed and pages and not any(p.get("live") for p in pages):
        return "stale_index"
    urls = spam_urls(findings)
    if urls and sum(1 for u in urls if _SEARCHY.search(u)) >= max(1, len(urls) // 2):
        return "feature_abuse"
    if facts.get("ua_cloak") or facts.get("referrer_redirect") or facts.get("doorway"):
        return "server_compromise"
    if facts.get("visible_injection"):
        return "content_injection"
    return "unknown"


def checklist(ctype: str, locations: list[str], causes: list[Cause], flags: list[str]) -> list[str]:
    steps: list[str] = ["Take a full backup of the site and its database first, and keep it offline as evidence."]
    if ctype == "subdomain_takeover":
        steps.append("Delete or repoint the stale DNS record for the hacked subdomain at your DNS provider.")
    if ctype == "hosting_account":
        steps.append("Change the hosting control-panel (cPanel) and FTP passwords and turn on two-factor login.")
    steps += [f"Inspect: {loc}" for loc in locations[:3]]
    top = causes[0] if causes else None
    if top and top.vector.startswith(("Known vulnerability", "Unsupported", "Outdated")):
        steps.append(f"Update or remove the vulnerable software ({top.vector.split(' in ')[-1]}) before going back online.")
    if top and top.vector.startswith("Unmaintained"):
        steps.append("Take the old staging/legacy copy offline, or protect it with a password.")
    steps.append("Remove admin users you do not recognise and change every admin, database and FTP password.")
    if "attacker_search_console" in flags:
        steps.append("Delete Google verification files and DNS TXT records you did not add, then add yourself in "
                     "Google Search Console.")
    steps.append("Check the web server's access logs around the first-seen date for the first request to the "
                 "malicious file: that request shows exactly how they got in.")
    steps.append("After cleaning, ask Google to remove the spam pages (Search Console > Removals) and re-check with "
                 "Kavach after a week to confirm it has not come back.")
    return steps


# -------------------------------------------------------------------------------------------- entry


def analyse(
    site: str,
    findings: list[dict[str, Any]],
    *,
    software: dict[str, Any] | None = None,
    timeline: dict[str, Any] | None = None,
    roles: dict[str, dict[str, str]] | None = None,
    hosting: dict[str, dict[str, Any]] | None = None,
    vendors: list[str] | None = None,
    campaigns: list[dict[str, str]] | None = None,
    shared: dict[str, list[str]] | None = None,
    history: list[dict[str, Any]] | None = None,
) -> RootCause:
    """The whole root-cause analysis for one site. All inputs are plain dicts; missing facts are skipped."""
    site = _bare(site)
    kit = spam_kit(findings)
    lines, facts = mechanism(findings, kit)
    role_of = {h: (r or {}).get("role", "other") for h, r in (roles or {}).items()}
    comps = (software or {}).get("components") or []
    cms = next((c.get("name") for c in comps if c.get("kind") == "cms"), None)
    server = next((c.get("name") for c in comps if c.get("kind") == "server"), None)
    ctype = classify(findings, facts, role_of)
    locations = malware_location(facts, cms, server, set(role_of.values()))
    causes = rank_entry(findings, software, role_of, shared or {})
    reasons, flags = why_unfixed(findings, facts, role_of, timeline, history or [], software)

    keys: dict[str, list[str]] = {}
    for h in (hosting or {}).values():
        for ip in (h.get("ips") or [])[:1]:
            keys.setdefault("ip", []).append(ip)
        if h.get("asn_org"):
            keys.setdefault("asn_org", []).append(str(h["asn_org"]))
    if vendors:
        keys["vendor"] = list(dict.fromkeys(vendors))
    if campaigns:
        keys["campaign"] = list(dict.fromkeys(f"{c.get('host')}:{c.get('decoded')}" for c in campaigns))
    if kit.get("destinations"):
        keys["destination"] = list(kit["destinations"])
    if kit.get("title_template"):
        keys["kit_title"] = [str(kit["title_template"])]
    for c in comps:
        if c.get("kind") == "cms":
            keys.setdefault("software", []).append(f"{c.get('name')} {c.get('version') or '?'}")

    return RootCause(
        site=site,
        compromise_type=ctype,
        compromise_label=COMPROMISE_TYPES[ctype],
        flags=flags,
        mechanism=lines,
        malware_location=locations,
        entry=causes,
        why_unfixed=reasons,
        checklist=checklist(ctype, locations, causes, flags),
        hacked_hosts=[
            {"host": h, "role": (roles or {}).get(h, {}).get("role", "other"),
             "reason": (roles or {}).get(h, {}).get("reason", "")}
            for h in hacked_hosts(site, findings)
        ],
        first_seen=(timeline or {}).get("first_seen"),
        days_hidden=(timeline or {}).get("days_hidden"),
        spam_kit=kit,
        systemic_keys=keys,
        evidence_count=len(findings),
    )

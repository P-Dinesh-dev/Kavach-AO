// Pure: folds every scan's findings into one evidence index (sites, spam URLs, screenshots).
// No React here, so the Evidence page can be reskinned without touching this logic.

import type { Finding, Level, ScanDetail } from "./types";

export type UrlStatus = "confirmed" | "indexed_live" | "indexed" | "suspect";

/** Why a URL is listed. The page translates the code; `what` below is the English text (kept for UI 1). */
export type WhatCode =
  | "sitemap"
  | "hunterSearch"
  | "flagged"
  | "cloaking"
  | "redirect_hijack"
  | "injected_spam"
  | "gambling"
  | "indexedLive"
  | "indexedGone";

export type ViewProfile = "desktop" | "googlebot" | "mobile_google";
/** What one visitor type was served: a page with spam, a normal page, an error, no answer, or a redirect ("sentTo"). */
export type ViewState = "sentTo" | "noAnswer" | "error" | "spam" | "normal";

export interface ViewInfo {
  profile: ViewProfile;
  state: ViewState;
  host: string | null; // for "sentTo": where phones were sent
  status: number | null; // for "error": the HTTP status
}

export interface SpamUrl {
  url: string;
  host: string;
  status: UrlStatus;
  what: string; // short human description (English; UI 2 uses whatCode and the fields after it)
  whatCode: WhatCode;
  whatQuery: string | null; // hunterSearch: the search that found the URL
  whatReason: string | null; // the reason the finding gave, shown after the description
  whatTerms: string[]; // gambling: up to four terms found in the page
  scanId: string;
  title: string | null;
  // What each visitor type was served, from a live three-view check, e.g.
  // ["Normal visitors: 404", "Googlebot: spam page", "Phones from Google: sent to k777.cool"].
  views: string[] | null; // English lines (UI 1); the page uses viewInfo
  viewInfo: ViewInfo[] | null;
}

export interface SiteEvidence {
  host: string;
  level: Level | "suspect";
  risk: number | null;
  confirmed: boolean; // a live browser check saw the hack
  headline: string | null;
  latestScanId: string | null; // newest finished scan of this host (verdict + report links)
  scanIds: string[];
  urls: SpamUrl[];
  screenshots: string[]; // evidence-relative paths
  lab: boolean;
  // A live check saw the site serve spam to Google or to phones from Google, but not to normal visitors.
  // Opening its links in an ordinary browser then shows a 404 or the normal site.
  hidesFromVisitors: boolean;
  // Hosts of this site that have spam links, e.g. telangana.gov.in groups tslsa.telangana.gov.in and others.
  subdomains: { host: string; urls: number }[];
}

const RANK: Record<UrlStatus, number> = { confirmed: 3, indexed_live: 2, indexed: 1, suspect: 0 };
const LEVEL_RANK: Record<string, number> = { suspect: 0, unknown: 1, green: 2, amber: 3, red: 4 };

const KIND_TEXT: Record<string, string> = {
  cloaking: "Google is shown spam that visitors do not see",
  redirect_hijack: "Phones from Google are redirected to betting sites",
  injected_spam: "Spam words or hidden links in the page",
};

const WHAT_ENGLISH: Record<Exclude<WhatCode, "hunterSearch">, string> = {
  sitemap: "Listed in the site's own sitemap",
  flagged: "Flagged as suspicious",
  cloaking: KIND_TEXT.cloaking,
  redirect_hijack: KIND_TEXT.redirect_hijack,
  injected_spam: KIND_TEXT.injected_spam,
  gambling: "Gambling text planted in the page",
  indexedLive: "Indexed by Google and still live",
  indexedGone: "Indexed by Google (no longer loads)",
};

/** The finding kinds a live Chameleon or victim check can confirm, by their reason code. */
const CHAMELEON_CODE: Partial<Record<string, WhatCode>> = {
  cloaking: "cloaking",
  redirect_hijack: "redirect_hijack",
  injected_spam: "injected_spam",
};

const VIEW_LABEL: Record<ViewProfile, string> = {
  desktop: "Normal visitors",
  googlebot: "Googlebot",
  mobile_google: "Phones from Google",
};

/** The English line for one visitor view, e.g. "Googlebot: spam page". */
export function viewEnglish(v: ViewInfo): string {
  const text =
    v.state === "sentTo"
      ? `sent to ${v.host ?? ""}`
      : v.state === "noAnswer"
        ? "no answer"
        : v.state === "error"
          ? `${v.status} error`
          : v.state === "spam"
            ? "spam page"
            : "normal page";
  return `${VIEW_LABEL[v.profile]}: ${text}`;
}

/** The English description of a URL, built from its code and details. */
function whatEnglish(code: WhatCode, query: string | null, reason: string | null, terms: string[]): string {
  let base = code === "hunterSearch" ? `Found in Google search (${query ?? "hunt"})` : WHAT_ENGLISH[code];
  if (code === "gambling" && terms.length) base += ` (${terms.join(", ")})`;
  return reason !== null ? `${base}: ${reason}` : base;
}

interface WhatDetail {
  query?: string | null;
  reason?: string | null;
  terms?: string[];
}

/** One SpamUrl with its English description and view lines filled in from the structured fields. */
function spamUrl(
  base: { url: string; status: UrlStatus; scanId: string; title: string | null; viewInfo: ViewInfo[] | null },
  code: WhatCode,
  detail: WhatDetail = {},
): SpamUrl {
  const query = detail.query ?? null;
  const reason = detail.reason ?? null;
  const terms = detail.terms ?? [];
  return {
    url: base.url,
    host: hostOf(base.url),
    status: base.status,
    what: whatEnglish(code, query, reason, terms),
    whatCode: code,
    whatQuery: query,
    whatReason: reason,
    whatTerms: terms,
    scanId: base.scanId,
    title: base.title,
    views: base.viewInfo ? base.viewInfo.map(viewEnglish) : null,
    viewInfo: base.viewInfo,
  };
}

/** Site key: lower-case host without a leading "www.", so www.x and x group together. */
export function hostOf(raw: string): string {
  let host: string;
  try {
    host = new URL(raw.includes("://") ? raw : `https://${raw}`).hostname.toLowerCase();
  } catch {
    host = raw.toLowerCase();
  }
  return host.replace(/^www\./, "");
}

const OFFICIAL_SUFFIXES = ["gov.in", "nic.in", "ac.in", "edu.in", "res.in"];

/**
 * The site a host belongs to, so one organisation's subdomains share one card:
 * tslsa.telangana.gov.in and www.telangana.gov.in both give telangana.gov.in; www04.iima.ac.in gives iima.ac.in.
 * State NIC and state gov.in portals (x.ap.nic.in, x.ap.gov.in) host many separate departments, so those keep
 * the department level: apmsidc.ap.nic.in stays apmsidc.ap.nic.in. Other hosts only lose a leading "www.".
 */
export function siteKey(raw: string): string {
  const host = hostOf(raw);
  const suffix = OFFICIAL_SUFFIXES.find((s) => host === s || host.endsWith(`.${s}`));
  if (!suffix) return host;
  const labels = host.split(".");
  const keep = suffix.split(".").length + 1; // organisation + suffix
  if (labels.length <= keep) return host;
  const org = labels[labels.length - keep];
  const statePortal = org.length === 2 && (suffix === "nic.in" || suffix === "gov.in");
  return labels.slice(-(statePortal ? keep + 1 : keep)).join(".");
}

export function isLabHost(host: string): boolean {
  return host === "127.0.0.1" || host === "localhost" || host.endsWith(".test");
}

function str(v: unknown): string | null {
  return typeof v === "string" && v.length > 0 ? v : null;
}

/** Screenshot paths from a finding's evidence rows (API returns objects, older rows strings). */
function screenshotsOf(f: Finding): string[] {
  const out: string[] = [];
  for (const ev of (f.evidence ?? []) as unknown[]) {
    if (ev && typeof ev === "object") {
      const row = ev as Record<string, unknown>;
      const path = str(row.file_path);
      if (row.type === "screenshot" && path) out.push(path);
    }
  }
  return out;
}

const HIDING_KINDS = new Set(["cloaking", "redirect_hijack"]);

function hostOrNull(raw: string): string | null {
  try {
    return new URL(raw).hostname.replace(/^www\./, "");
  } catch {
    return null;
  }
}

/** One entry per visitor type from a Chameleon finding's stored profiles. Null when there are none. */
export function viewInfoOf(f: Finding): ViewInfo[] | null {
  const profiles = f.data.profiles;
  if (!profiles || typeof profiles !== "object") return null;
  const target = f.kind === "redirect_hijack" ? /redirected from \S+ to (\S+?)\.?$/.exec(f.summary ?? "")?.[1] : undefined;
  const out: ViewInfo[] = [];
  for (const profile of ["desktop", "googlebot", "mobile_google"] as const) {
    const v = (profiles as Record<string, unknown>)[profile];
    if (!v || typeof v !== "object") continue;
    const view = v as Record<string, unknown>;
    const status = typeof view.status === "number" ? view.status : null;
    const terms = Array.isArray(view.spam_terms) ? view.spam_terms.length : 0;
    if (profile === "mobile_google" && target) out.push({ profile, state: "sentTo", host: hostOrNull(target) ?? target, status });
    else if (status === null) out.push({ profile, state: "noAnswer", host: null, status: null });
    else if (status >= 400) out.push({ profile, state: "error", host: null, status });
    else if (terms > 0) out.push({ profile, state: "spam", host: null, status });
    else out.push({ profile, state: "normal", host: null, status });
  }
  return out.length ? out : null;
}

/** The English view lines for a finding (UI 1). Null when there are none. */
export function viewsOf(f: Finding): string[] | null {
  const infos = viewInfoOf(f);
  return infos ? infos.map(viewEnglish) : null;
}

function urlsOf(f: Finding, scanId: string): SpamUrl[] {
  const out: SpamUrl[] = [];
  const url = str(f.url);
  if (f.kind === "suspect_url" && url) {
    const reasons = Array.isArray(f.data.reasons) ? (f.data.reasons as unknown[]).filter((r) => typeof r === "string") : [];
    const reason = reasons.length ? reasons[0] : null;
    const base = { url, status: "suspect" as const, scanId, title: null, viewInfo: null };
    if (f.agent === "sweeper") out.push(spamUrl(base, "sitemap", { reason }));
    else if (f.agent === "hunter") out.push(spamUrl(base, "hunterSearch", { query: str(f.data.query), reason }));
    else out.push(spamUrl(base, "flagged", { reason }));
  }
  const code = CHAMELEON_CODE[f.kind];
  if ((f.agent === "chameleon" || f.agent === "victim_sim") && url && code) {
    out.push(spamUrl({ url, status: "confirmed", scanId, title: null, viewInfo: viewInfoOf(f) }, code));
  }
  if (f.agent === "locksmith" && f.kind === "injected_spam" && url) {
    // Locksmith read the live page and found the gambling text in it.
    const terms = Array.isArray(f.data.terms) ? (f.data.terms as unknown[]).filter((x) => typeof x === "string") : [];
    out.push(spamUrl({ url, status: "confirmed", scanId, title: null, viewInfo: null }, "gambling", { terms: terms.slice(0, 4) }));
  }
  if (f.agent === "librarian" && Array.isArray(f.data.pages)) {
    for (const p of f.data.pages as unknown[]) {
      if (!p || typeof p !== "object") continue;
      const page = p as Record<string, unknown>;
      const pu = str(page.url);
      if (!pu) continue;
      const live = page.live === true;
      out.push(
        spamUrl(
          { url: pu, status: live ? "indexed_live" : "indexed", scanId, title: str(page.title), viewInfo: null },
          live ? "indexedLive" : "indexedGone",
          { reason: str(page.reason) },
        ),
      );
    }
  }
  return out;
}

/** Per visitor type, prefer the more specific view ("sent to x" over "normal page"). */
function mergeViews(a: ViewInfo[] | null, b: ViewInfo[] | null): ViewInfo[] | null {
  if (!a) return b;
  if (!b) return a;
  const byProfile = new Map<ViewProfile, ViewInfo>();
  for (const v of [...b, ...a]) {
    const prev = byProfile.get(v.profile);
    if (!prev || v.state === "sentTo" || (prev.state === "normal" && v.state !== "normal")) byProfile.set(v.profile, v);
  }
  return [...byProfile.values()];
}

/** One entry per host, worst first. Lab hosts are kept but flagged so the page can set them apart. */
export function buildEvidence(scans: ScanDetail[], watchlist: Set<string>): SiteEvidence[] {
  const sites = new Map<string, SiteEvidence>();
  const site = (host: string): SiteEvidence => {
    let s = sites.get(host);
    if (!s) {
      s = {
        host,
        level: "suspect",
        risk: null,
        confirmed: false,
        headline: null,
        latestScanId: null,
        scanIds: [],
        urls: [],
        screenshots: [],
        lab: isLabHost(host),
        hidesFromVisitors: false,
        subdomains: [],
      };
      sites.set(host, s);
    }
    return s;
  };

  // Newest first, so the first finished scan seen for a host is its latest. A site groups several hosts;
  // it shows the worst of their latest results, and links to the newest scan of any of them.
  const ordered = [...scans].sort((a, b) => Date.parse(b.started ?? "") - Date.parse(a.started ?? ""));
  const hostLatest = new Set<string>();
  // URLs a live Chameleon check found clean: their "suspect" entries are cleared false alarms, not evidence.
  const checkedClean = new Set<string>();
  for (const scan of scans) {
    for (const f of scan.findings ?? []) {
      const u = str(f.url);
      if (f.agent === "chameleon" && f.kind === "clean" && u) checkedClean.add(u);
    }
  }
  const worse = (a: number | null, b: number | null) => (b ?? -1) > (a ?? -1);
  for (const scan of ordered) {
    if (scan.kind !== "hunt" && scan.kind !== "sweep" && scan.kind !== "twins") {
      const host = hostOf(scan.target || scan.domain);
      const s = site(siteKey(host));
      s.scanIds.push(scan.id);
      if (scan.status === "done" && !hostLatest.has(host)) {
        hostLatest.add(host);
        const first = !s.latestScanId;
        if (first) s.latestScanId = scan.id;
        const level = scan.level ?? "unknown";
        if (first || LEVEL_RANK[level] > LEVEL_RANK[s.level] || (level === s.level && worse(s.risk, scan.risk_score))) {
          s.level = level;
          s.risk = scan.risk_score;
          s.headline = scan.headline;
        }
      }
    }
    for (const f of scan.findings ?? []) {
      for (const u of urlsOf(f, scan.id)) {
        if (u.status === "suspect" && checkedClean.has(u.url)) continue;
        const s = site(siteKey(u.host));
        s.urls.push(u);
        if (u.status === "confirmed") s.confirmed = true;
      }
      if (f.agent === "chameleon") {
        const key = siteKey(str(f.url) ?? scan.target);
        for (const p of screenshotsOf(f)) site(key).screenshots.push(p);
        if (HIDING_KINDS.has(f.kind)) site(key).hidesFromVisitors = true;
      }
    }
  }

  for (const s of sites.values()) {
    if (watchlist.has(s.host)) s.confirmed = true;
    // Same URL from several scans or findings: keep the strongest status, and merge the per-visitor
    // views (a redirect finding knows where phones were sent; a cloaking finding of the same URL does not).
    const best = new Map<string, SpamUrl>();
    for (const u of s.urls) {
      const prev = best.get(u.url);
      if (!prev || RANK[u.status] > RANK[prev.status] || (!prev.title && u.title)) {
        best.set(u.url, { ...u, viewInfo: mergeViews(u.viewInfo, prev?.viewInfo ?? null) });
      } else {
        prev.viewInfo = mergeViews(prev.viewInfo, u.viewInfo);
      }
    }
    s.urls = [...best.values()]
      .map((u) => ({ ...u, views: u.viewInfo ? u.viewInfo.map(viewEnglish) : null }))
      .sort((a, b) => RANK[b.status] - RANK[a.status] || a.url.localeCompare(b.url));
    s.screenshots = [...new Set(s.screenshots)];
    const perHost = new Map<string, number>();
    for (const u of s.urls) perHost.set(u.host, (perHost.get(u.host) ?? 0) + 1);
    s.subdomains = [...perHost.entries()]
      .map(([host, urls]) => ({ host, urls }))
      .sort((a, b) => b.urls - a.urls || a.host.localeCompare(b.host));
  }

  const weight = (s: SiteEvidence) =>
    (s.lab ? -1000 : 0) + (s.confirmed ? 500 : 0) + (s.level === "red" ? 200 : s.level === "amber" ? 100 : 0) + s.urls.length;
  return [...sites.values()].sort((a, b) => weight(b) - weight(a) || a.host.localeCompare(b.host));
}

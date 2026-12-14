// Pure: folds every scan's findings into one evidence index (sites, spam URLs, screenshots).
// No React here, so the Evidence page can be reskinned without touching this logic.

import type { Finding, Level, ScanDetail } from "./types";

export type UrlStatus = "confirmed" | "indexed_live" | "indexed" | "suspect";

export interface SpamUrl {
  url: string;
  host: string;
  status: UrlStatus;
  what: string; // short human description
  scanId: string;
  title: string | null;
  // What each visitor type was served, from a live three-view check, e.g.
  // ["Normal visitors: 404", "Googlebot: spam page", "Phones from Google: sent to k777.cool"].
  views: string[] | null;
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

/** One line per visitor type from a Chameleon finding's stored profiles. Null when there are none. */
export function viewsOf(f: Finding): string[] | null {
  const profiles = f.data.profiles;
  if (!profiles || typeof profiles !== "object") return null;
  const target = f.kind === "redirect_hijack" ? /redirected from \S+ to (\S+?)\.?$/.exec(f.summary ?? "")?.[1] : undefined;
  const label: Record<string, string> = {
    desktop: "Normal visitors",
    googlebot: "Googlebot",
    mobile_google: "Phones from Google",
  };
  const out: string[] = [];
  for (const key of ["desktop", "googlebot", "mobile_google"]) {
    const v = (profiles as Record<string, unknown>)[key];
    if (!v || typeof v !== "object") continue;
    const view = v as Record<string, unknown>;
    const status = typeof view.status === "number" ? view.status : null;
    const terms = Array.isArray(view.spam_terms) ? view.spam_terms.length : 0;
    let text: string;
    if (key === "mobile_google" && target) text = `sent to ${hostOrNull(target) ?? target}`;
    else if (status === null) text = "no answer";
    else if (status >= 400) text = `${status} error`;
    else if (terms > 0) text = "spam page";
    else text = "normal page";
    out.push(`${label[key]}: ${text}`);
  }
  return out.length ? out : null;
}

function urlsOf(f: Finding, scanId: string): SpamUrl[] {
  const out: SpamUrl[] = [];
  const url = str(f.url);
  if (f.kind === "suspect_url" && url) {
    const reasons = Array.isArray(f.data.reasons) ? (f.data.reasons as unknown[]).filter((r) => typeof r === "string") : [];
    const why = reasons.length ? ": " + reasons[0] : "";
    const where =
      f.agent === "sweeper"
        ? "Listed in the site's own sitemap"
        : f.agent === "hunter"
          ? `Found in Google search (${str(f.data.query) ?? "hunt"})`
          : "Flagged as suspicious";
    out.push({ url, host: hostOf(url), status: "suspect", what: `${where}${why}`, scanId, title: null, views: null });
  }
  if ((f.agent === "chameleon" || f.agent === "victim_sim") && url && KIND_TEXT[f.kind]) {
    out.push({ url, host: hostOf(url), status: "confirmed", what: KIND_TEXT[f.kind], scanId, title: null, views: viewsOf(f) });
  }
  if (f.agent === "locksmith" && f.kind === "injected_spam" && url) {
    // Locksmith read the live page and found the gambling text in it.
    const terms = Array.isArray(f.data.terms) ? (f.data.terms as unknown[]).filter((x) => typeof x === "string") : [];
    out.push({
      url,
      host: hostOf(url),
      status: "confirmed",
      what: `Gambling text planted in the page${terms.length ? ` (${terms.slice(0, 4).join(", ")})` : ""}`,
      scanId,
      title: null,
      views: null,
    });
  }
  if (f.agent === "librarian" && Array.isArray(f.data.pages)) {
    for (const p of f.data.pages as unknown[]) {
      if (!p || typeof p !== "object") continue;
      const page = p as Record<string, unknown>;
      const pu = str(page.url);
      if (!pu) continue;
      const live = page.live === true;
      out.push({
        url: pu,
        host: hostOf(pu),
        status: live ? "indexed_live" : "indexed",
        what: `${live ? "Indexed by Google and still live" : "Indexed by Google (no longer loads)"}${str(page.reason) ? ": " + str(page.reason) : ""}`,
        scanId,
        title: str(page.title),
        views: null,
      });
    }
  }
  return out;
}

/** Per visitor type, prefer the more specific line ("sent to x" over "normal page"). */
function mergeViews(a: string[] | null, b: string[] | null): string[] | null {
  if (!a) return b;
  if (!b) return a;
  const byKey = new Map<string, string>();
  for (const line of [...b, ...a]) {
    const key = line.split(":")[0];
    const prev = byKey.get(key);
    if (!prev || line.includes("sent to") || (prev.endsWith("normal page") && !line.endsWith("normal page"))) byKey.set(key, line);
  }
  return [...byKey.values()];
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
        best.set(u.url, { ...u, views: mergeViews(u.views, prev?.views ?? null) });
      } else {
        prev.views = mergeViews(prev.views, u.views);
      }
    }
    s.urls = [...best.values()].sort((a, b) => RANK[b.status] - RANK[a.status] || a.url.localeCompare(b.url));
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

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
}

const RANK: Record<UrlStatus, number> = { confirmed: 3, indexed_live: 2, indexed: 1, suspect: 0 };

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

function urlsOf(f: Finding, scanId: string): SpamUrl[] {
  const out: SpamUrl[] = [];
  const url = str(f.url);
  if (f.agent === "hunter" && f.kind === "suspect_url" && url) {
    const reasons = Array.isArray(f.data.reasons) ? (f.data.reasons as unknown[]).filter((r) => typeof r === "string") : [];
    out.push({
      url,
      host: hostOf(url),
      status: "suspect",
      what: `Found in Google search (${str(f.data.query) ?? "hunt"})${reasons.length ? ": " + reasons[0] : ""}`,
      scanId,
      title: null,
    });
  }
  if (f.agent === "chameleon" && url && KIND_TEXT[f.kind]) {
    out.push({ url, host: hostOf(url), status: "confirmed", what: KIND_TEXT[f.kind], scanId, title: null });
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
      });
    }
  }
  return out;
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
      };
      sites.set(host, s);
    }
    return s;
  };

  // Newest first, so the first finished scan seen for a host is its latest.
  const ordered = [...scans].sort((a, b) => Date.parse(b.started ?? "") - Date.parse(a.started ?? ""));
  for (const scan of ordered) {
    if (scan.kind !== "hunt") {
      const s = site(hostOf(scan.target || scan.domain));
      s.scanIds.push(scan.id);
      if (!s.latestScanId && scan.status === "done") {
        s.latestScanId = scan.id;
        s.level = scan.level ?? "unknown";
        s.risk = scan.risk_score;
        s.headline = scan.headline;
      }
    }
    for (const f of scan.findings ?? []) {
      for (const u of urlsOf(f, scan.id)) {
        const s = site(u.host);
        s.urls.push(u);
        if (u.status === "confirmed") s.confirmed = true;
      }
      if (f.agent === "chameleon") {
        const host = hostOf(str(f.url) ?? scan.target);
        for (const p of screenshotsOf(f)) site(host).screenshots.push(p);
      }
    }
  }

  for (const s of sites.values()) {
    if (watchlist.has(s.host)) s.confirmed = true;
    // Same URL from several scans: keep the strongest status.
    const best = new Map<string, SpamUrl>();
    for (const u of s.urls) {
      const prev = best.get(u.url);
      if (!prev || RANK[u.status] > RANK[prev.status] || (!prev.title && u.title)) best.set(u.url, u);
    }
    s.urls = [...best.values()].sort((a, b) => RANK[b.status] - RANK[a.status] || a.url.localeCompare(b.url));
    s.screenshots = [...new Set(s.screenshots)];
  }

  const weight = (s: SiteEvidence) =>
    (s.lab ? -1000 : 0) + (s.confirmed ? 500 : 0) + (s.level === "red" ? 200 : s.level === "amber" ? 100 : 0) + s.urls.length;
  return [...sites.values()].sort((a, b) => weight(b) - weight(a) || a.host.localeCompare(b.host));
}

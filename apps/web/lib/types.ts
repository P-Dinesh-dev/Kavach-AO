// TypeScript mirrors of agents/core/events.py, agents/core/finding.py and CONTRACT.md.
// Keep in sync with the Python side. Unknown fields are allowed (Event.data is open).

export type EventType =
  | "status" // data.state in queued | running | done | failed | skipped
  | "step"
  | "tool_call"
  | "tool_result"
  | "llm_call"
  | "pii_redacted" // data.counts: personal details masked before a model call
  | "finding"
  | "screenshot"
  | "cursor"
  | "click"
  | "type"
  | "navigate"
  | "desktop" // data: { desktop_id, novnc_url }
  | "report_chunk" // data: { text }
  | "verdict"
  | "error"
  | "log";

export interface Event {
  id: string;
  scan_id: string;
  agent: string; // "chameleon", ... or "orchestrator"
  type: EventType;
  message: string;
  data: Record<string, unknown>;
  ts: string; // ISO 8601
}

export type Profile = "googlebot" | "mobile_google" | "desktop";

// Known kinds from finding.py. The (string & {}) keeps autocomplete while allowing new kinds.
export type FindingKind =
  | "suspect_url"
  | "cloaking"
  | "injected_spam"
  | "redirect_hijack"
  | "indexed_spam"
  | "ownership_token"
  | "dangling_subdomain"
  | "suspicious_subdomain"
  | "outdated_software"
  | "entry_point"
  | "lookalike_domain"
  | "clean"
  | "retry_later"
  | "report"
  | (string & {});

export interface Finding {
  agent: string;
  kind: FindingKind;
  severity: number; // 0-100
  summary: string;
  evidence: string[];
  url: string | null;
  data: Record<string, unknown>;
  created_at: string;
}

export type Level = "green" | "amber" | "red" | "unknown";

export interface Verdict {
  target: string;
  risk_score: number; // 0-100
  level: Level;
  headline: string;
  findings: Finding[];
}

export interface Scan {
  id: string;
  domain: string;
  target: string;
  kind: string; // "scan" | "hunt" (assumed; backend may add more)
  started: string | null;
  finished: string | null;
  risk_score: number | null;
  level: Level | null;
  headline: string | null;
  status: string;
}

// GET /api/scans/{id}: scan + findings + verdict (shape assumed from CONTRACT.md)
export interface ScanDetail extends Scan {
  findings: Finding[];
  verdict: Verdict | null;
}

export interface Desktop {
  id: string;
  novnc_url: string;
  busy: boolean;
  agent: string | null;
}

// Not specified in CONTRACT.md. Rendered generically; refine when the API is built.
export interface WatchItem {
  domain: string;
  target?: string | null;
  level?: Level | null;
  risk_score?: number | null;
  headline?: string | null;
  scan_id?: string | null;
  last_scan?: string | null;
  [key: string]: unknown;
}

// GET /api/stats: counts by state/sector. Shape not fixed; rendered generically.
export type Stats = Record<string, unknown>;

// Typed view of the data on a "screenshot" event.
export interface ScreenshotData {
  path: string;
  label: string;
  profile: Profile | null;
}

// ---- Citizen link check (POST /api/check) ---------------------------------

export type CheckVerdict =
  | "compromised"
  | "lookalike"
  | "dangerous"
  | "official"
  | "unknown"
  | "no_known_issues";

export interface CheckResult {
  url: string;
  host: string;
  verdict: CheckVerdict;
  reasons: string[];
  official: boolean;
  on_watchlist: boolean;
  lookalike_of: string | null;
  safe_browsing: { checked: boolean; threats: string[] };
  quick: {
    status: number | null;
    final_url: string;
    redirect_chain: string[];
    spam_terms: string[];
    title: string;
  };
  checked_at: string;
}

// ---- Public health stats (no domain names) --------------------------------

// GET /api/stats/timeseries?days=90
export interface TimeseriesPoint {
  date: string;
  red: number;
  amber: number;
  green: number;
  unknown: number;
}

// GET /api/stats/regions
export interface RegionRow {
  state: string | null;
  sector: string;
  scanned: number;
  compromised: number;
}

// GET /api/lookalikes (not yet shown in the UI)
export interface LookalikeRow {
  domain: string;
  resembles: string;
  similarity: number;
  age_days: number | null;
  first_seen: string | null;
  verdict: string;
}

// ---- Pathfinder root causes (GET /api/rootcauses) ------------------------------------------------

export interface RootCauseEntry {
  vector: string;
  detail: string;
  score: number;
  confidence: "high" | "medium" | "low" | string;
  evidence: string[];
}

export interface RootCauseSite {
  site: string;
  scan_id: string | null;
  created_at: string | null;
  summary: string | null;
  compromise_type: string | null;
  compromise_label: string | null;
  entry: RootCauseEntry[];
  entry_category: string;
  flags: string[];
  why_unfixed: string[];
  malware_location: string[];
  checklist: string[];
  mechanism: string[];
  hacked_hosts: { host: string; role: string; reason: string }[];
  first_seen: string | null;
  days_hidden: number | null;
  spam_kit: { title_template?: string | null; path_prefixes?: string[]; destinations?: string[]; pages_seen?: number };
  narrative: string;
}

export interface RootCauseCount {
  key: string;
  label: string;
  count: number;
}

export interface RootCauseCluster {
  kind: string;
  value: string;
  sites: string[];
  count: number;
}

export interface RootCauses {
  sites: RootCauseSite[];
  total: number;
  by_type: Record<string, number>;
  by_entry: RootCauseCount[];
  by_flag: RootCauseCount[];
  dwell: { dated: number; median_days: number | null; max_days: number | null; max_site: string | null };
  clusters: RootCauseCluster[];
  findings: string[];
}

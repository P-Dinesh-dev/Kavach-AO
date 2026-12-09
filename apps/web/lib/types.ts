// TypeScript mirrors of agents/core/events.py, agents/core/finding.py and CONTRACT.md.
// Keep in sync with the Python side. Unknown fields are allowed (Event.data is open).

export type EventType =
  | "status" // data.state in queued | running | done | failed | skipped
  | "step"
  | "tool_call"
  | "tool_result"
  | "llm_call"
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

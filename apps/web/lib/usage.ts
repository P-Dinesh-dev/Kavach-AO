// Types, pure helpers and the fetch for the /usage page (GET /api/usage).
// Helpers are pure so they can be unit-tested without a DOM.
// Fingerprints are the only key material the API returns; never display anything else as a key.

import { ApiError } from "./api";
import { API } from "./config";
import { getSessionToken, logout, redirectToLogin } from "./auth";

export type UsageStatus = "ok" | "warn" | "exhausted" | "unknown" | "not_configured";

export interface UsageLimit {
  label: string;
  used: number | null;
  limit: number | null;
  unit: string;
  period: string; // "day" | "month" | "once" | other
  percent: number | null;
  reset_at: string | null;
}

export interface UsageProvider {
  id: string;
  name: string;
  category: string; // "llm" | "search" | "database" | "tracing" | "hosting" | "cloud" | other
  configured: boolean;
  key_fingerprint: string | null;
  limits: UsageLimit[];
  live: Record<string, unknown> | null;
  status: UsageStatus;
  rotate_hint: string;
  docs_url: string | null;
  console_url: string | null;
}

export interface UsageResponse {
  generated_at: string;
  note: string;
  providers: UsageProvider[];
}

export const STATUS_ORDER: UsageStatus[] = ["exhausted", "warn", "ok", "unknown", "not_configured"];

export const STATUS_LABEL: Record<UsageStatus, string> = {
  exhausted: "Exhausted",
  warn: "Warning",
  ok: "OK",
  unknown: "Unknown",
  not_configured: "Not configured",
};

const CATEGORY_ORDER = ["llm", "search", "database", "tracing", "hosting", "cloud"];

const CATEGORY_LABEL: Record<string, string> = {
  llm: "LLM models",
  search: "Search",
  database: "Database",
  tracing: "Tracing",
  hosting: "Hosting",
  cloud: "Cloud",
};

/** Any status the API sends that we do not know is shown as "unknown". */
export function normalizeStatus(s: string | null | undefined): UsageStatus {
  return (STATUS_ORDER as string[]).includes(s ?? "") ? (s as UsageStatus) : "unknown";
}

export function statusBadgeClass(s: string | null | undefined): string {
  switch (normalizeStatus(s)) {
    case "exhausted":
      return "bg-signal text-ink ring-signal";
    case "warn":
      return "bg-gold text-ink ring-gold";
    case "ok":
      return "bg-ok/15 text-ok-ink ring-ok/40";
    default:
      return "bg-ink/5 text-mute ring-line";
  }
}

/** Counts per status, with every status key present (zero when absent). */
export function countByStatus(providers: UsageProvider[]): Record<UsageStatus, number> {
  const counts: Record<UsageStatus, number> = { exhausted: 0, warn: 0, ok: 0, unknown: 0, not_configured: 0 };
  for (const p of providers) counts[normalizeStatus(p.status)] += 1;
  return counts;
}

export interface CategoryGroup {
  category: string;
  label: string;
  providers: UsageProvider[];
}

/** Known categories first in a fixed order, then any others in first-seen order. */
export function groupByCategory(providers: UsageProvider[]): CategoryGroup[] {
  const groups = new Map<string, UsageProvider[]>();
  for (const p of providers) {
    const key = p.category || "other";
    const list = groups.get(key);
    if (list) list.push(p);
    else groups.set(key, [p]);
  }
  const known = CATEGORY_ORDER.filter((c) => groups.has(c));
  const extra = [...groups.keys()].filter((c) => !CATEGORY_ORDER.includes(c));
  return [...known, ...extra].map((category) => ({
    category,
    label: CATEGORY_LABEL[category] ?? category.charAt(0).toUpperCase() + category.slice(1),
    providers: groups.get(category) ?? [],
  }));
}

/** Percent used for a limit: the API value if given, else used/limit. Null when there is no data. */
export function limitPercent(l: Pick<UsageLimit, "used" | "limit" | "percent">): number | null {
  if (typeof l.percent === "number" && Number.isFinite(l.percent)) return clamp(l.percent);
  if (l.used != null && l.limit != null && l.limit > 0) return clamp((l.used / l.limit) * 100);
  return null;
}

function clamp(n: number): number {
  return Math.min(100, Math.max(0, n));
}

/** Tailwind background class for a progress bar. Null (no data) is grey. */
export function barColour(percent: number | null): string {
  if (percent === null) return "bg-ink/20";
  if (percent >= 100) return "bg-signal";
  if (percent >= 80) return "bg-gold";
  return "bg-ok";
}

export function formatNumber(n: number): string {
  return Number.isInteger(n) ? n.toLocaleString("en-US") : n.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

/** "180 / 250 searches per month", or a partial form when one side is missing. */
export function formatLimitText(l: UsageLimit): string {
  const per = l.period && l.period !== "once" ? ` per ${l.period}` : "";
  if (l.used == null && l.limit == null) return "no data yet";
  if (l.used != null && l.limit != null) return `${formatNumber(l.used)} / ${formatNumber(l.limit)} ${l.unit}${per}`.trim();
  if (l.used != null) return `${formatNumber(l.used)} ${l.unit} used${per}`.trim();
  return `limit ${formatNumber(l.limit ?? 0)} ${l.unit}${per}`.trim();
}

/**
 * Relative time from `now` (epoch ms): "just now", "in 3h", "2d ago".
 * Returns null for a missing or unparseable timestamp.
 */
export function relativeTime(when: string | number | null | undefined, now: number): string | null {
  if (when == null) return null;
  const ms = typeof when === "number" ? when : Date.parse(when);
  if (!Number.isFinite(ms)) return null;
  const diff = ms - now;
  const abs = Math.abs(diff);
  if (abs < 60_000) return "just now";
  const mins = Math.floor(abs / 60_000);
  const hours = Math.floor(abs / 3_600_000);
  const days = Math.floor(abs / 86_400_000);
  const text = days >= 1 ? `${days}d` : hours >= 1 ? `${hours}h` : `${mins}m`;
  return diff > 0 ? `in ${text}` : `${text} ago`;
}

/** Values the page translates itself (yes, no, no value); every other value is shown as text. */
export type LiveTag = "yes" | "no" | "null";

export interface LiveFact {
  key: string;
  value: string;
  tag: LiveTag | null;
  isError: boolean;
}

/** Renders the provider-specific "live" object generically. live.error is flagged for amber styling. */
export function liveFacts(live: Record<string, unknown> | null): LiveFact[] {
  if (!live) return [];
  return Object.entries(live).map(([key, v]) => ({
    key,
    value: formatValue(v),
    tag: liveTag(v),
    isError: key === "error",
  }));
}

function liveTag(v: unknown): LiveTag | null {
  if (v === null || v === undefined) return "null";
  if (typeof v === "boolean") return v ? "yes" : "no";
  return null;
}

function formatValue(v: unknown): string {
  if (v === null || v === undefined) return "null";
  if (typeof v === "number") return formatNumber(v);
  if (typeof v === "string") return v;
  if (typeof v === "boolean") return v ? "yes" : "no";
  try {
    return JSON.stringify(v);
  } catch {
    return String(v);
  }
}

/** GET /api/usage. Same auth behaviour as lib/api.ts request(): Bearer header, logout on a rejected session. */
export async function fetchUsage(): Promise<UsageResponse> {
  const headers: Record<string, string> = {};
  const token = getSessionToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  let res: Response;
  try {
    res = await fetch(`${API}/api/usage`, { cache: "no-store", headers });
  } catch {
    throw new ApiError(`API offline (cannot reach ${API || "the API"})`);
  }
  if (res.status === 401 && token) {
    logout();
    redirectToLogin();
  }
  if (!res.ok) throw new ApiError(`API error ${res.status} on /api/usage`);
  const body = (await res.json()) as Partial<UsageResponse>;
  return {
    generated_at: body.generated_at ?? "",
    note: body.note ?? "",
    providers: Array.isArray(body.providers) ? body.providers : [],
  };
}

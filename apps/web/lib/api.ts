import { useEffect, useState } from "react";
import { API } from "./config";
import { getSessionToken, logout, redirectToLogin, withTicket, withVncTicket } from "./auth";
import { rememberUser, saveSession, toRole, type Role, type SessionUser } from "./session";
import type { MessageKey, TFunction } from "./i18n";
import type {
  CheckResult,
  Desktop,
  Event,
  LookalikeRow,
  RegionRow,
  RootCauses,
  Scan,
  ScanDetail,
  Stats,
  TimeseriesPoint,
  WatchItem,
} from "./types";

export { API };

/**
 * A failed API call. `status` is the HTTP status (0 when the API could not be reached at all). `retryAfter` is
 * the number of seconds to wait after a 429, from the Retry-After header or the "Try again in N seconds" text.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly retryAfter: number | null;

  constructor(message: string, status = 0, retryAfter: number | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.retryAfter = retryAfter;
  }
}

export function errorMessage(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

function parseRetryAfter(header: string | null): number | null {
  if (header === null || header.trim() === "") return null;
  const n = Number(header);
  return Number.isFinite(n) && n >= 0 ? Math.ceil(n) : null;
}

function secondsFromDetail(detail: string | null): number | null {
  const match = detail ? /(\d+)\s+seconds?/i.exec(detail) : null;
  return match ? Number(match[1]) : null;
}

/** Builds an ApiError from a failed response, reading the JSON "detail" when there is one. */
async function apiErrorFrom(res: Response, path: string): Promise<ApiError> {
  let detail: string | null = null;
  try {
    const body = (await res.json()) as { detail?: unknown };
    if (typeof body.detail === "string") detail = body.detail;
  } catch {
    // No JSON body: keep the status only.
  }
  const retryAfter = parseRetryAfter(res.headers.get("Retry-After")) ?? secondsFromDetail(detail);
  return new ApiError(`API error ${res.status} on ${path}`, res.status, retryAfter);
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {};
  if (init?.body !== undefined) headers["Content-Type"] = "application/json";
  const token = getSessionToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  let res: Response;
  try {
    res = await fetch(`${API}${path}`, { cache: "no-store", ...init, headers });
  } catch {
    throw new ApiError(`API offline (cannot reach ${API || "the API"})`, 0);
  }
  // Session rejected (expired or revoked): drop it and send the user to sign in again.
  if (res.status === 401 && token) {
    logout();
    redirectToLogin();
  }
  if (!res.ok) throw await apiErrorFrom(res, path);
  return (await res.json()) as T;
}

// ---- Sign-in, current user, admin: audit log and users ----------------------

export type LoginInput = { username: string; password: string } | { key: string };

export interface LoginResult {
  username: string;
  role: Role;
}

export interface Me {
  username: string;
  role: Role;
}

export interface AuditEntry {
  id: number | string;
  ts: string;
  username: string | null;
  role: string | null;
  action: string;
  target: string | null;
  ip: string | null;
  status: number | null;
  detail: Record<string, unknown> | null;
}

export interface AccountUser {
  username: string;
  role: Role;
  disabled: boolean;
  created_at: string | null;
}

export type NewUser = { username: string; password: string; role: Role };

/**
 * Signs in with a username and password, or with the legacy access key ({ key }). On success the token, the
 * media ticket and the user are stored. Errors come back as ApiError: 401 wrong details, 429 too many tries.
 */
export async function login(input: LoginInput): Promise<LoginResult> {
  const body = "key" in input ? { key: input.key } : { username: input.username, password: input.password };
  let res: Response;
  try {
    res = await fetch(`${API}/api/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    throw new ApiError(`API offline (cannot reach ${API || "the API"})`, 0);
  }
  if (!res.ok) throw await apiErrorFrom(res, "/api/auth/login");

  const data = (await res.json()) as Partial<{
    token: unknown;
    expires_at: unknown;
    media_ticket: unknown;
    media_expires_at: unknown;
    username: unknown;
    role: unknown;
  }>;
  if (typeof data.token !== "string") throw new ApiError("Unexpected response from the API", res.status);
  const user = saveSession({
    token: data.token,
    expires_at: data.expires_at,
    media_ticket: data.media_ticket,
    media_expires_at: data.media_expires_at,
    username: typeof data.username === "string" ? data.username : "",
    role: typeof data.role === "string" ? data.role : "",
  });
  return { username: user.username, role: user.role };
}

/** Who the current session belongs to. Also refreshes the stored role. */
export async function getMe(): Promise<Me> {
  const me = await request<{ username: string; role: unknown }>("/api/auth/me");
  const role = toRole(me.role);
  const user: SessionUser = { username: me.username, role };
  rememberUser(user);
  return user;
}

/** Newest first. Admin only: an analyst gets a 403 ApiError. */
export async function getAudit(limit = 200): Promise<AuditEntry[]> {
  const body = await request<{ entries: AuditEntry[] }>(`/api/audit?limit=${encodeURIComponent(String(limit))}`);
  return body.entries;
}

/** Admin only. Password hashes are never sent. */
export async function getUsers(): Promise<AccountUser[]> {
  const body = await request<{ users: { username: string; role: unknown; disabled: boolean; created_at: string | null }[] }>(
    "/api/users",
  );
  return body.users.map((u) => ({ ...u, role: toRole(u.role) }));
}

/** Admin only. Passwords need at least 10 characters. */
export function createUser(user: NewUser): Promise<{ username: string; role: string }> {
  return request("/api/users", { method: "POST", body: JSON.stringify(user) });
}

/** Admin only. A disabled user's session stops working at once. */
export function disableUser(username: string): Promise<{ username: string; disabled: boolean }> {
  return request(`/api/users/${encodeURIComponent(username)}/disable`, { method: "POST" });
}

// ---- Error text for pages (translated by the caller's t()) ------------------

const ERROR_KEYS = {
  adminNeeded: "errors.adminNeeded",
  rateLimited: "errors.rateLimited",
  rateLimitedNoWait: "errors.rateLimitedNoWait",
  offline: "errors.offline",
  signedOut: "errors.signedOut",
  invalidInput: "errors.invalidInput",
  userExists: "errors.userExists",
  cannotDisableSelf: "errors.cannotDisableSelf",
  status: "errors.status",
  failed: "errors.failed",
} as const satisfies Record<string, MessageKey>;

/**
 * A short, translated line for any failed call. 403 says the admin role is needed; 429 gives the wait in
 * seconds; 0 means the API cannot be reached.
 */
export function describeApiError(err: unknown, t: TFunction): string {
  if (!(err instanceof ApiError)) return t(ERROR_KEYS.failed);
  switch (err.status) {
    case 0:
      return t(ERROR_KEYS.offline, { api: API || "the API" });
    case 401:
      return t(ERROR_KEYS.signedOut);
    case 403:
      return t(ERROR_KEYS.adminNeeded);
    case 429:
      return err.retryAfter !== null
        ? t(ERROR_KEYS.rateLimited, { seconds: err.retryAfter })
        : t(ERROR_KEYS.rateLimitedNoWait);
    default:
      return t(ERROR_KEYS.status, { status: err.status });
  }
}

// ---- Scans and hunts -------------------------------------------------------

export type ScanMode = "deep" | "quick";

/** Deep (default): every check, full time limits. Quick: under 2 minutes, fewer pages. */
export function startScan(target: string, mode: ScanMode = "deep"): Promise<{ scan_id: string }> {
  return request("/api/scans", { method: "POST", body: JSON.stringify({ target, mode }) });
}

export function startHunt(opts: { seeds?: string[]; max_queries?: number }): Promise<{ scan_id: string }> {
  return request("/api/hunts", { method: "POST", body: JSON.stringify(opts) });
}

export function listScans(limit?: number): Promise<Scan[]> {
  return request(limit ? `/api/scans?limit=${limit}` : "/api/scans");
}

export function getScan(id: string): Promise<ScanDetail> {
  return request(`/api/scans/${encodeURIComponent(id)}`);
}

export function getEvents(id: string): Promise<Event[]> {
  return request(`/api/scans/${encodeURIComponent(id)}/events`);
}

// ---- Watchlist, stats, desktops -------------------------------------------

export function getWatchlist(): Promise<WatchItem[]> {
  return request("/api/watchlist");
}

export function getStats(): Promise<Stats> {
  return request("/api/stats");
}

export async function getDesktops(): Promise<Desktop[]> {
  const list = await request<Desktop[]>("/api/desktops");
  return list.map((d) => ({ ...d, novnc_url: withVncTicket(d.novnc_url) }));
}

// ---- Citizen link check ----------------------------------------------------

export function checkLink(url: string): Promise<CheckResult> {
  return request("/api/check", { method: "POST", body: JSON.stringify({ url }) });
}

// ---- Public health statistics (never domain names) -------------------------

export function getTimeseries(days = 90): Promise<TimeseriesPoint[]> {
  return request(`/api/stats/timeseries?days=${encodeURIComponent(String(days))}`);
}

export function getRegions(): Promise<RegionRow[]> {
  return request("/api/stats/regions");
}

// Not shown in the UI yet; kept so the lookalike view can be added without touching api.ts.
export function getLookalikes(): Promise<LookalikeRow[]> {
  return request("/api/lookalikes");
}

// ---- Plain URLs (open in browser / iframe) --------------------------------

// The API serves files under the evidence dir only. Accepts a relative path
// ("scan_id/shot.png") or an absolute one containing ".../evidence/...".
// ---- Pathfinder: how sites were hacked and why they stayed hacked ----------------------------------

export function getRootCauses(): Promise<RootCauses> {
  return request("/api/rootcauses");
}

export function startRootCause(domain: string): Promise<{ scan_id: string }> {
  return request("/api/rootcause", { method: "POST", body: JSON.stringify({ domain }) });
}

/** Trace every confirmed-hacked site from stored evidence (no searches, no browsers). */
export function backfillRootCauses(redo = false): Promise<{ queued: number; domains: string[] }> {
  return request("/api/rootcause/backfill", { method: "POST", body: JSON.stringify({ domains: [], redo }) });
}

export function evidenceUrl(path: string): string {
  let clean = path.replace(/\\/g, "/");
  const marker = clean.lastIndexOf("evidence/");
  if (marker >= 0) clean = clean.slice(marker + "evidence/".length);
  clean = clean.replace(/^\/+/, "");
  return withTicket(`${API}/api/evidence/${clean.split("/").map(encodeURIComponent).join("/")}`);
}

export function reportUrl(id: string, format: "pdf" | "html" | "zip"): string {
  return withTicket(`${API}/api/reports/${encodeURIComponent(id)}.${format}`);
}

export function stixUrl(id: string): string {
  return withTicket(`${API}/api/stix/${encodeURIComponent(id)}`);
}

// ---- Live events over WebSocket -------------------------------------------

// "finished": the server sent the whole run and closed the feed normally (the scan is over).
export type ConnectionStatus = "connecting" | "open" | "closed" | "finished";

interface Buffer {
  scanId: string;
  list: Event[];
  status: ConnectionStatus;
}

const EMPTY: Event[] = [];

/**
 * Subscribes to /api/ws/scans/{id}. The server sends the backlog on connect, so events are
 * deduplicated by id. Reconnects with capped exponential backoff; never throws when the API
 * is offline (status becomes "closed" and retries continue).
 */
export function useScanEvents(scanId: string): { events: Event[]; status: ConnectionStatus } {
  // State is keyed by scanId so a route change starts from an empty buffer
  // without calling setState synchronously inside the effect.
  const [buf, setBuf] = useState<Buffer>({ scanId: "", list: EMPTY, status: "connecting" });

  useEffect(() => {
    if (!scanId) return;

    let ws: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let attempt = 0;
    let stopped = false;

    const patch = (status: ConnectionStatus) =>
      setBuf((prev) => ({
        scanId,
        list: prev.scanId === scanId ? prev.list : EMPTY,
        status,
      }));

    const accept = (incoming: Event[]) =>
      setBuf((prev) => {
        const base = prev.scanId === scanId ? prev : { scanId, list: EMPTY, status: prev.status };
        const known = new Set(base.list.map((e) => e.id));
        const fresh = incoming.filter((e) => e && typeof e.id === "string" && !known.has(e.id));
        if (fresh.length === 0) return base;
        return { ...base, list: [...base.list, ...fresh] };
      });

    const scheduleReconnect = () => {
      if (stopped) return;
      const delay = Math.min(1000 * 2 ** attempt, 15000);
      attempt += 1;
      timer = setTimeout(() => {
        patch("connecting");
        connect();
      }, delay);
    };

    const connect = () => {
      if (stopped) return;
      const wsBase = API
        ? API.replace(/^http/i, "ws")
        : `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}`;
      try {
        ws = new WebSocket(withTicket(`${wsBase}/api/ws/scans/${encodeURIComponent(scanId)}`));
      } catch {
        patch("closed");
        scheduleReconnect();
        return;
      }
      ws.onopen = () => {
        attempt = 0;
        patch("open");
      };
      ws.onmessage = (msg) => {
        try {
          const parsed: unknown = JSON.parse(String(msg.data));
          accept(Array.isArray(parsed) ? (parsed as Event[]) : [parsed as Event]);
        } catch {
          // Ignore malformed frames; the next valid event keeps the feed going.
        }
      };
      ws.onclose = (ev) => {
        if (stopped) return;
        // 1000 = normal close: the server sends a finished scan in full, then closes. Not an outage.
        if (ev.code === 1000) {
          patch("finished");
          return;
        }
        // 1008 = the server refused our sign-in (expired or from before a sign-in change): sign in again
        // instead of retrying forever with an empty stage and blank browser views.
        if (ev.code === 1008) {
          stopped = true;
          logout();
          redirectToLogin();
          return;
        }
        patch("closed");
        scheduleReconnect();
      };
    };

    connect();

    return () => {
      stopped = true;
      clearTimeout(timer);
      ws?.close();
    };
  }, [scanId]);

  if (buf.scanId !== scanId) return { events: EMPTY, status: "connecting" };
  return { events: buf.list, status: buf.status };
}

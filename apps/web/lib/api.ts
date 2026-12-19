import { useEffect, useState } from "react";
import { API } from "./config";
import { getSessionToken, logout, redirectToLogin, withTicket, withVncTicket } from "./auth";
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

export class ApiError extends Error {}

export function errorMessage(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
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
    throw new ApiError(`API offline (cannot reach ${API || "the API"})`);
  }
  // Session rejected (expired or revoked): drop it and send the user to sign in again.
  if (res.status === 401 && token) {
    logout();
    redirectToLogin();
  }
  if (!res.ok) throw new ApiError(`API error ${res.status} on ${path}`);
  return (await res.json()) as T;
}

// ---- Scans and hunts -------------------------------------------------------

export function startScan(target: string): Promise<{ scan_id: string }> {
  return request("/api/scans", { method: "POST", body: JSON.stringify({ target }) });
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

// Watchlist rows with reporting, re-checks and site-owner verification (DNS TXT).

import { request } from "./api";
import type { WatchItem } from "./types";

export interface WatchRow extends WatchItem {
  reported_to_certin?: string | null; // "YYYY-MM-DD" or null
  still_compromised?: boolean | null;
  notes?: string | null;
  verified_owner?: boolean;
}

export function listWatchRows(): Promise<WatchRow[]> {
  return request<WatchRow[]>("/api/watchlist");
}

/** Marks a site as reported (date defaults to today, UTC, on the server) or clears the mark. */
export function setReported(
  domain: string,
  reported: boolean,
  opts: { date?: string | null; note?: string | null } = {},
): Promise<WatchRow> {
  const body: Record<string, unknown> = { reported, date: opts.date ?? null };
  if (opts.note !== undefined) body.note = opts.note;
  return request<WatchRow>(`/api/watchlist/${encodeURIComponent(domain)}/reported`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

/** Starts a full scan of a watchlisted site. Returns the new scan id. */
export function recheckDomain(domain: string): Promise<{ scan_id: string }> {
  return request<{ scan_id: string }>(`/api/watchlist/${encodeURIComponent(domain)}/recheck`, {
    method: "POST",
  });
}

// ---- Site-owner verification (DNS TXT) -------------------------------------

export interface Ownership {
  domain: string;
  verified: boolean;
  record_name: string;
  record_value: string;
  token: string;
}

export interface VerifyResult {
  domain: string;
  verified: boolean;
  found: string[];
  detail: string;
}

export function getOwnership(domain: string): Promise<Ownership> {
  return request<Ownership>(`/api/domains/${encodeURIComponent(domain)}/ownership`);
}

export function verifyOwnership(domain: string): Promise<VerifyResult> {
  return request<VerifyResult>(`/api/domains/${encodeURIComponent(domain)}/ownership/verify`, {
    method: "POST",
  });
}

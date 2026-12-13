// Sitemap sweeps: a free sweep that reads official sites' sitemaps and uses no search quota.

import { request } from "./api";

export interface SweepStarted {
  scan_id: string;
}

/** Starts a sweep. An empty `domains` list lets the API pick official domains itself. */
export function startSweep(opts: { domains?: string[]; limit?: number } = {}): Promise<SweepStarted> {
  return request<SweepStarted>("/api/sweeps", {
    method: "POST",
    body: JSON.stringify({ domains: opts.domains ?? [], limit: opts.limit ?? 40 }),
  });
}

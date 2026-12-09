// Pure helpers for the public health page and the Hunt map. No React, no fetching.

import type { RegionRow, Stats, TimeseriesPoint } from "./types";

export interface Totals {
  scanned: number;
  compromised: number;
  rate: number; // 0-1
}

export interface StateTotal extends Totals {
  state: string; // "Unknown" when the API sent null
  sectors: number;
}

export const UNKNOWN_STATE = "Unknown";

function num(v: unknown): number {
  return typeof v === "number" && Number.isFinite(v) ? v : 0;
}

export function totalsOf(rows: RegionRow[]): Totals {
  let scanned = 0;
  let compromised = 0;
  for (const r of rows) {
    scanned += num(r.scanned);
    compromised += num(r.compromised);
  }
  return { scanned, compromised, rate: scanned > 0 ? compromised / scanned : 0 };
}

/** Sums sectors into one row per state. Null states are grouped under "Unknown". */
export function byState(rows: RegionRow[]): StateTotal[] {
  const map = new Map<string, StateTotal>();
  for (const r of rows) {
    const state = r.state && r.state.trim() ? r.state.trim() : UNKNOWN_STATE;
    const cur = map.get(state) ?? { state, scanned: 0, compromised: 0, rate: 0, sectors: 0 };
    cur.scanned += num(r.scanned);
    cur.compromised += num(r.compromised);
    cur.sectors += 1;
    map.set(state, cur);
  }
  const out = [...map.values()];
  for (const s of out) s.rate = s.scanned > 0 ? s.compromised / s.scanned : 0;
  return out.sort((a, b) => b.compromised - a.compromised || a.state.localeCompare(b.state));
}

/** Rows for the state x sector table, sorted by state then sector. */
export function stateSectorRows(rows: RegionRow[]): (RegionRow & { rate: number })[] {
  return rows
    .map((r) => ({
      state: r.state && r.state.trim() ? r.state.trim() : UNKNOWN_STATE,
      sector: r.sector || "Unknown",
      scanned: num(r.scanned),
      compromised: num(r.compromised),
      rate: num(r.scanned) > 0 ? num(r.compromised) / num(r.scanned) : 0,
    }))
    .sort((a, b) => a.state.localeCompare(b.state) || a.sector.localeCompare(b.sector));
}

/** Top-level numeric entries of /api/stats, used as totals tiles. Shape is not fixed. */
export function numericStats(stats: Stats): [string, number][] {
  return Object.entries(stats).filter((e): e is [string, number] => typeof e[1] === "number");
}

export function totalsOfSeries(series: TimeseriesPoint[]): Record<"red" | "amber" | "green" | "unknown", number> {
  const out = { red: 0, amber: 0, green: 0, unknown: 0 };
  for (const p of series) {
    out.red += num(p.red);
    out.amber += num(p.amber);
    out.green += num(p.green);
    out.unknown += num(p.unknown);
  }
  return out;
}

export function pct(rate: number): string {
  return `${(rate * 100).toFixed(1)}%`;
}

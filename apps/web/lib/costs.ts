// AI cost types, API calls and formatters. Costs are LIST PRICES: what the same calls would cost
// on paid plans. On the free tiers Kavach uses, nothing is billed.

import { request } from "./api";

export type ScanCostModel = {
  model: string;
  provider: string;
  calls: number;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
};

export type ScanCost = {
  scan_id: string;
  calls: number;
  failures: number;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  cost_inr: number;
  pii_redactions: number;
  priced_calls: number;
  unpriced_calls: number;
  by_model: ScanCostModel[];
};

export type UsageCosts = {
  days: number;
  cost_usd: number;
  cost_inr: number;
  pii_redactions: number;
  usd_inr_rate: number;
  note: string;
  by_provider: { provider: string; cost_usd: number; requests: number }[];
};

export const COST_NOTE =
  "These are list prices — what the same calls would cost on paid plans. On the free tiers Kavach uses, nothing is billed.";

export function getScanCost(scanId: string): Promise<ScanCost> {
  return request<ScanCost>(`/api/scans/${encodeURIComponent(scanId)}/cost`);
}

/**
 * The model-cost block of GET /api/usage. Returns null when the API does not send it (older API).
 * Kept apart from lib/usage.ts so the provider view is not changed.
 */
export async function getUsageCosts(): Promise<UsageCosts | null> {
  const body = await request<{ costs?: UsageCosts | null }>("/api/usage");
  return body.costs ?? null;
}

function finite(n: number | null | undefined): number {
  return typeof n === "number" && Number.isFinite(n) ? n : 0;
}

export function formatInr(n: number | null | undefined): string {
  return `₹${finite(n).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function formatUsd(n: number | null | undefined): string {
  return `$${finite(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 4 })}`;
}

export function formatTokens(n: number | null | undefined): string {
  return finite(n).toLocaleString("en-IN");
}

export function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

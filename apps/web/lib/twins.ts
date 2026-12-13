// Twin Hunter: start a look-alike domain check. The result list comes from GET /api/lookalikes
// (LookalikeRow in lib/types.ts, fetched with getLookalikes in lib/api.ts).

import { request } from "./api";

export function startTwins(domain: string): Promise<{ scan_id: string }> {
  return request("/api/twins", { method: "POST", body: JSON.stringify({ domain }) });
}

/** Turns what a person types ("https://Example.gov.in/page") into a bare host ("example.gov.in"). */
export function cleanDomain(input: string): string {
  let value = input.trim().toLowerCase();
  value = value.replace(/^[a-z]+:\/\//, "");
  value = value.split(/[/?#]/)[0] ?? "";
  value = value.replace(/:\d+$/, "");
  return value.replace(/\.$/, "");
}

/** The API may send similarity as 0-1 or as a percentage. Both become a whole-number percent. */
export function similarityPercent(value: number): number {
  const pct = value <= 1 ? value * 100 : value;
  return Math.max(0, Math.min(100, Math.round(pct)));
}

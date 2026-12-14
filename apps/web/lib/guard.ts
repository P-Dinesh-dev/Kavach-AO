// Privacy guard: masks personal details in text before it reaches an AI model (POST /api/guard/redact).
// The API returns the masked text and counts per type only. Nothing is stored here.

import { request } from "./api";

export type GuardResult = { text: string; counts: Record<string, number>; total: number };

export const GUARD_MAX_CHARS = 20000;

export const GUARD_EXPLAINER =
  "Before any text goes to an AI model, Kavach replaces phone numbers, emails, Aadhaar, PAN, card and UPI details with placeholders.";

export function redactText(text: string): Promise<GuardResult> {
  return request<GuardResult>("/api/guard/redact", { method: "POST", body: JSON.stringify({ text }) });
}

/** "email 1, phone 1" for the non-zero counts. Empty string when nothing was masked. */
export function countsText(counts: Record<string, number>): string {
  return Object.entries(counts)
    .filter(([, n]) => n > 0)
    .map(([kind, n]) => `${kind.replace(/_/g, " ")} ${n}`)
    .join(", ");
}

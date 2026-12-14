// Long-term agent memory: what the agents remember between runs (GET /api/memory, /api/memory/stats).

import { request } from "./api";

export type MemoryItem = {
  id: number;
  kind: string;
  subject: string;
  agent: string;
  content: string;
  data: Record<string, unknown>;
  created_at: string;
  last_seen: string;
  hits: number;
  score: number | null;
};

export type MemoryStats = { total: number; by_kind: Record<string, number>; subjects: number };

export const MEMORY_EXPLAINER =
  "What the agents remember between runs, so they recognise a spam network they have seen before.";

const KIND_LABEL: Record<string, string> = {
  spam_page: "Spam page seen",
  site_history: "Site history",
  note: "Note",
};

export function kindLabel(kind: string): string {
  return KIND_LABEL[kind] ?? kind.replace(/_/g, " ");
}

/** "92% similar", or null when the item was not found by a search (most recent list). */
export function similarityText(score: number | null): string | null {
  if (typeof score !== "number" || !Number.isFinite(score)) return null;
  return `${Math.round(score * 100)}% similar`;
}

/** With a query: the 10 most similar memories. Without one: the API's most recent list. */
export async function searchMemory(q: string): Promise<MemoryItem[]> {
  const query = q.trim();
  const path = query ? `/api/memory?q=${encodeURIComponent(query)}&k=10` : "/api/memory";
  const body = await request<{ results?: MemoryItem[] }>(path);
  return Array.isArray(body.results) ? body.results : [];
}

export function getMemoryStats(): Promise<MemoryStats> {
  return request<MemoryStats>("/api/memory/stats");
}

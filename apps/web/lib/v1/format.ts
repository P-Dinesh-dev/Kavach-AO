// Colour and label helpers. All styling lives here or in components, not in lib/api.ts.

import type { Level } from "../types";

export function formatTime(ts: string): string {
  const d = new Date(ts);
  return Number.isNaN(d.getTime()) ? ts : d.toLocaleTimeString();
}

export function formatDateTime(ts: string | null | undefined): string {
  if (!ts) return "-";
  const d = new Date(ts);
  return Number.isNaN(d.getTime()) ? ts : d.toLocaleString();
}

export function levelClass(level: Level | null | undefined): string {
  switch (level) {
    case "green":
      return "bg-green-100 text-green-800 ring-green-300";
    case "amber":
      return "bg-amber-100 text-amber-900 ring-amber-300";
    case "red":
      return "bg-red-100 text-red-800 ring-red-300";
    default:
      return "bg-slate-100 text-slate-700 ring-slate-300";
  }
}

export function severityClass(severity: number): string {
  if (severity >= 70) return "bg-red-100 text-red-800 ring-red-300";
  if (severity >= 40) return "bg-amber-100 text-amber-900 ring-amber-300";
  return "bg-slate-100 text-slate-700 ring-slate-300";
}

export function stateClass(state: string | null): string {
  switch (state) {
    case "running":
      return "bg-blue-100 text-blue-800 ring-blue-300";
    case "done":
      return "bg-green-100 text-green-800 ring-green-300";
    case "failed":
      return "bg-red-100 text-red-800 ring-red-300";
    case "skipped":
      return "bg-slate-100 text-slate-500 ring-slate-300";
    case "queued":
      return "bg-slate-100 text-slate-700 ring-slate-300";
    default:
      return "bg-white text-slate-500 ring-slate-200";
  }
}

// Text colour per agent, used in the live feed and tile headers.
const AGENT_COLOURS: Record<string, string> = {
  hunter: "text-purple-700",
  chameleon: "text-teal-700",
  librarian: "text-blue-700",
  locksmith: "text-amber-700",
  translator: "text-pink-700",
  orchestrator: "text-slate-500",
};

export function agentColour(agent: string): string {
  return AGENT_COLOURS[agent] ?? "text-slate-700";
}

export const PROFILE_LABELS: Record<string, string> = {
  googlebot: "Googlebot",
  mobile_google: "Mobile (from Google)",
  desktop: "Desktop",
};

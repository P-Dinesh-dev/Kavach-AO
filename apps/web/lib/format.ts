// Colour and label helpers. All styling lives here or in components, not in lib/api.ts.

import type { Level } from "./types";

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
      return "bg-ok/12 text-ok-ink ring-ok/30";
    case "amber":
      return "bg-gold/25 text-amber-800 ring-gold/50";
    case "red":
      return "bg-signal text-ink ring-signal";
    default:
      return "bg-ink/5 text-slate-700 ring-line";
  }
}

export function severityClass(severity: number): string {
  if (severity >= 70) return "bg-signal text-ink ring-signal";
  if (severity >= 40) return "bg-gold/25 text-amber-800 ring-gold/50";
  return "bg-ink/5 text-slate-700 ring-line";
}

export function stateClass(state: string | null): string {
  switch (state) {
    case "running":
      return "bg-ink text-paper ring-ink";
    case "done":
      return "bg-ok/12 text-ok-ink ring-ok/30";
    case "failed":
      return "bg-signal text-ink ring-signal";
    case "skipped":
      return "bg-ink/5 text-mute ring-line";
    case "queued":
      return "bg-ink/5 text-slate-700 ring-line";
    default:
      return "bg-card text-mute ring-line";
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

/** "3 min", "2 h", "4 d" since the timestamp ("-" when unknown). */
export function timeAgo(ts: string | null | undefined, now: number = Date.now()): string {
  if (!ts) return "-";
  const t = new Date(ts).getTime();
  if (Number.isNaN(t)) return "-";
  const m = Math.max(0, Math.round((now - t) / 60000));
  if (m < 60) return `${m} min`;
  const h = Math.round(m / 60);
  if (h < 48) return `${h} h`;
  return `${Math.round(h / 24)} d`;
}

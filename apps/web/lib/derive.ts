// Pure functions that turn a list of events into what the theatre shows.
// No React here, so the UI can be reskinned without touching this logic.

import type { Event, Finding, Level, ScreenshotData, Verdict } from "./types";

export const CHECKERS = ["chameleon", "librarian", "locksmith"];
const AGENT_ORDER = ["hunter", "chameleon", "librarian", "locksmith", "translator"];
const HIDDEN_AGENTS = new Set(["orchestrator"]);
const LEVELS: Level[] = ["green", "amber", "red", "unknown"];
const STEPS_PER_TILE = 5;

function str(v: unknown): string | null {
  return typeof v === "string" && v.length > 0 ? v : null;
}

function rank(agent: string): number {
  const i = AGENT_ORDER.indexOf(agent);
  return i === -1 ? AGENT_ORDER.length : i;
}

/** Checkers always get a tile; any other agent gets one only once it has events. */
export function agentNames(events: Event[]): string[] {
  const names = new Set<string>(CHECKERS);
  for (const e of events) {
    if (!HIDDEN_AGENTS.has(e.agent)) names.add(e.agent);
  }
  return [...names].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
}

export interface AgentTileState {
  name: string;
  state: string | null; // last status.data.state
  desktopUrl: string | null; // last desktop.data.novnc_url
  screenshotPath: string | null; // last screenshot.data.path
  steps: Event[]; // last few step events
  // Work log for agents with no browser (search, certificate logs, DNS): steps, tool calls and
  // findings in order, so their tile shows what they did instead of an empty screen.
  log: Event[];
  // Why the agent did not run in this kind of run (e.g. Librarian and Locksmith in a hunt).
  note: string | null;
}

// Hunts run the Hunter and Chameleon only. These agents run in the full scan each new site gets.
const NOT_IN_HUNTS = new Set(["librarian", "locksmith", "translator"]);
const HUNT_NOTE =
  "Not used in hunts. Each new site a hunt confirms gets its own full scan, where this agent runs.";

const LOG_TYPES = new Set(["step", "tool_call", "finding", "error"]);
const LOG_PER_TILE = 40;

export function agentTile(events: Event[], name: string): AgentTileState {
  let state: string | null = null;
  let desktopUrl: string | null = null;
  let screenshotPath: string | null = null;
  const steps: Event[] = [];
  const log: Event[] = [];

  let seen = false;
  let isHunt = false;
  for (const e of events) {
    if (e.agent === "hunter") isHunt = true;
    if (e.agent !== name) continue;
    seen = true;
    if (LOG_TYPES.has(e.type)) log.push(e);
    switch (e.type) {
      case "status":
        state = str(e.data.state) ?? state;
        break;
      case "desktop":
        desktopUrl = str(e.data.novnc_url) ?? desktopUrl;
        break;
      case "screenshot":
        screenshotPath = str(e.data.path) ?? screenshotPath;
        break;
      case "step":
        steps.push(e);
        break;
    }
  }
  const skipped = !seen && isHunt && NOT_IN_HUNTS.has(name);
  return {
    name,
    state: skipped ? "skipped" : state,
    note: skipped ? HUNT_NOTE : null,
    desktopUrl,
    screenshotPath,
    steps: steps.slice(-STEPS_PER_TILE),
    log: log.slice(-LOG_PER_TILE),
  };
}

export function screenshotsOf(events: Event[]): (ScreenshotData & { agent: string; ts: string })[] {
  const out: (ScreenshotData & { agent: string; ts: string })[] = [];
  for (const e of events) {
    if (e.type !== "screenshot") continue;
    const path = str(e.data.path);
    if (!path) continue;
    out.push({
      path,
      label: str(e.data.label) ?? e.message,
      profile: (str(e.data.profile) as ScreenshotData["profile"]) ?? null,
      agent: e.agent,
      ts: e.ts,
    });
  }
  return out;
}

export function findingsOf(events: Event[]): Finding[] {
  const out: Finding[] = [];
  for (const e of events) {
    if (e.type !== "finding") continue;
    // The finding event's data is the Finding model dump itself.
    const d = e.data as Partial<Finding>;
    out.push({
      agent: d.agent ?? e.agent,
      kind: d.kind ?? "unknown",
      severity: typeof d.severity === "number" ? d.severity : 0,
      summary: d.summary ?? e.message,
      evidence: Array.isArray(d.evidence) ? d.evidence : [],
      url: d.url ?? null,
      data: d.data ?? {},
      created_at: d.created_at ?? e.ts,
    });
  }
  return out;
}

export function reportText(events: Event[]): string {
  return events
    .filter((e) => e.type === "report_chunk")
    .map((e) => str(e.data.text) ?? "")
    .join("");
}

/** Latest verdict event, shaped as a Verdict. */
export function verdictOf(events: Event[]): Verdict | null {
  let last: Event | undefined;
  for (const e of events) if (e.type === "verdict") last = e;
  if (!last) return null;
  const d = last.data as Partial<Verdict>;
  const level: Level = LEVELS.includes(d.level as Level) ? (d.level as Level) : "unknown";
  return {
    target: d.target ?? "",
    risk_score: typeof d.risk_score === "number" ? d.risk_score : 0,
    level,
    headline: d.headline ?? last.message,
    findings: Array.isArray(d.findings) ? d.findings : [],
  };
}

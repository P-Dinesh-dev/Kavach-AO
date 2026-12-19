// Pure functions that turn a list of events into what the theatre shows.
// No React here, so the UI can be reskinned without touching this logic.

import type { Event, Finding, Level, RootCauseSite, ScreenshotData, Verdict } from "./types";

export const CHECKERS = ["chameleon", "librarian", "locksmith"];
const AGENT_ORDER = ["hunter", "chameleon", "librarian", "locksmith", "victim_sim", "pathfinder", "translator"];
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

/** Every agent always has a tile on the stage, running or not; agents outside the usual crew join once they act. */
export function agentNames(events: Event[]): string[] {
  const names = new Set<string>(AGENT_ORDER);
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
  // The same reason as a translation key ("agents.note.*"), for the translated UI.
  noteKey: "agents.note.notInHunts" | "agents.note.notInScans" | "agents.note.notInThisRun" | null;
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
  let finished = false;
  for (const e of events) {
    if (e.agent === "hunter") isHunt = true;
    if (e.agent === "orchestrator" && e.type === "status" && ["done", "failed"].includes(String(e.data.state))) {
      finished = true;
    }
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
  let noteKey: AgentTileState["noteKey"] = null;
  let note: string | null = null;
  if (!seen && isHunt && NOT_IN_HUNTS.has(name)) {
    noteKey = "agents.note.notInHunts";
    note = HUNT_NOTE;
  } else if (!seen && !isHunt && name === "hunter") {
    noteKey = "agents.note.notInScans";
    note = "Hunter finds new hacked sites in hunts. This run checks one site the Hunter (or you) already picked.";
  } else if (!seen && finished) {
    noteKey = "agents.note.notInThisRun";
    note = "Not needed in this run.";
  }
  return {
    name,
    state: noteKey ? "skipped" : state,
    note,
    noteKey,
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

/** Live numbers for one agent's screen in the theatre. All counted from its own events. */
export interface AgentStats {
  events: number;
  steps: number;
  toolCalls: number;
  llmCalls: number;
  tokens: number;
  findings: number;
  topSeverity: number;
  screenshots: number;
  pages: number; // navigate events
  piiMasked: number;
  firstTs: string | null;
  lastTs: string | null;
  url: string | null; // last navigate url
  profile: string | null; // last screenshot profile
  lastTool: string | null;
  lastModel: string | null;
  lastFinding: string | null;
  /** Events per slice of the whole scan's timeline (same slices for every agent). */
  activity: number[];
  /** Latest screenshot per visitor profile (googlebot, desktop, mobile_google), in that order. */
  shots: { path: string; profile: string; label: string }[];
}

function num(v: unknown): number {
  return typeof v === "number" && Number.isFinite(v) ? v : 0;
}

export function agentStats(events: Event[], name: string, slices = 28): AgentStats {
  const s: AgentStats = {
    events: 0, steps: 0, toolCalls: 0, llmCalls: 0, tokens: 0, findings: 0, topSeverity: 0,
    screenshots: 0, pages: 0, piiMasked: 0, firstTs: null, lastTs: null, url: null, profile: null,
    lastTool: null, lastModel: null, lastFinding: null, activity: new Array(slices).fill(0), shots: [],
  };
  const byProfile = new Map<string, { path: string; profile: string; label: string }>();
  const times = events.map((e) => new Date(e.ts).getTime()).filter((t) => !Number.isNaN(t));
  const t0 = times.length ? Math.min(...times) : 0;
  const span = times.length ? Math.max(1, Math.max(...times) - t0) : 1;
  for (const e of events) {
    if (e.agent !== name) continue;
    s.events += 1;
    s.firstTs ??= e.ts;
    s.lastTs = e.ts;
    const t = new Date(e.ts).getTime();
    if (!Number.isNaN(t)) s.activity[Math.min(slices - 1, Math.floor(((t - t0) / span) * slices))] += 1;
    switch (e.type) {
      case "step":
        s.steps += 1;
        break;
      case "tool_call":
        s.toolCalls += 1;
        s.lastTool = str(e.data.tool) ?? s.lastTool;
        break;
      case "llm_call":
        s.llmCalls += 1;
        s.tokens += num(e.data.tokens_in) + num(e.data.tokens_out);
        s.lastModel = str(e.data.model) ?? s.lastModel;
        break;
      case "finding":
        s.findings += 1;
        s.topSeverity = Math.max(s.topSeverity, num(e.data.severity));
        s.lastFinding = e.message || s.lastFinding;
        break;
      case "screenshot":
        s.screenshots += 1;
        s.profile = str(e.data.profile) ?? s.profile;
        {
          const path = str(e.data.path);
          const profile = str(e.data.profile) ?? "other";
          if (path) byProfile.set(profile, { path, profile, label: str(e.data.label) ?? profile });
        }
        break;
      case "navigate":
        s.pages += 1;
        s.url = str(e.data.url) ?? s.url;
        break;
      case "pii_redacted": {
        const counts = e.data.counts;
        if (counts && typeof counts === "object") {
          for (const v of Object.values(counts as Record<string, unknown>)) s.piiMasked += num(v);
        }
        break;
      }
    }
  }
  const order = ["googlebot", "desktop", "mobile_google"];
  s.shots = [...byProfile.values()].sort((a, b) => {
    const ia = order.indexOf(a.profile);
    const ib = order.indexOf(b.profile);
    return (ia === -1 ? 9 : ia) - (ib === -1 ? 9 : ib);
  });
  return s;
}

/** Sites a hunt or sweep handed to full scans ("Queuing a full scan of 3 new site(s): a, b, c"). */
export function followUpDomains(events: Event[]): { domains: string[]; ts: string | null } {
  for (let i = events.length - 1; i >= 0; i--) {
    const e = events[i];
    if (e.agent !== "orchestrator" || e.type !== "step") continue;
    const m = /Queuing a full scan of \d+ new site\(s\):\s*(.+)$/i.exec(e.message);
    if (m) {
      const domains = m[1]
        .split(",")
        .map((d) => d.trim())
        .filter(Boolean);
      return { domains, ts: e.ts };
    }
  }
  return { domains: [], ts: null };
}

/** Pathfinder's root cause from the events (its "root_cause" finding), shaped like a /api/rootcauses site. */
export function rootCauseOf(events: Event[], scanId: string | null = null): RootCauseSite | null {
  const f = findingsOf(events).find((x) => x.agent === "pathfinder" && x.kind === "root_cause");
  if (!f) return null;
  const d = f.data as Partial<RootCauseSite> & { entry?: RootCauseSite["entry"] };
  return {
    site: d.site ?? f.url ?? "",
    scan_id: scanId,
    created_at: f.created_at,
    summary: f.summary,
    compromise_type: d.compromise_type ?? null,
    compromise_label: d.compromise_label ?? null,
    entry: Array.isArray(d.entry) ? d.entry : [],
    entry_category: "",
    flags: Array.isArray(d.flags) ? d.flags : [],
    why_unfixed: Array.isArray(d.why_unfixed) ? d.why_unfixed : [],
    malware_location: Array.isArray(d.malware_location) ? d.malware_location : [],
    checklist: Array.isArray(d.checklist) ? d.checklist : [],
    mechanism: Array.isArray(d.mechanism) ? d.mechanism : [],
    hacked_hosts: Array.isArray(d.hacked_hosts) ? d.hacked_hosts : [],
    first_seen: d.first_seen ?? null,
    days_hidden: typeof d.days_hidden === "number" ? d.days_hidden : null,
    spam_kit: d.spam_kit ?? {},
    narrative: typeof d.narrative === "string" ? d.narrative : "",
  };
}

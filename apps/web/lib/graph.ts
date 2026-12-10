// Pure: turns events into the agent graph's nodes (with status) and edges (animated when the
// source agent has produced a finding). The React Flow component only draws the result.

import type { Event } from "./types";
import { agentTile, findingsOf } from "./derive";

export type NodeStatus = "idle" | "running" | "done" | "failed" | "skipped";

export interface GraphNode {
  id: string;
  label: string;
  x: number;
  y: number;
  status: NodeStatus;
  detail: string | null; // latest status text, e.g. "running"
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  animated: boolean;
}

// Fixed layout: orchestrator on top, the three checkers in a row, translator at the bottom.
const LAYOUT: { id: string; label: string; x: number; y: number }[] = [
  { id: "orchestrator", label: "Orchestrator", x: 230, y: 0 },
  { id: "hunter", label: "Hunter", x: 230, y: 100 },
  { id: "chameleon", label: "Chameleon", x: 0, y: 210 },
  { id: "librarian", label: "Librarian", x: 230, y: 210 },
  { id: "locksmith", label: "Locksmith", x: 460, y: 210 },
  { id: "translator", label: "Translator", x: 230, y: 320 },
];

const EDGES: [string, string][] = [
  ["orchestrator", "hunter"],
  ["hunter", "chameleon"],
  ["hunter", "librarian"],
  ["hunter", "locksmith"],
  ["chameleon", "translator"],
  ["librarian", "translator"],
  ["locksmith", "translator"],
];

export const GRAPH_WIDTH = 690;
export const GRAPH_HEIGHT = 380;

function statusOf(state: string | null): NodeStatus {
  switch (state) {
    case "running":
      return "running";
    case "done":
      return "done";
    case "failed":
      return "failed";
    case "skipped":
      return "skipped";
    default:
      // queued, or no status event yet
      return "idle";
  }
}

export function graphFor(events: Event[]): { nodes: GraphNode[]; edges: GraphEdge[] } {
  const findingAgents = new Set(findingsOf(events).map((f) => f.agent));

  // A single-site scan goes straight to the checkers: Hunter (search) only runs in hunts.
  const checkersStarted = events.some((e) => e.agent !== "orchestrator" && e.agent !== "hunter");
  const hunterRan = events.some((e) => e.agent === "hunter");

  const nodes: GraphNode[] = LAYOUT.map((n) => {
    const state = agentTile(events, n.id).state;
    if (n.id === "hunter" && !hunterRan && checkersStarted) {
      return { ...n, status: "skipped", detail: "not used: site scan" };
    }
    return { ...n, status: statusOf(state), detail: state };
  });

  const edges: GraphEdge[] = EDGES.map(([source, target]) => ({
    id: `${source}->${target}`,
    source,
    target,
    animated: findingAgents.has(source),
  }));

  return { nodes, edges };
}

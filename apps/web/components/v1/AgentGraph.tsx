"use client";

// React Flow view of the agent pipeline. Layout and status come from lib/graph.ts.
// Running nodes pulse (CSS class kv-pulse in globals.css); edges animate once the source has a finding.

import { useMemo, type CSSProperties } from "react";
import { Background, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { graphFor, GRAPH_HEIGHT, GRAPH_WIDTH, type NodeStatus } from "@/lib/graph";
import type { Event } from "@/lib/types";

// Inline styles, not Tailwind classes: React Flow's own stylesheet is unlayered and would win
// over Tailwind v4's layered utilities.
const NODE_STYLE: Record<NodeStatus, CSSProperties> = {
  idle: { borderColor: "#cbd5e1", background: "#ffffff", color: "#475569" },
  running: { borderColor: "#3b82f6", background: "#eff6ff", color: "#1e3a8a" },
  done: { borderColor: "#16a34a", background: "#f0fdf4", color: "#14532d" },
  failed: { borderColor: "#dc2626", background: "#fef2f2", color: "#7f1d1d" },
  skipped: { borderColor: "#cbd5e1", background: "#f1f5f9", color: "#94a3b8" },
};

export default function AgentGraph({ events }: { events: Event[] }) {
  const { nodes, edges } = useMemo(() => graphFor(events), [events]);

  const rfNodes: Node[] = nodes.map((n) => ({
    id: n.id,
    position: { x: n.x, y: n.y },
    className: n.status === "running" ? "kv-pulse" : undefined,
    style: {
      width: 150,
      borderWidth: 2,
      borderStyle: "solid",
      borderRadius: 8,
      padding: "8px 12px",
      textAlign: "center",
      fontSize: 14,
      fontWeight: 600,
      ...NODE_STYLE[n.status],
    },
    data: {
      label: (
        <div>
          <div>{n.label}</div>
          <div className="text-xs font-normal opacity-75">{n.detail ?? "idle"}</div>
        </div>
      ),
    },
  }));

  const rfEdges: Edge[] = edges.map((e) => ({
    id: e.id,
    source: e.source,
    target: e.target,
    animated: e.animated,
    type: "smoothstep",
    style: { stroke: e.animated ? "#2563eb" : "#94a3b8", strokeWidth: 2 },
  }));

  return (
    <div
      style={{ height: GRAPH_HEIGHT, maxWidth: GRAPH_WIDTH }}
      className="mx-auto w-full overflow-hidden rounded border border-slate-200 bg-white"
    >
      <ReactFlow
        nodes={rfNodes}
        edges={rfEdges}
        fitView
        fitViewOptions={{ padding: 0.15 }}
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable={false}
        zoomOnScroll={false}
        panOnScroll={false}
        proOptions={{ hideAttribution: true }}
      >
        <Background gap={24} size={1} />
      </ReactFlow>
    </div>
  );
}

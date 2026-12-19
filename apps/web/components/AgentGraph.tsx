"use client";

// React Flow view of the agent pipeline. Layout and status come from lib/graph.ts.
// Running nodes pulse (CSS class kv-pulse in globals.css); edges animate once the source has a finding.

import { useMemo, type CSSProperties } from "react";
import { Background, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { graphFor, GRAPH_HEIGHT, GRAPH_WIDTH, type NodeStatus } from "@/lib/graph";
import { useT } from "@/lib/i18n";
import type { Event } from "@/lib/types";

// Inline styles, not Tailwind classes: React Flow's own stylesheet is unlayered and would win
// over Tailwind v4's layered utilities. Literal colours are the design tokens (see globals.css):
// ink #050506, card #f5f4f1, signal #ff4f1a, ok #2f8f5b, mute #6b6962, line rgba(5,5,6,.12).
const CARD = "#f5f4f1";
const NODE_STYLE: Record<NodeStatus, CSSProperties> = {
  idle: { borderColor: "rgba(5,5,6,0.12)", background: CARD, color: "#050506" },
  running: { borderColor: "#ff4f1a", background: CARD, color: "#050506", boxShadow: "0 0 0 1px #ff4f1a" },
  done: { borderColor: "#2f8f5b", background: CARD, color: "#050506" },
  failed: { borderColor: "#ff4f1a", background: "rgba(255,79,26,0.12)", color: "#050506" },
  skipped: { borderColor: "rgba(5,5,6,0.12)", background: "#edebe6", color: "#6b6962", borderStyle: "dashed" },
};

export default function AgentGraph({ events }: { events: Event[] }) {
  const t = useT();
  const { nodes, edges } = useMemo(() => graphFor(events), [events]);

  const rfNodes: Node[] = nodes.map((n) => ({
    id: n.id,
    position: { x: n.x, y: n.y },
    className: n.status === "running" ? "kv-pulse" : undefined,
    style: {
      width: 150,
      borderWidth: 1.5,
      borderStyle: "solid",
      borderRadius: 14,
      padding: "10px 12px",
      textAlign: "center",
      fontSize: 14,
      fontWeight: 600,
      fontFamily: "var(--font-sans)",
      ...NODE_STYLE[n.status],
    },
    data: {
      label: (
        <div>
          <div>{n.label}</div>
          <div className="font-mono text-[10.5px] font-normal uppercase tracking-[0.08em] text-[#6b6962]">
            {n.detail ?? t("charts.idle")}
          </div>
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
    style: { stroke: e.animated ? "#ff4f1a" : "#6b6962", strokeWidth: 1.75 },
  }));

  return (
    <div
      style={{ height: GRAPH_HEIGHT, maxWidth: GRAPH_WIDTH }}
      className="kv-inset mx-auto w-full overflow-hidden"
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
        <Background gap={24} size={1} color="rgba(5,5,6,0.18)" />
      </ReactFlow>
    </div>
  );
}

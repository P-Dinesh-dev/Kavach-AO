"use client";

// React Flow view of the shared networks. Victim sites are blue, spam hosts are red.
// The selected campaign is highlighted; the rest of the graph is faded. Layout: lib/campaigns.ts.

import { useMemo, type CSSProperties } from "react";
import { Background, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { layoutCampaignGraph, type CampaignEdge, type CampaignNode } from "@/lib/campaigns";

// Inline styles, not Tailwind classes: React Flow's own stylesheet is unlayered and would win
// over Tailwind v4's layered utilities (same reason as AgentGraph.tsx).
const VICTIM_STYLE: CSSProperties = { borderColor: "#2563eb", background: "#eff6ff", color: "#1e3a8a" };
const SPAM_STYLE: CSSProperties = { borderColor: "#dc2626", background: "#fef2f2", color: "#7f1d1d" };
const IDLE_STYLE: CSSProperties = { borderColor: "#cbd5e1", background: "#ffffff", color: "#475569" };

export default function CampaignGraph({
  nodes,
  edges,
  selected,
  onSelect,
}: {
  nodes: CampaignNode[];
  edges: CampaignEdge[];
  selected: number | null;
  onSelect: (campaign: number | null) => void;
}) {
  const layout = useMemo(() => layoutCampaignGraph(nodes), [nodes]);
  const campaignOf = useMemo(() => new Map(nodes.map((n) => [n.id, n.campaign] as const)), [nodes]);

  const inSelected = (campaign: number | null) => selected !== null && campaign === selected;

  const rfNodes: Node[] = layout.nodes.map((n) => {
    const base = n.type === "victim" ? VICTIM_STYLE : SPAM_STYLE;
    const active = selected === null || inSelected(n.campaign);
    return {
      id: n.id,
      position: { x: n.x, y: n.y },
      style: {
        width: 240,
        borderWidth: inSelected(n.campaign) ? 3 : 2,
        borderStyle: "solid",
        borderRadius: 8,
        padding: "6px 10px",
        textAlign: "left",
        fontSize: 13,
        fontWeight: 600,
        ...(active ? base : IDLE_STYLE),
        opacity: active ? 1 : 0.35,
      },
      data: {
        label: (
          <div>
            <div className="truncate font-mono">{n.label}</div>
            <div className="text-xs font-normal opacity-75">
              {n.type === "victim" ? "hacked site" : "spam host"} · {n.count} finding{n.count === 1 ? "" : "s"}
              {n.campaign === null ? "" : ` · network ${n.campaign}`}
            </div>
          </div>
        ),
      },
    };
  });

  const rfEdges: Edge[] = edges.map((e) => {
    const linked = selected !== null && inSelected(campaignOf.get(e.source) ?? null) && inSelected(campaignOf.get(e.target) ?? null);
    return {
      id: e.id,
      source: e.source,
      target: e.target,
      type: "default",
      animated: linked,
      style: {
        stroke: linked ? "#b91c1c" : "#94a3b8",
        strokeWidth: linked ? 2.5 : 1.5,
        opacity: selected === null || linked ? 1 : 0.25,
      },
    };
  });

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-4 text-xs text-slate-600">
        <span className="flex items-center gap-1">
          <span className="inline-block h-3 w-3 rounded-sm border-2 border-blue-600 bg-blue-50" /> Hacked site
        </span>
        <span className="flex items-center gap-1">
          <span className="inline-block h-3 w-3 rounded-sm border-2 border-red-600 bg-red-50" /> Spam host (gambling or fake pages)
        </span>
        {selected !== null && (
          <button type="button" onClick={() => onSelect(null)} className="underline">
            Show all networks
          </button>
        )}
      </div>
      <div
        style={{ height: layout.height }}
        className="w-full overflow-hidden rounded border border-slate-200 bg-white"
      >
        <ReactFlow
          nodes={rfNodes}
          edges={rfEdges}
          fitView
          fitViewOptions={{ padding: 0.15 }}
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable={false}
          onNodeClick={(_, node) => {
            const campaign = campaignOf.get(node.id) ?? null;
            if (campaign === null) return;
            onSelect(campaign === selected ? null : campaign);
          }}
          proOptions={{ hideAttribution: true }}
        >
          <Background gap={24} size={1} />
        </ReactFlow>
      </div>
    </div>
  );
}

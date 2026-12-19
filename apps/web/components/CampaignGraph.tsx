"use client";

// React Flow view of the shared networks. Victim sites are ink nodes, spam hosts are signal nodes.
// The selected campaign is highlighted; the rest of the graph is faded. Layout: lib/campaigns.ts.

import { useMemo, type CSSProperties } from "react";
import { Background, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { layoutCampaignGraph, type CampaignEdge, type CampaignNode } from "@/lib/campaigns";
import { useT } from "@/lib/i18n";

// Inline styles, not Tailwind classes: React Flow's own stylesheet is unlayered and would win
// over Tailwind v4's layered utilities (same reason as AgentGraph.tsx).
// Literal colours are the design tokens: ink #050506, paper #edebe6, signal #ff4f1a, mute #6b6962.
const VICTIM_STYLE: CSSProperties = { borderColor: "#050506", background: "#050506", color: "#edebe6" };
const SPAM_STYLE: CSSProperties = { borderColor: "#ff4f1a", background: "#ff4f1a", color: "#050506" };
const IDLE_STYLE: CSSProperties = { borderColor: "rgba(5,5,6,.12)", background: "#f5f4f1", color: "#6b6962" };
const EDGE_IDLE = "rgba(5,5,6,.2)";
const EDGE_LINKED = "#ff4f1a";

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
  const t = useT();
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
        borderWidth: inSelected(n.campaign) ? 2 : 1.5,
        borderStyle: "solid",
        borderRadius: 999,
        padding: "5px 14px",
        textAlign: "left",
        fontSize: 12,
        fontWeight: 600,
        ...(active ? base : IDLE_STYLE),
        opacity: active ? 1 : 0.35,
      },
      data: {
        label: (
          <div className="leading-tight">
            <div className="truncate font-mono">{n.label}</div>
            <div className="truncate text-[10px] font-normal uppercase tracking-[0.08em] opacity-75">
              {n.type === "victim" ? t("campaignGraph.hackedSite") : t("campaignGraph.spamHost")} ·{" "}
              {n.count === 1 ? t("campaignGraph.findingOne") : t("campaignGraph.findingMany", { count: n.count })}
              {n.campaign === null ? "" : ` · ${t("campaignGraph.network", { n: n.campaign })}`}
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
        stroke: linked ? EDGE_LINKED : EDGE_IDLE,
        strokeWidth: linked ? 2.5 : 1.5,
        opacity: selected === null || linked ? 1 : 0.25,
      },
    };
  });

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-4 text-xs text-mute">
        <span className="flex items-center gap-2">
          <span className="inline-block h-3 w-3 rounded-full bg-ink" /> {t("campaignGraph.hackedSite")}
        </span>
        <span className="flex items-center gap-2">
          <span className="inline-block h-3 w-3 rounded-full bg-signal" /> {t("campaignGraph.legendSpam")}
        </span>
        {selected !== null && (
          <button type="button" onClick={() => onSelect(null)} className="kv-btn kv-btn-ghost kv-btn-sm">
            {t("campaignGraph.showAll")}
          </button>
        )}
      </div>
      <div style={{ height: layout.height }} className="kv-card w-full overflow-hidden p-0">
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
          <Background gap={24} size={1} color="rgba(5,5,6,.12)" />
        </ReactFlow>
      </div>
    </div>
  );
}

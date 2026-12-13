// Campaign types, API call and a deterministic layout for the campaign graph.
// The API computes campaigns on request (GET /api/campaigns). No LLM is involved.

import { request } from "./api";

export type Campaign = { id: number; label: string; victims: string[]; spam_hosts: string[]; findings: number };
export type CampaignNode = { id: string; type: "victim" | "spam"; label: string; count: number; campaign: number | null };
export type CampaignEdge = { id: string; source: string; target: string; kinds: string[]; weight: number };
export type CampaignsResponse = {
  campaigns: Campaign[];
  graph: { nodes: CampaignNode[]; edges: CampaignEdge[] };
  generated_at: string;
};

export function getCampaigns(): Promise<CampaignsResponse> {
  return request<CampaignsResponse>("/api/campaigns");
}

export type PositionedNode = CampaignNode & { x: number; y: number };

const COLUMN_GAP = 420; // horizontal distance from victims (left) to spam hosts (right)
const ROW_GAP = 84; // vertical distance between nodes
const GROUP_GAP = 36; // extra space between campaign groups

/**
 * Victims go in the left column and spam hosts in the right column. Within each column, nodes
 * are grouped by campaign (largest campaign first, as the API numbers them), then by label.
 * Nodes that belong to no campaign come last. The same input always gives the same layout.
 */
export function layoutCampaignGraph(nodes: CampaignNode[]): { nodes: PositionedNode[]; height: number } {
  const byColumn = (type: "victim" | "spam") =>
    nodes
      .filter((n) => n.type === type)
      .sort((a, b) => {
        const ca = a.campaign ?? Number.MAX_SAFE_INTEGER;
        const cb = b.campaign ?? Number.MAX_SAFE_INTEGER;
        if (ca !== cb) return ca - cb;
        return a.label.localeCompare(b.label);
      });

  const placed: PositionedNode[] = [];
  let tallest = 0;
  for (const type of ["victim", "spam"] as const) {
    let y = 0;
    let lastCampaign: number | null | undefined = undefined;
    for (const node of byColumn(type)) {
      if (lastCampaign !== undefined && node.campaign !== lastCampaign) y += GROUP_GAP;
      lastCampaign = node.campaign;
      placed.push({ ...node, x: type === "victim" ? 0 : COLUMN_GAP, y });
      y += ROW_GAP;
    }
    tallest = Math.max(tallest, y);
  }
  return { nodes: placed, height: Math.max(tallest, ROW_GAP) + 40 };
}

/** Plain-English name for a finding kind, used in the graph legend and edge tooltips. */
export function kindLabel(kind: string): string {
  switch (kind) {
    case "cloaking":
      return "shows spam only to Google";
    case "injected_spam":
      return "spam text added to the page";
    case "redirect_hijack":
      return "visitors sent elsewhere";
    default:
      return kind.replace(/_/g, " ");
  }
}

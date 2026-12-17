"use client";

import { useEffect, useState } from "react";
import CampaignGraph from "@/components/v1/CampaignGraph";
import { errorMessage } from "@/lib/api";
import { getCampaigns, kindLabel, type CampaignsResponse } from "@/lib/campaigns";
import { formatDateTime } from "@/lib/v1/format";

export default function CampaignsPage() {
  const [data, setData] = useState<CampaignsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<number | null>(null);

  useEffect(() => {
    let alive = true;
    getCampaigns()
      .then((res) => {
        if (alive) setData(res);
      })
      .catch((err: unknown) => {
        if (alive) setError(errorMessage(err));
      });
    return () => {
      alive = false;
    };
  }, []);

  const campaigns = data?.campaigns ?? [];
  const nodes = data?.graph.nodes ?? [];
  const edges = data?.graph.edges ?? [];
  const kinds = Array.from(new Set(edges.flatMap((e) => e.kinds))).sort();

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold">Campaigns</h1>
        <p className="text-sm text-slate-700">
          Sites hacked by the same gang: they send visitors to the same gambling sites.
        </p>
        {data && <p className="text-xs text-slate-500">Updated {formatDateTime(data.generated_at)}</p>}
      </div>

      {error && <p className="text-sm text-amber-800">API offline or unreachable: {error}</p>}
      {!error && data === null && <p className="text-sm text-slate-500">Loading...</p>}

      {data && campaigns.length === 0 && (
        <p className="text-sm text-slate-400">No shared networks found yet.</p>
      )}

      {campaigns.length > 0 && (
        <div className="grid gap-3 md:grid-cols-2">
          {campaigns.map((c) => {
            const active = selected === c.id;
            return (
              <section
                key={c.id}
                className={`space-y-2 rounded border bg-white p-4 text-sm ${
                  active ? "border-red-500 ring-2 ring-red-200" : "border-slate-200"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="font-mono text-base font-semibold">{c.label}</h2>
                  <span className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-700">
                    {c.findings} finding{c.findings === 1 ? "" : "s"}
                  </span>
                </div>
                <div>
                  <p className="text-xs font-medium text-slate-500">Victim sites ({c.victims.length})</p>
                  {/* Plain text on purpose: victims are hacked sites, not links to follow. */}
                  <ul className="font-mono text-xs text-slate-800">
                    {c.victims.map((v) => (
                      <li key={v} className="break-all">{v}</li>
                    ))}
                  </ul>
                </div>
                <div>
                  <p className="text-xs font-medium text-slate-500">Spam hosts ({c.spam_hosts.length})</p>
                  <ul className="font-mono text-xs text-red-800">
                    {c.spam_hosts.map((h) => (
                      <li key={h} className="break-all">{h}</li>
                    ))}
                  </ul>
                </div>
                <button
                  type="button"
                  onClick={() => setSelected(active ? null : c.id)}
                  aria-pressed={active}
                  className="rounded border border-slate-300 px-2 py-1 text-xs text-slate-700 hover:bg-slate-50"
                >
                  {active ? "Clear highlight" : "Highlight on map"}
                </button>
              </section>
            );
          })}
        </div>
      )}

      {nodes.length > 0 && (
        <div className="space-y-2">
          <h2 className="text-lg font-semibold">Network map</h2>
          <p className="text-xs text-slate-500">
            Left: hacked sites. Right: spam hosts. Click a network, or one of its sites, to highlight it.
            {kinds.length > 0 && (
              <>
                {" "}Lines show how the spam was found: {kinds.map(kindLabel).join("; ")}.
              </>
            )}
          </p>
          <CampaignGraph nodes={nodes} edges={edges} selected={selected} onSelect={setSelected} />
        </div>
      )}
    </div>
  );
}

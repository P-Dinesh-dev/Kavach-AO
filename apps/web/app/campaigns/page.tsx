"use client";

import { useEffect, useState } from "react";
import CampaignGraph from "@/components/CampaignGraph";
import { AvatarStack, Empty, Notice, PageHead, Section, Spark, Stat, initials } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { getCampaigns, kindLabel, type CampaignsResponse } from "@/lib/campaigns";
import { formatDateTime } from "@/lib/format";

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

  // Bento figures, all derived from the campaigns in the response.
  const largest = campaigns.reduce<(typeof campaigns)[number] | null>(
    (best, c) => (best === null || c.victims.length > best.victims.length ? c : best),
    null,
  );
  const victimCounts = campaigns.map((c) => c.victims.length);
  const spamHostTotal = new Set(campaigns.flatMap((c) => c.spam_hosts)).size;
  const hackedTotal = new Set(campaigns.flatMap((c) => c.victims)).size;

  return (
    <div className="space-y-6">
      <PageHead
        eyebrow="Campaigns"
        title="Casino networks behind the hacks"
        lede="Sites hacked by the same gang: they send visitors to the same gambling sites."
        actions={data ? <p className="kv-label">Updated {formatDateTime(data.generated_at)}</p> : undefined}
      />

      {error && <Notice>API offline or unreachable: {error}</Notice>}
      {!error && data === null && <p className="kv-label">Loading...</p>}

      {data && campaigns.length === 0 && <Empty>No shared networks found yet.</Empty>}

      {campaigns.length > 0 && largest && (
        <div className="kv-rise grid gap-3.5 md:grid-cols-4">
          <Stat
            tone="ink"
            className="md:col-span-2 md:row-span-2 md:min-h-[300px]"
            label={`Largest network · ${largest.label}`}
            value={largest.victims.length}
            note={`${largest.victims.length} hacked site${largest.victims.length === 1 ? "" : "s"} in the largest network`}
          >
            <Spark values={victimCounts} height={150} />
          </Stat>
          <Stat label="Networks" value={campaigns.length} note="shared by the same gang" />
          <Stat label="Spam hosts" value={spamHostTotal} note="gambling or fake pages" />
          <Stat
            label="Hacked sites total"
            value={hackedTotal}
            note="across all networks"
            className="md:col-span-2"
          />
        </div>
      )}

      {campaigns.length > 0 && (
        <div className="grid gap-3.5 md:grid-cols-2">
          {campaigns.map((c) => {
            const active = selected === c.id;
            return (
              <section
                key={c.id}
                className={`kv-card flex flex-col gap-4 ${active ? "border-signal ring-2 ring-signal/30" : ""}`}
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 space-y-2">
                    <p className="kv-label">
                      {c.findings} finding{c.findings === 1 ? "" : "s"}
                    </p>
                    <h2 className="kv-h3 break-all font-mono">{c.label}</h2>
                  </div>
                  <AvatarStack items={c.victims.map((v) => initials(v))} />
                </div>

                <div>
                  <p className="kv-label">Victim sites</p>
                  <p className="kv-mid mt-1.5">{c.victims.length}</p>
                </div>

                <div className="space-y-2">
                  <p className="kv-label">Victim hosts</p>
                  {/* Plain text on purpose: victims are hacked sites, not links to follow. */}
                  <ul className="flex max-h-[160px] flex-wrap gap-1.5 overflow-y-auto">
                    {c.victims.map((v) => (
                      <li key={v} className="kv-chip h-auto max-w-full break-all py-1 normal-case tracking-normal">
                        {v}
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="space-y-2">
                  <p className="kv-label">Spam hosts ({c.spam_hosts.length})</p>
                  <ul className="flex max-h-[160px] flex-wrap gap-1.5 overflow-y-auto">
                    {c.spam_hosts.map((h) => (
                      <li key={h} className="kv-chip kv-chip-signal h-auto max-w-full break-all py-1 font-mono normal-case tracking-normal">
                        {h}
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="mt-auto pt-1">
                  <button
                    type="button"
                    onClick={() => setSelected(active ? null : c.id)}
                    aria-pressed={active}
                    className="kv-btn kv-btn-ghost kv-btn-sm"
                  >
                    {active ? "Clear highlight" : "Highlight on map"}
                  </button>
                </div>
              </section>
            );
          })}
        </div>
      )}

      {nodes.length > 0 && (
        <Section
          label="Map"
          title="Network map"
          aside={
            <p className="max-w-xl text-[12.5px] text-mute">
              Left: hacked sites. Right: spam hosts. Click a network, or one of its sites, to highlight it.
              {kinds.length > 0 && (
                <>
                  {" "}Lines show how the spam was found: {kinds.map(kindLabel).join("; ")}.
                </>
              )}
            </p>
          }
        >
          <CampaignGraph nodes={nodes} edges={edges} selected={selected} onSelect={setSelected} />
        </Section>
      )}
    </div>
  );
}

"use client";

import { useEffect, useState } from "react";
import CampaignGraph from "@/components/CampaignGraph";
import { AvatarStack, Empty, Notice, PageHead, Section, Spark, Stat, initials } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { getCampaigns, type CampaignsResponse } from "@/lib/campaigns";
import { formatDateTimeIn, useLang, useT, type MessageKey, type TFunction } from "@/lib/i18n";

// Plain-English names for the finding kinds on the graph's edges (the three that have a translation).
const KIND_KEYS: Record<string, MessageKey> = {
  cloaking: "campaigns.kind.cloaking",
  injected_spam: "campaigns.kind.injected",
  redirect_hijack: "campaigns.kind.redirect",
};

function kindName(t: TFunction, kind: string): string {
  const key = KIND_KEYS[kind];
  return key ? t(key) : t("campaignsExtra.kindOther", { kind: kind.replace(/_/g, " ") });
}

export default function CampaignsPage() {
  const t = useT();
  const [lang] = useLang();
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
    <div className="min-w-0 space-y-6">
      <PageHead
        eyebrow={t("campaigns.eyebrow")}
        title={t("campaigns.title")}
        lede={t("campaigns.lede")}
        actions={data ? <p className="kv-label">{t("campaigns.updated", { time: formatDateTimeIn(data.generated_at, lang) })}</p> : undefined}
      />

      {error && <Notice>{t("common.apiOffline", { error })}</Notice>}
      {!error && data === null && <p className="kv-label">{t("campaigns.loading")}</p>}

      {data && campaigns.length === 0 && <Empty>{t("campaigns.empty")}</Empty>}

      {campaigns.length > 0 && largest && (
        <div className="kv-rise grid gap-3.5 md:grid-cols-4">
          <Stat
            tone="ink"
            className="md:col-span-2 md:row-span-2 md:min-h-[300px]"
            label={t("campaigns.largest", { label: largest.label })}
            value={largest.victims.length}
            note={
              largest.victims.length === 1
                ? t("campaigns.largestOne")
                : t("campaigns.largestMany", { count: largest.victims.length })
            }
          >
            <Spark values={victimCounts} height={150} />
          </Stat>
          <Stat label={t("campaigns.networks")} value={campaigns.length} note={t("campaigns.networksNote")} />
          <Stat label={t("campaigns.spamHosts")} value={spamHostTotal} note={t("campaigns.spamHostsNote")} />
          <Stat
            label={t("campaigns.hackedTotal")}
            value={hackedTotal}
            note={t("campaigns.hackedTotalNote")}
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
                className={`kv-card flex min-w-0 flex-col gap-4 ${active ? "border-signal ring-2 ring-signal/30" : ""}`}
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 space-y-2">
                    <p className="kv-label">{c.findings === 1 ? t("campaigns.findingOne") : t("campaigns.findingMany", { count: c.findings })}</p>
                    <h2 className="kv-h3 break-all font-mono">{c.label}</h2>
                  </div>
                  <AvatarStack items={c.victims.map((v) => initials(v))} />
                </div>

                <div>
                  <p className="kv-label">{t("campaigns.victimSites")}</p>
                  <p className="kv-mid mt-1.5">{c.victims.length}</p>
                </div>

                <div className="min-w-0 space-y-2">
                  <p className="kv-label">{t("campaigns.victimHosts")}</p>
                  {/* Plain text on purpose: victims are hacked sites, not links to follow. */}
                  <ul className="flex max-h-[160px] flex-wrap gap-1.5 overflow-y-auto">
                    {c.victims.map((v) => (
                      <li key={v} className="kv-chip h-auto max-w-full break-all py-1 normal-case tracking-normal">
                        {v}
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="min-w-0 space-y-2">
                  <p className="kv-label">{t("campaigns.spamHostsCount", { count: c.spam_hosts.length })}</p>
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
                    {active ? t("campaigns.clear") : t("campaigns.highlight")}
                  </button>
                </div>
              </section>
            );
          })}
        </div>
      )}

      {nodes.length > 0 && (
        <Section
          label={t("campaigns.mapLabel")}
          title={t("campaigns.mapTitle")}
          aside={
            <p className="max-w-xl text-[12.5px] text-mute">
              {t("campaigns.mapNote")}
              {kinds.length > 0 && <> {t("campaigns.mapLines", { kinds: kinds.map((k) => kindName(t, k)).join("; ") })}</>}
            </p>
          }
        >
          <CampaignGraph nodes={nodes} edges={edges} selected={selected} onSelect={setSelected} />
        </Section>
      )}
    </div>
  );
}

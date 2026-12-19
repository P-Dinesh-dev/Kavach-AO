"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import RootCausePanel from "@/components/RootCausePanel";
import { Dist, Empty, Notice, PageHead, Row, Section, Spark, Stat, initials } from "@/components/ui";
import { backfillRootCauses, errorMessage, getRootCauses, startRootCause } from "@/lib/api";
import type { RootCauses, RootCauseSite } from "@/lib/types";

const TYPE_LABELS: Record<string, string> = {
  server_compromise: "Server-side code",
  hosting_account: "Hosting account",
  subdomain_takeover: "Subdomain takeover",
  content_injection: "Content injection",
  feature_abuse: "Feature abuse",
  stale_index: "Already cleaned",
  unknown: "Unclassified",
};

const CLUSTER_KIND: Record<string, string> = {
  ip: "Same server IP",
  asn_org: "Same network",
  vendor: "Same web vendor",
  destination: "Same casino",
  campaign: "Same affiliate ID",
  kit_title: "Same spam kit",
  software: "Same software",
};

type Bar = { label: string; value: number; tone: "signal" | "ink" };

// Largest first; the top bar is signal, the rest ink.
function topFirst(rows: { label: string; value: number }[]): Bar[] {
  return [...rows]
    .sort((a, b) => b.value - a.value)
    .map((r, i) => ({ label: r.label, value: r.value, tone: i === 0 ? "signal" : "ink" }));
}

function DistOrEmpty({ rows }: { rows: Bar[] }) {
  if (rows.length === 0) return <p className="text-[13px] text-mute">No data yet.</p>;
  return <Dist rows={rows} />;
}

export default function RootCausesPage() {
  const [data, setData] = useState<RootCauses | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const [selectedSite, setSelectedSite] = useState<string | null>(null);

  const [tracing, setTracing] = useState(false);
  const [traceNotice, setTraceNotice] = useState<{ queued: number } | { error: string } | null>(null);
  const [retracing, setRetracing] = useState<string | null>(null);
  const [retraceNotice, setRetraceNotice] = useState<{ site: string; scanId: string } | { site: string; error: string } | null>(
    null,
  );

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const rc = await getRootCauses();
        if (alive) {
          setData(rc);
          setError(null);
        }
      } catch (err) {
        if (alive) setError(errorMessage(err));
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [reload]);

  function onRefresh() {
    setLoading(true);
    setError(null);
    setReload((n) => n + 1);
  }

  async function onTraceAll() {
    setTracing(true);
    setTraceNotice(null);
    try {
      const { queued } = await backfillRootCauses();
      setTraceNotice({ queued });
    } catch (err) {
      setTraceNotice({ error: errorMessage(err) });
    } finally {
      setTracing(false);
    }
  }

  async function onRetrace(site: string) {
    setRetracing(site);
    setRetraceNotice(null);
    try {
      const { scan_id } = await startRootCause(site);
      setRetraceNotice({ site, scanId: scan_id });
    } catch (err) {
      setRetraceNotice({ site, error: errorMessage(err) });
    } finally {
      setRetracing(null);
    }
  }

  const sites: RootCauseSite[] = data?.sites ?? [];
  // The first site is selected by default; a user's pick stays while the list reloads.
  const selected = sites.find((s) => s.site === selectedSite) ?? sites[0] ?? null;
  const total = data?.total ?? 0;
  const cloaking = data?.by_flag.find((f) => f.key === "hidden_by_cloaking")?.count ?? 0;
  const cloakingPct = total > 0 ? Math.round((cloaking / total) * 100) : 0;
  const hiddenDays = sites
    .map((s) => s.days_hidden)
    .filter((d): d is number => typeof d === "number")
    .sort((a, b) => a - b);

  return (
    <div className="space-y-6">
      <PageHead
        eyebrow="Root causes · Pathfinder"
        title="Why official sites stay hacked"
        lede="How each confirmed site was most likely broken into, and why nobody fixed it. Passive evidence only: public pages, DNS, certificate logs, web archives and vulnerability databases."
        actions={
          <>
            <button type="button" onClick={onTraceAll} disabled={tracing} className="kv-btn kv-btn-signal">
              {tracing ? "Tracing..." : "Trace all confirmed sites"}
            </button>
            <button type="button" onClick={onRefresh} disabled={loading} className="kv-btn kv-btn-ghost">
              Refresh
            </button>
          </>
        }
      />

      {traceNotice && "queued" in traceNotice && (
        <Notice tone="info">
          Tracing {traceNotice.queued} sites from stored evidence (no searches used). Refresh in a few minutes.
        </Notice>
      )}
      {traceNotice && "error" in traceNotice && <Notice>{traceNotice.error}</Notice>}
      {error && <Notice>API offline or unreachable: {error}</Notice>}
      {loading && <p className="text-sm text-mute">Loading root causes…</p>}

      {data && !loading && (
        <>
          {total === 0 ? (
            <Empty>No root causes yet. Press Trace all confirmed sites.</Empty>
          ) : (
            <section className="kv-card space-y-3">
              <p className="kv-label">The short answers</p>
              <ol className="space-y-3">
                {data.findings.map((f, i) => (
                  <li key={i} className="flex gap-3">
                    <span className="mt-1.5 w-7 shrink-0 font-mono text-[12px] tabular-nums text-signal">
                      {String(i + 1).padStart(2, "0")}
                    </span>
                    <p className="min-w-0 break-words font-display text-[20px] leading-snug [font-variation-settings:'wght'_600,'wdth'_100]">
                      {f}
                    </p>
                  </li>
                ))}
              </ol>
            </section>
          )}

          <div className="grid grid-cols-2 gap-3.5 md:grid-cols-4">
            <Stat
              tone="ink"
              className="col-span-2 md:row-span-2 md:min-h-[300px]"
              label="Sites traced"
              value={total}
              note={`${data.dwell.dated} with a known first-seen date`}
            >
              <Spark values={hiddenDays} height={130} />
            </Stat>
            <Stat label="Median days hidden" value={data.dwell.median_days ?? "–"} />
            <Stat label="Longest" value={data.dwell.max_days ?? "–"} note={data.dwell.max_site ?? undefined} />
            <Stat
              className="col-span-2"
              label="Hidden by cloaking"
              value={cloaking}
              tone={cloaking > 0 ? "signal" : "light"}
              note={total > 0 ? `${cloakingPct}% of ${total} sites` : undefined}
            />
          </div>

          <div className="grid gap-3.5 lg:grid-cols-3">
            <section className="kv-card space-y-3">
              <p className="kv-label">Type of compromise</p>
              <DistOrEmpty
                rows={topFirst(
                  Object.entries(data.by_type).map(([k, n]) => ({ label: TYPE_LABELS[k] ?? k, value: n })),
                )}
              />
            </section>
            <section className="kv-card space-y-3">
              <p className="kv-label">Most likely way in</p>
              <DistOrEmpty rows={topFirst(data.by_entry.map((r) => ({ label: r.label, value: r.count })))} />
            </section>
            <section className="kv-card space-y-3">
              <p className="kv-label">Why they stayed hacked</p>
              <DistOrEmpty rows={topFirst(data.by_flag.map((r) => ({ label: r.label, value: r.count })))} />
            </section>
          </div>

          <Section label="Shared infrastructure" title="What links them">
            {data.clusters.length === 0 ? (
              <p className="text-[13px] text-mute">No shared links found yet.</p>
            ) : (
              <ul className="grid gap-3.5 md:grid-cols-2">
                {data.clusters.map((c, i) => (
                  <li key={`${c.kind}-${c.value}-${i}`} className="flex flex-col gap-2">
                    <Row
                      avatar={c.kind.slice(0, 2).toUpperCase()}
                      title={c.value}
                      meta={`${(CLUSTER_KIND[c.kind] ?? c.kind).toUpperCase()} · ${c.count} SITES`}
                      figure={c.count}
                    />
                    <div className="flex flex-wrap gap-1.5 px-1">
                      {c.sites.map((s) => (
                        <span key={s} className="kv-chip">
                          {s}
                        </span>
                      ))}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Section>

          <Section label="Every site" title="Each site, its way in and why it stayed">
            {sites.length === 0 ? (
              <Empty>No sites traced yet.</Empty>
            ) : (
              <div className="grid gap-3.5 lg:grid-cols-[minmax(300px,380px)_1fr] lg:items-start">
                <aside className="kv-card space-y-3 lg:sticky lg:top-6 lg:max-h-[calc(100vh-3rem)] lg:overflow-y-auto">
                  <div className="flex items-center justify-between">
                    <p className="kv-label">Queue</p>
                    <p className="kv-label">{sites.length} sites</p>
                  </div>
                  <ul className="flex flex-col gap-2">
                    {sites.map((s) => {
                      const isSel = selected?.site === s.site;
                      const top = s.entry[0];
                      return (
                        <li key={s.site}>
                          <button
                            type="button"
                            aria-pressed={isSel}
                            onClick={() => setSelectedSite(s.site)}
                            className="block w-full text-left"
                          >
                            <Row
                              avatar={initials(s.site)}
                              title={s.site}
                              meta={`${s.compromise_label ?? s.compromise_type ?? "Unclassified"} · ${
                                top ? `${top.confidence} confidence` : "no entry recorded"
                              }`}
                              figure={s.days_hidden ?? "–"}
                              sub={s.entry_category}
                              selected={isSel}
                            />
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                </aside>

                <div className="min-w-0 space-y-3">
                  {selected && (
                    <>
                      <div className="flex flex-wrap items-center gap-2">
                        {selected.scan_id && (
                          <Link href={`/scan/${encodeURIComponent(selected.scan_id)}`} className="kv-btn kv-btn-sm">
                            Open the trace
                          </Link>
                        )}
                        <button
                          type="button"
                          onClick={() => void onRetrace(selected.site)}
                          disabled={retracing !== null}
                          className="kv-btn kv-btn-ghost kv-btn-sm"
                        >
                          {retracing === selected.site ? "Re-tracing..." : "Re-trace"}
                        </button>
                      </div>
                      {retraceNotice && retraceNotice.site === selected.site && "error" in retraceNotice && (
                        <Notice>{retraceNotice.error}</Notice>
                      )}
                      {retraceNotice && retraceNotice.site === selected.site && "scanId" in retraceNotice && (
                        <Notice tone="info">
                          Re-trace started for {retraceNotice.site}.{" "}
                          <Link href={`/scan/${encodeURIComponent(retraceNotice.scanId)}`} className="kv-link">
                            Open the trace
                          </Link>
                        </Notice>
                      )}
                      <RootCausePanel rc={selected} />
                    </>
                  )}
                </div>
              </div>
            )}
          </Section>
        </>
      )}
    </div>
  );
}

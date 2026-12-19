"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import RootCausePanel, { CONFIDENCE_KEYS, FLAG_KEYS } from "@/components/RootCausePanel";
import { Dist, Empty, Notice, PageHead, Row, Section, Spark, Stat, initials } from "@/components/ui";
import { backfillRootCauses, errorMessage, getRootCauses, startRootCause } from "@/lib/api";
import { useT, type MessageKey, type TFunction } from "@/lib/i18n";
import type { RootCauses, RootCauseSite } from "@/lib/types";

const TYPE_KEYS: Record<string, MessageKey> = {
  server_compromise: "rootCauses.type.server",
  hosting_account: "rootCauses.type.hosting",
  subdomain_takeover: "rootCauses.type.subdomain",
  content_injection: "rootCauses.type.injection",
  feature_abuse: "rootCauses.type.feature",
  stale_index: "rootCauses.type.cleaned",
  unknown: "rootCauses.type.unknown",
};

const CLUSTER_KEYS: Record<string, MessageKey> = {
  ip: "rootCauses.cluster.ip",
  asn_org: "rootCauses.cluster.network",
  vendor: "rootCauses.cluster.vendor",
  destination: "rootCauses.cluster.casino",
  campaign: "rootCauses.cluster.affiliate",
  kit_title: "rootCauses.cluster.kit",
  software: "rootCauses.cluster.software",
};

type Bar = { label: string; value: number; tone: "signal" | "ink" };

// Largest first; the top bar is signal, the rest ink.
function topFirst(rows: { label: string; value: number }[]): Bar[] {
  return [...rows]
    .sort((a, b) => b.value - a.value)
    .map((r, i) => ({ label: r.label, value: r.value, tone: i === 0 ? "signal" : "ink" }));
}

function DistOrEmpty({ rows }: { rows: Bar[] }) {
  const t = useT();
  if (rows.length === 0) return <p className="text-[13px] text-mute">{t("rootCauses.noData")}</p>;
  return <Dist rows={rows} />;
}

/** A flag or confidence code from the API in the current language; unknown codes are shown as they came. */
function named(t: TFunction, keys: Record<string, MessageKey>, code: string, fallback?: string): string {
  const key = keys[code];
  return key ? t(key) : (fallback ?? code.replace(/_/g, " "));
}

export default function RootCausesPage() {
  const t = useT();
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
    <div className="min-w-0 space-y-6">
      <PageHead
        eyebrow={t("rootCauses.eyebrow")}
        title={t("rootCauses.title")}
        lede={t("rootCauses.lede")}
        actions={
          <>
            <button type="button" onClick={onTraceAll} disabled={tracing} className="kv-btn kv-btn-signal">
              {tracing ? t("rootCauses.tracing") : t("rootCauses.traceAll")}
            </button>
            <button type="button" onClick={onRefresh} disabled={loading} className="kv-btn kv-btn-ghost">
              {t("rootCauses.refresh")}
            </button>
          </>
        }
      />

      {traceNotice && "queued" in traceNotice && <Notice tone="info">{t("rootCauses.traceQueued", { count: traceNotice.queued })}</Notice>}
      {traceNotice && "error" in traceNotice && <Notice>{traceNotice.error}</Notice>}
      {error && <Notice>{t("common.apiOffline", { error })}</Notice>}
      {loading && <p className="text-sm text-mute">{t("rootCauses.loading")}</p>}

      {data && !loading && (
        <>
          {total === 0 ? (
            <Empty>{t("rootCauses.empty")}</Empty>
          ) : (
            <section className="kv-card min-w-0 space-y-3">
              <p className="kv-label">{t("rootCauses.shortAnswers")}</p>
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
              label={t("rootCauses.sitesTraced")}
              value={total}
              note={t("rootCauses.datedNote", { count: data.dwell.dated })}
            >
              <Spark values={hiddenDays} height={130} />
            </Stat>
            <Stat label={t("rootCauses.medianDays")} value={data.dwell.median_days ?? "–"} />
            <Stat label={t("rootCauses.longest")} value={data.dwell.max_days ?? "–"} note={data.dwell.max_site ?? undefined} />
            <Stat
              className="col-span-2"
              label={t("rootCauses.cloaking")}
              value={cloaking}
              tone={cloaking > 0 ? "signal" : "light"}
              note={total > 0 ? t("rootCauses.cloakingNote", { percent: cloakingPct, total }) : undefined}
            />
          </div>

          <div className="grid gap-3.5 lg:grid-cols-3">
            <section className="kv-card min-w-0 space-y-3">
              <p className="kv-label">{t("rootCauses.typeLabel")}</p>
              <DistOrEmpty
                rows={topFirst(
                  Object.entries(data.by_type).map(([k, n]) => ({ label: TYPE_KEYS[k] ? t(TYPE_KEYS[k]) : k, value: n })),
                )}
              />
            </section>
            <section className="kv-card min-w-0 space-y-3">
              <p className="kv-label">{t("rootCauses.wayInLabel")}</p>
              <DistOrEmpty rows={topFirst(data.by_entry.map((r) => ({ label: r.label, value: r.count })))} />
            </section>
            <section className="kv-card min-w-0 space-y-3">
              <p className="kv-label">{t("rootCauses.stayedLabel")}</p>
              <DistOrEmpty rows={topFirst(data.by_flag.map((r) => ({ label: named(t, FLAG_KEYS, r.key, r.label), value: r.count })))} />
            </section>
          </div>

          <Section label={t("rootCauses.sharedLabel")} title={t("rootCauses.sharedTitle")}>
            {data.clusters.length === 0 ? (
              <p className="text-[13px] text-mute">{t("rootCauses.noLinks")}</p>
            ) : (
              <ul className="grid gap-3.5 md:grid-cols-2">
                {data.clusters.map((c, i) => (
                  <li key={`${c.kind}-${c.value}-${i}`} className="flex min-w-0 flex-col gap-2">
                    <Row
                      avatar={c.kind.slice(0, 2).toUpperCase()}
                      title={c.value}
                      meta={t("rootCauses.clusterMeta", {
                        kind: (CLUSTER_KEYS[c.kind] ? t(CLUSTER_KEYS[c.kind]) : c.kind).toUpperCase(),
                        count: c.count,
                      })}
                      figure={c.count}
                    />
                    <div className="flex flex-wrap gap-1.5 px-1">
                      {c.sites.map((s) => (
                        <span key={s} className="kv-chip max-w-full break-all">
                          {s}
                        </span>
                      ))}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Section>

          <Section label={t("rootCauses.everyLabel")} title={t("rootCauses.everyTitle")}>
            {sites.length === 0 ? (
              <Empty>{t("rootCauses.noSites")}</Empty>
            ) : (
              <div className="grid gap-3.5 lg:grid-cols-[minmax(300px,380px)_1fr] lg:items-start">
                <aside className="kv-card min-w-0 space-y-3 lg:sticky lg:top-6 lg:max-h-[calc(100vh-3rem)] lg:overflow-y-auto">
                  <div className="flex items-center justify-between">
                    <p className="kv-label">{t("rootCauses.queue")}</p>
                    <p className="kv-label">{t("rootCauses.sitesCount", { count: sites.length })}</p>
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
                              meta={`${s.compromise_label ?? (s.compromise_type ? named(t, TYPE_KEYS, s.compromise_type, s.compromise_type) : t("rootCauses.type.unknown"))} · ${
                                top ? t("rootCause.confidence", { level: named(t, CONFIDENCE_KEYS, top.confidence, top.confidence) }) : t("rootCauses.noEntry")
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
                            {t("rootCauses.openTrace")}
                          </Link>
                        )}
                        <button
                          type="button"
                          onClick={() => void onRetrace(selected.site)}
                          disabled={retracing !== null}
                          className="kv-btn kv-btn-ghost kv-btn-sm"
                        >
                          {retracing === selected.site ? t("rootCauses.retracing") : t("rootCauses.retrace")}
                        </button>
                      </div>
                      {retraceNotice && retraceNotice.site === selected.site && "error" in retraceNotice && (
                        <Notice>{retraceNotice.error}</Notice>
                      )}
                      {retraceNotice && retraceNotice.site === selected.site && "scanId" in retraceNotice && (
                        <Notice tone="info">
                          {t("rootCauses.retraceStarted", { site: retraceNotice.site })}{" "}
                          <Link href={`/scan/${encodeURIComponent(retraceNotice.scanId)}`} className="kv-link">
                            {t("rootCauses.openTrace")}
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

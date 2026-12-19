"use client";

import { useEffect, useState } from "react";
import StackedBars from "@/components/StackedBars";
import { Empty, Notice, PageHead, Row, Section, Spark, Stat } from "@/components/ui";
import { useT, type MessageKey, type TFunction } from "@/lib/i18n";
import { errorMessage, getRegions, getStats, getTimeseries } from "@/lib/api";
import { authRequired, isLoggedIn } from "@/lib/auth";
import { numericStats, pct, stateSectorRows, totalsOf } from "@/lib/health";
import type { RegionRow, Stats, TimeseriesPoint } from "@/lib/types";

// Totals tiles come from GET /api/stats (keys from the API). Known keys are translated; any other is shown as the API named it.
const STAT_KEYS: Partial<Record<string, MessageKey>> = {
  total_scans: "healthExtra.stat.total_scans",
  watchlist_count: "healthExtra.stat.watchlist_count",
};

function statLabel(t: TFunction, key: string): string {
  const messageKey = STAT_KEYS[key];
  return messageKey ? t(messageKey) : key.replace(/_/g, " ");
}

// Two-letter avatar for a state name: "Andhra Pradesh" -> "AP", "Telangana" -> "TE".
function stateInitials(state: string | null): string {
  const words = (state ?? "").split(/\s+/).filter((w) => w && !["and", "of", "&"].includes(w.toLowerCase()));
  if (words.length === 0) return "?";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0][0] + words[1][0]).toUpperCase();
}

export default function HealthPage() {
  const t = useT();
  const [stats, setStats] = useState<Stats>({});
  const [series, setSeries] = useState<TimeseriesPoint[]>([]);
  const [regions, setRegions] = useState<RegionRow[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    (async () => {
      // /api/stats is protected: ask for it only when this browser may call it. This page is public.
      const required = await authRequired().catch(() => true);
      const statsP: Promise<Stats> = !required || isLoggedIn() ? getStats() : Promise.resolve({});
      // allSettled: one failing endpoint should not hide the others.
      const [s, ts, r] = await Promise.allSettled([statsP, getTimeseries(90), getRegions()]);
      if (!alive) return;
      if (s.status === "fulfilled") setStats(s.value);
      if (ts.status === "fulfilled") setSeries(ts.value);
      if (r.status === "fulfilled") setRegions(r.value);
      const failed = [s, ts, r].filter((x) => x.status === "rejected") as PromiseRejectedResult[];
      setError(failed.length === 3 ? errorMessage(failed[0].reason) : null);
      setLoaded(true);
    })();
    return () => {
      alive = false;
    };
  }, []);

  const regionTotals = totalsOf(regions);
  const extraTiles = numericStats(stats);
  const regionTable = stateSectorRows(regions);
  // Daily checked-page totals: the same timeseries the stacked chart draws, summed per day.
  const daily = series.map((p) => p.red + p.amber + p.green + p.unknown);

  return (
    <div className="space-y-6">
      <PageHead
        eyebrow={t("health.eyebrow")}
        title={t("health.title")}
        lede={t("health.lede")}
      />

      {loaded && error && (
        <Notice>
          {t("health.errorNote", { error })}
        </Notice>
      )}

      <section className="grid gap-3.5 md:grid-cols-3">
        <Stat
          tone="ink"
          className="md:col-span-2 md:min-h-[240px]"
          label={t("health.pagesScanned")}
          value={regionTotals.scanned.toLocaleString()}
        >
          <Spark values={daily} height={130} />
        </Stat>
        <div className="grid grid-cols-2 gap-3.5 md:grid-cols-1">
          {extraTiles.length > 0 ? (
            extraTiles.map(([k, v]) => <Stat key={k} label={statLabel(t, k)} value={v.toLocaleString()} />)
          ) : (
            <>
              <Stat label={t("health.compromised")} value={regionTotals.compromised.toLocaleString()} tone="signal" />
              <Stat label={t("health.shareCompromised")} value={pct(regionTotals.rate)} />
            </>
          )}
        </div>
      </section>

      <Section label={t("health.dailyLabel")} title={t("health.dailyTitle")}>
        <div className="kv-card">
          <StackedBars data={series} />
        </div>
      </Section>

      <Section label={t("health.breakdownLabel")} title={t("health.breakdownTitle")}>
        {regions.length === 0 ? (
          <Empty>{t("regionTable.empty")}</Empty>
        ) : (
          <ul className="flex max-h-[560px] flex-col gap-2 overflow-y-auto pr-1">
            {regionTable.map((r) => (
              <li key={`${r.state}|${r.sector}`}>
                <Row
                  avatar={stateInitials(r.state)}
                  title={r.state}
                  meta={r.sector}
                  figure={pct(r.rate)}
                  sub={t("health.rowSub", { compromised: r.compromised, scanned: r.scanned })}
                />
              </li>
            ))}
          </ul>
        )}
      </Section>
    </div>
  );
}

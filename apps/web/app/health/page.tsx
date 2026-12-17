"use client";

import { useEffect, useState } from "react";
import StackedBars from "@/components/StackedBars";
import { Empty, Notice, PageHead, Row, Section, Spark, Stat } from "@/components/ui";
import { errorMessage, getRegions, getStats, getTimeseries } from "@/lib/api";
import { authRequired, isLoggedIn } from "@/lib/auth";
import { numericStats, pct, stateSectorRows, totalsOf } from "@/lib/health";
import type { RegionRow, Stats, TimeseriesPoint } from "@/lib/types";

// Two-letter avatar for a state name: "Andhra Pradesh" -> "AP", "Telangana" -> "TE".
function stateInitials(state: string | null): string {
  const words = (state ?? "").split(/\s+/).filter((w) => w && !["and", "of", "&"].includes(w.toLowerCase()));
  if (words.length === 0) return "?";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0][0] + words[1][0]).toUpperCase();
}

export default function HealthPage() {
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
      const [s, t, r] = await Promise.allSettled([statsP, getTimeseries(90), getRegions()]);
      if (!alive) return;
      if (s.status === "fulfilled") setStats(s.value);
      if (t.status === "fulfilled") setSeries(t.value);
      if (r.status === "fulfilled") setRegions(r.value);
      const failed = [s, t, r].filter((x) => x.status === "rejected") as PromiseRejectedResult[];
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
        eyebrow="India health"
        title="India web health"
        lede="Public, aggregated view of official Indian websites we have scanned. Counts only: no domain names are shown here."
      />

      {loaded && error && (
        <Notice>
          API offline or unreachable: {error}. This page fills in once the API is running.
        </Notice>
      )}

      <section className="grid gap-3.5 md:grid-cols-3">
        <Stat
          tone="ink"
          className="md:col-span-2 md:min-h-[240px]"
          label="Pages scanned"
          value={regionTotals.scanned.toLocaleString()}
        >
          <Spark values={daily} height={130} />
        </Stat>
        <div className="grid grid-cols-2 gap-3.5 md:grid-cols-1">
          {extraTiles.length > 0 ? (
            extraTiles.map(([k, v]) => <Stat key={k} label={k.replace(/_/g, " ")} value={v.toLocaleString()} />)
          ) : (
            <>
              <Stat label="Compromised" value={regionTotals.compromised.toLocaleString()} tone="signal" />
              <Stat label="Share compromised" value={pct(regionTotals.rate)} />
            </>
          )}
        </div>
      </section>

      <Section label="Daily" title="Last 90 days">
        <div className="kv-card">
          <StackedBars data={series} />
        </div>
      </Section>

      <Section label="Breakdown" title="By state and sector">
        {regions.length === 0 ? (
          <Empty>No regional data yet.</Empty>
        ) : (
          <ul className="flex max-h-[560px] flex-col gap-2 overflow-y-auto pr-1">
            {regionTable.map((r) => (
              <li key={`${r.state}|${r.sector}`}>
                <Row
                  avatar={stateInitials(r.state)}
                  title={r.state}
                  meta={r.sector}
                  figure={pct(r.rate)}
                  sub={`${r.compromised} of ${r.scanned} compromised`}
                />
              </li>
            ))}
          </ul>
        )}
      </Section>
    </div>
  );
}

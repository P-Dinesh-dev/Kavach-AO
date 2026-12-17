"use client";

import { useEffect, useState } from "react";
import StackedBars from "@/components/v1/StackedBars";
import { Empty, Notice, PageHead, Section, Stat } from "@/components/v1/ui";
import { errorMessage, getRegions, getStats, getTimeseries } from "@/lib/api";
import { authRequired, isLoggedIn } from "@/lib/auth";
import { numericStats, pct, stateSectorRows, totalsOf } from "@/lib/health";
import type { RegionRow, Stats, TimeseriesPoint } from "@/lib/types";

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

  return (
    <div className="space-y-8">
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

      <section className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {extraTiles.length > 0 ? (
          extraTiles.map(([k, v]) => <Stat key={k} label={k.replace(/_/g, " ")} value={v.toLocaleString()} />)
        ) : (
          <>
            <Stat label="Pages scanned" value={regionTotals.scanned.toLocaleString()} />
            <Stat label="Compromised" value={regionTotals.compromised.toLocaleString()} tone="signal" />
            <Stat label="Share compromised" value={pct(regionTotals.rate)} tone="ink" />
          </>
        )}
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
          <div className="kv-card overflow-x-auto p-2">
            <table className="kv-table">
              <thead>
                <tr>
                  <th>State or UT</th>
                  <th>Sector</th>
                  <th className="text-right">Scanned</th>
                  <th className="text-right">Compromised</th>
                  <th className="text-right">Share</th>
                </tr>
              </thead>
              <tbody>
                {regionTable.map((r) => (
                  <tr key={`${r.state}|${r.sector}`}>
                    <td>{r.state}</td>
                    <td className="capitalize">{r.sector}</td>
                    <td className="text-right tabular-nums">{r.scanned}</td>
                    <td className="text-right tabular-nums">{r.compromised}</td>
                    <td className="text-right tabular-nums">{pct(r.rate)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>
    </div>
  );
}

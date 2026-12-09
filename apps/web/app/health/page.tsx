"use client";

import { useEffect, useMemo, useState } from "react";
import IndiaMapClient from "@/components/IndiaMapClient";
import RegionTable from "@/components/RegionTable";
import StackedBars from "@/components/StackedBars";
import { errorMessage, getRegions, getStats, getTimeseries } from "@/lib/api";
import { byState, numericStats, pct, totalsOf, UNKNOWN_STATE } from "@/lib/health";
import type { RegionRow, Stats, TimeseriesPoint } from "@/lib/types";

function Tile({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded border border-slate-200 bg-white p-3">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="text-2xl font-semibold tabular-nums">{value}</p>
    </div>
  );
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
      // allSettled: one failing endpoint should not hide the others.
      const [s, t, r] = await Promise.allSettled([getStats(), getTimeseries(90), getRegions()]);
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
  const mapPoints = useMemo(
    () =>
      byState(regions)
        .filter((s) => s.state !== UNKNOWN_STATE)
        .map((s) => ({ state: s.state, scanned: s.scanned, compromised: s.compromised })),
    [regions],
  );

  return (
    <div className="space-y-8">
      <section className="space-y-2">
        <h1 className="text-2xl font-semibold">India web health</h1>
        <p className="text-sm text-slate-600">
          Public, aggregated view of official Indian websites we have scanned. Counts only: no domain names
          are shown here.
        </p>
        {loaded && error && (
          <p className="rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
            API offline or unreachable: {error}. This page fills in once the API is running.
          </p>
        )}
      </section>

      <section className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {extraTiles.length > 0 ? (
          extraTiles.map(([k, v]) => <Tile key={k} label={k.replace(/_/g, " ")} value={v.toLocaleString()} />)
        ) : (
          <>
            <Tile label="Pages scanned" value={regionTotals.scanned.toLocaleString()} />
            <Tile label="Compromised" value={regionTotals.compromised.toLocaleString()} />
            <Tile label="Share compromised" value={pct(regionTotals.rate)} />
          </>
        )}
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Last 90 days</h2>
        <div className="rounded border border-slate-200 bg-white p-4">
          <StackedBars data={series} />
        </div>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Map</h2>
        <IndiaMapClient points={mapPoints} />
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">By state and sector</h2>
        <div className="rounded border border-slate-200 bg-white p-4">
          <RegionTable rows={regions} />
        </div>
      </section>
    </div>
  );
}

"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import IndiaMapClient from "@/components/v1/IndiaMapClient";
import ScanTable from "@/components/v1/ScanTable";
import { errorMessage, getRegions, getStats, listScans, startHunt } from "@/lib/api";
import { byState, UNKNOWN_STATE } from "@/lib/health";
import { startSweep } from "@/lib/sweeps";
import type { RegionRow, Scan, Stats } from "@/lib/types";

// How often the scan list is re-read while a scan is still running.
const RUNNING_POLL_MS = 5000;

function StatsList({ stats }: { stats: Stats }) {
  const entries = Object.entries(stats);
  if (entries.length === 0) return <p className="text-sm text-slate-400">No stats.</p>;
  return (
    <dl className="grid grid-cols-2 gap-2 text-sm md:grid-cols-4">
      {entries.map(([k, v]) => (
        <div key={k} className="rounded border border-slate-200 bg-white p-2">
          <dt className="text-xs text-slate-500">{k}</dt>
          <dd className="font-mono">
            {typeof v === "object" && v !== null ? JSON.stringify(v) : String(v)}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export default function HuntPage() {
  const router = useRouter();
  const [scans, setScans] = useState<Scan[]>([]);
  const [stats, setStats] = useState<Stats>({});
  const [loadError, setLoadError] = useState<string | null>(null);
  const [regions, setRegions] = useState<RegionRow[]>([]);

  const [seeds, setSeeds] = useState("");
  const [maxQueries, setMaxQueries] = useState(8);
  const [busy, setBusy] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [sweeping, setSweeping] = useState(false);
  const [sweepMessage, setSweepMessage] = useState<{ scanId: string } | { error: string } | null>(null);

  // Re-reads the scan list. Errors are shown as the same load banner as the first load.
  const refreshScans = useCallback(async () => {
    try {
      setScans(await listScans());
      setLoadError(null);
    } catch (err) {
      setLoadError(errorMessage(err));
    }
  }, []);

  const anyRunning = scans.some((s) => s.status === "running");

  // While a scan runs, re-read the list every few seconds. Stops by itself when none run.
  useEffect(() => {
    if (!anyRunning) return;
    const id = setInterval(() => {
      void refreshScans();
    }, RUNNING_POLL_MS);
    return () => clearInterval(id);
  }, [anyRunning, refreshScans]);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const [s, st] = await Promise.all([listScans(), getStats()]);
        if (alive) {
          setScans(s);
          setStats(st);
          setLoadError(null);
        }
      } catch (err) {
        if (alive) setLoadError(errorMessage(err));
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  // Regional counts for the map. Failure here is silent: the map shows an empty state.
  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const rows = await getRegions();
        if (alive) setRegions(rows);
      } catch {
        // API offline: the map stays empty and the rest of the page still works.
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  const mapPoints = useMemo(
    () =>
      byState(regions)
        .filter((s) => s.state !== UNKNOWN_STATE)
        .map((s) => ({ state: s.state, scanned: s.scanned, compromised: s.compromised })),
    [regions],
  );

  async function onStart(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setStartError(null);
    try {
      const { scan_id } = await startHunt({
        seeds: seeds
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean),
        max_queries: maxQueries,
      });
      void refreshScans();
      router.push(`/scan/${encodeURIComponent(scan_id)}`);
    } catch (err) {
      setStartError(errorMessage(err));
      setBusy(false);
    }
  }

  async function onSweep() {
    setSweeping(true);
    setSweepMessage(null);
    try {
      const { scan_id } = await startSweep({ domains: [], limit: 40 });
      setSweepMessage({ scanId: scan_id });
      await refreshScans();
    } catch (err) {
      setSweepMessage({ error: errorMessage(err) });
    } finally {
      setSweeping(false);
    }
  }

  return (
    <div className="space-y-8">
      <section className="space-y-3">
        <h1 className="text-2xl font-semibold">Hunt</h1>
        <p className="text-sm text-slate-600">
          Searches for suspicious official-looking pages, then checks the top suspects in live browsers.
        </p>
        <form onSubmit={onStart} className="space-y-3 rounded border border-slate-200 bg-white p-4">
          <label className="block text-sm">
            <span className="mb-1 block font-medium">Seeds (optional, one per line)</span>
            <textarea
              value={seeds}
              onChange={(e) => setSeeds(e.target.value)}
              rows={3}
              className="w-full rounded border border-slate-300 p-2 font-mono text-sm"
              placeholder="leave empty for default seeds"
            />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block font-medium">Max queries</span>
            <input
              type="number"
              min={1}
              max={100}
              value={maxQueries}
              onChange={(e) => setMaxQueries(Number(e.target.value) || 1)}
              className="w-32 rounded border border-slate-300 p-2 text-sm"
            />
          </label>
          <div className="flex flex-wrap items-start gap-3">
            <button
              type="submit"
              disabled={busy}
              className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
            >
              {busy ? "Starting..." : "Start hunt"}
            </button>
            <div className="space-y-1">
              <button
                type="button"
                onClick={onSweep}
                disabled={sweeping}
                className="rounded border border-slate-300 px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
              >
                {sweeping ? "Sweeping..." : "Sweep sitemaps (free)"}
              </button>
              <p className="text-xs text-slate-500">Reads official sites&apos; sitemaps. Uses no search quota.</p>
              {sweepMessage && "scanId" in sweepMessage && (
                <p className="text-xs text-green-800">
                  Sweep started.{" "}
                  <Link href={`/scan/${encodeURIComponent(sweepMessage.scanId)}`} className="underline">
                    Open it
                  </Link>
                </p>
              )}
              {sweepMessage && "error" in sweepMessage && (
                <p className="text-xs text-red-700">{sweepMessage.error}</p>
              )}
            </div>
          </div>
          {startError && <p className="text-sm text-red-700">{startError}</p>}
        </form>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Stats</h2>
        {loadError ? (
          <p className="text-sm text-amber-800">API offline or unreachable: {loadError}</p>
        ) : (
          <StatsList stats={stats} />
        )}
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">India map</h2>
        <IndiaMapClient points={mapPoints} height={320} />
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Recent scans</h2>
        <div className="overflow-x-auto rounded border border-slate-200 bg-white p-3">
          <ScanTable scans={scans} />
        </div>
      </section>
    </div>
  );
}

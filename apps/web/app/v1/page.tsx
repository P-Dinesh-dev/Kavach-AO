"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { LevelBadge } from "@/components/v1/Badges";
import IndiaMapClient from "@/components/v1/IndiaMapClient";
import ScanTable from "@/components/v1/ScanTable";
import { Notice, PageHead, Stat } from "@/components/v1/ui";
import { errorMessage, getRegions, getStats, listScans, startHunt } from "@/lib/api";
import { byState, UNKNOWN_STATE } from "@/lib/health";
import { startSweep } from "@/lib/sweeps";
import type { Level, RegionRow, Scan, Stats } from "@/lib/types";

// How often the scan list is re-read while a scan is still running.
const RUNNING_POLL_MS = 5000;

const LEVEL_ORDER: readonly Level[] = ["red", "amber", "green", "unknown"];

function isLevel(key: string): key is Level {
  return (LEVEL_ORDER as readonly string[]).includes(key);
}

// Numeric fields of a stats value. Anything that is not a number is dropped.
function asCount(value: unknown): number | null {
  return typeof value === "number" ? value : null;
}

// Entries of an object-valued stats field (by_level, by_suffix) whose values are numbers.
function countEntries(value: unknown): [string, number][] {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return [];
  return Object.entries(value as Record<string, unknown>).filter(
    (entry): entry is [string, number] => typeof entry[1] === "number",
  );
}

function levelRows(value: unknown): [string, number][] {
  return countEntries(value).sort((a, b) => {
    const ai = isLevel(a[0]) ? LEVEL_ORDER.indexOf(a[0]) : LEVEL_ORDER.length;
    const bi = isLevel(b[0]) ? LEVEL_ORDER.indexOf(b[0]) : LEVEL_ORDER.length;
    return ai - bi || a[0].localeCompare(b[0]);
  });
}

function StatsBlock({ stats }: { stats: Stats }) {
  const totalScans = asCount(stats.total_scans);
  const watchlistCount = asCount(stats.watchlist_count);
  const byLevel = levelRows(stats.by_level);
  const bySuffix = countEntries(stats.by_suffix);

  if (Object.keys(stats).length === 0) {
    return <p className="text-sm text-mute">No stats yet.</p>;
  }

  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
      <Stat label="Total scans" value={totalScans ?? "-"} tone="ink" />
      <Stat label="Watchlist" value={watchlistCount ?? "-"} />
      <div className="kv-card col-span-2 space-y-3">
        <p className="kv-label">By level</p>
        {byLevel.length === 0 ? (
          <p className="text-sm text-mute">No scans yet.</p>
        ) : (
          <ul className="space-y-2">
            {byLevel.map(([level, count]) => (
              <li key={level} className="flex items-center justify-between gap-3">
                {isLevel(level) ? <LevelBadge level={level} /> : <span className="kv-chip">{level}</span>}
                <span className="font-mono text-sm font-medium tabular-nums">{count}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="kv-card col-span-2 space-y-3">
        <p className="kv-label">By suffix</p>
        {bySuffix.length === 0 ? (
          <p className="text-sm text-mute">No domains yet.</p>
        ) : (
          <div className="flex flex-wrap gap-2">
            {bySuffix.map(([suffix, count]) => (
              <span key={suffix} className="kv-chip">
                {suffix}
                <strong className="font-semibold text-ink tabular-nums">{count}</strong>
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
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
      <PageHead
        eyebrow="Hunt"
        title="Find hacked official sites"
        accent="Sweep the sitemaps, then send the browsers in."
        lede="Searches for suspicious official-looking pages, then checks the top suspects in live browsers."
      />

      <form onSubmit={onStart} className="kv-card kv-rise space-y-5">
        <label className="block space-y-2">
          <span className="kv-label block">Seeds (optional, one per line)</span>
          <textarea
            value={seeds}
            onChange={(e) => setSeeds(e.target.value)}
            rows={3}
            className="kv-input font-mono text-sm"
            placeholder="leave empty for default seeds"
          />
        </label>
        <label className="block space-y-2">
          <span className="kv-label block">Max queries</span>
          <input
            type="number"
            min={1}
            max={100}
            value={maxQueries}
            onChange={(e) => setMaxQueries(Number(e.target.value) || 1)}
            className="kv-input w-32 font-mono text-sm"
          />
        </label>
        <div className="flex flex-wrap items-start gap-4">
          <button type="submit" disabled={busy} className="kv-btn kv-btn-signal">
            {busy ? "Starting..." : "Start hunt"}
          </button>
          <div className="space-y-2">
            <button type="button" onClick={onSweep} disabled={sweeping} className="kv-btn kv-btn-ghost">
              {sweeping ? "Sweeping..." : "Sweep sitemaps (free)"}
            </button>
            <p className="text-[12.5px] text-mute">Reads official sites&apos; sitemaps. Uses no search quota.</p>
            {sweepMessage && "scanId" in sweepMessage && (
              <p className="text-[12.5px] text-ink">
                Sweep started.{" "}
                <Link href={`/scan/${encodeURIComponent(sweepMessage.scanId)}`} className="kv-link">
                  Open it
                </Link>
              </p>
            )}
            {sweepMessage && "error" in sweepMessage && (
              <p className="text-[12.5px] text-signal">{sweepMessage.error}</p>
            )}
          </div>
        </div>
        {startError && <p className="text-sm text-signal">{startError}</p>}
      </form>

      <section className="kv-rise space-y-4">
        <div className="space-y-1.5">
          <p className="kv-label">Overview</p>
          <h2 className="kv-h2">Stats</h2>
        </div>
        {loadError ? <Notice>API offline or unreachable: {loadError}</Notice> : <StatsBlock stats={stats} />}
      </section>

      <section className="kv-card kv-rise space-y-4">
        <p className="kv-label">India map</p>
        <IndiaMapClient points={mapPoints} height={320} />
      </section>

      <section className="kv-rise space-y-4">
        <div className="space-y-1.5">
          <p className="kv-label">Scans</p>
          <h2 className="kv-h2">Recent scans</h2>
        </div>
        <div className="kv-card overflow-x-auto p-0">
          <ScanTable scans={scans} />
        </div>
      </section>
    </div>
  );
}

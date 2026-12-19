"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import IndiaMapClient from "@/components/IndiaMapClient";
import { AvatarStack, Bars, Dist, Notice, PageHead, Pulse, Ring, Row, Spark, Stat, Switch, initials } from "@/components/ui";
import { errorMessage, getRegions, getStats, getTimeseries, listScans, startHunt } from "@/lib/api";
import { formatDateIn, formatDateTimeIn, levelName, relativeTime, statusName, useLang, useT, type Lang, type TFunction } from "@/lib/i18n";
import { byState, UNKNOWN_STATE } from "@/lib/health";
import { startSweep } from "@/lib/sweeps";
import type { Level, RegionRow, Scan, Stats, TimeseriesPoint } from "@/lib/types";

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

const LEVEL_TONE = { red: "signal", amber: "gold", green: "ok", unknown: "ink" } as const;

/** "scan" or "hunt" in the current language; other kinds are shown as the API sends them. */
function kindName(t: TFunction, kind: string): string {
  if (kind === "scan") return t("common.kind.scan");
  if (kind === "hunt") return t("common.kind.hunt");
  return kind;
}

/** Level label for a scan: its translated level, or "no verdict" when there is none. */
function scanLevel(t: TFunction, level: string | null | undefined): string {
  return level ? levelName(t, level) : t("common.noVerdict");
}

/** The reference "overview" bento: ink hero with a sparkline, status, next up, queue, distribution, week. */
function Overview({ stats, scans, series }: { stats: Stats; scans: Scan[]; series: TimeseriesPoint[] }) {
  const t = useT();
  const [lang] = useLang();
  const totalScans = asCount(stats.total_scans);
  const watchlistCount = asCount(stats.watchlist_count);
  const byLevel = levelRows(stats.by_level);
  const red = byLevel.find(([l]) => l === "red")?.[1] ?? 0;
  const amber = byLevel.find(([l]) => l === "amber")?.[1] ?? 0;

  // Running total of red + amber verdicts over the last 30 days: the hero sparkline.
  const recent = series.slice(-30);
  const spark = recent.reduce<number[]>((acc, p) => [...acc, (acc.at(-1) ?? 0) + p.red + p.amber], []);
  const added = recent.slice(-7).reduce((n, p) => n + p.red + p.amber, 0);

  // Scans per day for the last 7 days; today is the hot bar.
  const week = series.slice(-7);
  const weekVals = week.map((p) => p.red + p.amber + p.green + p.unknown);
  const weekLabels = week.map((p) => formatDateIn(new Date(`${p.date}T00:00:00`), lang, { weekday: "short" }));

  const running = scans.find((s) => s.status === "running");
  const latest = running ?? scans[0];
  const redScans = scans.filter((s) => s.level === "red" && s.kind === "scan").slice(0, 3);

  return (
    <div className="grid gap-3.5 md:grid-cols-3 md:grid-rows-[repeat(3,minmax(190px,auto))]">
      <Stat
        tone="ink"
        className="md:col-span-2 md:row-span-2 md:min-h-[394px]"
        label={t("home.redVerdicts", {
          date: formatDateIn(new Date(), lang, { weekday: "short", day: "numeric", month: "short" }),
        })}
        value={red}
        note={t("home.heroNote", { added, amber, total: totalScans ?? 0 })}
      >
        <Spark values={spark} height={150} />
      </Stat>

      <article className="kv-card flex flex-col">
        <p className="kv-label">{t("home.agents")}</p>
        <div className="mt-[18px] flex items-center gap-4">
          <Switch on={Boolean(running)} />
          {running ? <Pulse /> : <span className="h-2.5 w-2.5 rounded-full bg-ink/20" aria-hidden="true" />}
        </div>
        <p className="mt-1.5 text-[13px] text-mute">{running ? t("home.agentsRunning") : t("home.agentsIdle")}</p>
        <p className="kv-label mt-auto pt-3">{t("home.lastScan", { date: formatDateTimeIn(scans[0]?.started, lang) })}</p>
      </article>

      <article className="kv-card flex flex-col">
        <p className="kv-label">{running ? t("home.runningNow") : t("home.latestScan")}</p>
        {latest ? (
          <>
            <p className="kv-h3 mt-3 break-all !text-[20px]">{latest.target || latest.domain}</p>
            <p className="mt-1.5 text-[13px] text-mute">
              {kindName(t, latest.kind)} · {scanLevel(t, latest.level)}
              {latest.risk_score != null ? ` · ${t("home.risk", { risk: latest.risk_score })}` : ""}
            </p>
            <Link
              href={`/scan/${encodeURIComponent(latest.id)}`}
              className="mt-auto pt-3 font-mono text-[13px] tracking-[0.02em] text-signal tabular-nums hover:underline"
            >
              {t("home.openTheatre", { time: relativeTime(latest.started, t) })}
            </Link>
          </>
        ) : (
          <p className="mt-3 text-[13px] text-mute">{t("home.noScans")}</p>
        )}
      </article>

      <article className="kv-card flex flex-col">
        <p className="kv-label">{t("home.watchlist")}</p>
        <div className="mt-auto flex items-end justify-between pt-3">
          <p className="kv-mid">
            {watchlistCount ?? "-"} <small className="font-sans text-[14px] text-mute [font-variation-settings:normal]">{t("home.sites")}</small>
          </p>
          <AvatarStack items={redScans.map((s) => initials(s.domain || s.target))} />
        </div>
        <ul className="mt-3 space-y-1.5">
          {redScans.map((s) => (
            <li key={s.id} className="flex justify-between gap-3 text-[12.5px]">
              <span className="min-w-0 truncate">{s.domain || s.target}</span>
              <em className="flex-none font-mono text-[10px] not-italic uppercase tracking-[0.08em] text-mute">
                {relativeTime(s.started, t)}
              </em>
            </li>
          ))}
        </ul>
      </article>

      <article className="kv-card flex flex-col">
        <p className="kv-label">{t("home.byLevel")}</p>
        <p className="kv-mid mt-3 flex items-center gap-2">
          {totalScans ?? "-"} <small className="font-sans text-[14px] text-mute [font-variation-settings:normal]">{t("home.scans")}</small>
        </p>
        <div className="mt-auto pt-3">
          <Dist
            rows={byLevel.map(([l, n]) => ({
              label: isLevel(l) ? levelName(t, l) : l,
              value: n,
              tone: isLevel(l) ? LEVEL_TONE[l] : "ink",
            }))}
          />
        </div>
      </article>

      <article className="kv-card flex flex-col">
        <p className="kv-label">{t("home.thisWeek")}</p>
        <p className="kv-mid mt-3">
          {weekVals.reduce((a, b) => a + b, 0)}{" "}
          <small className="font-sans text-[14px] text-mute [font-variation-settings:normal]">{t("home.scans")}</small>
        </p>
        <div className="mt-auto pt-3">
          {weekVals.length > 0 ? (
            <Bars values={weekVals} labels={weekLabels} hot={weekVals.length - 1} />
          ) : (
            <p className="text-[12.5px] text-mute">{t("home.noScansWeek")}</p>
          )}
        </div>
      </article>
    </div>
  );
}

function SuffixCard({ stats }: { stats: Stats }) {
  const t = useT();
  const bySuffix = countEntries(stats.by_suffix).sort((a, b) => b[1] - a[1]);
  return (
    <article className="kv-card flex flex-col">
      <p className="kv-label">{t("home.suffixes")}</p>
      {bySuffix.length === 0 ? (
        <p className="mt-3 text-[13px] text-mute">{t("home.noDomains")}</p>
      ) : (
        <ul className="mt-4 flex flex-wrap gap-2">
          {bySuffix.map(([suffix, count]) => (
            <li key={suffix} className="kv-chip">
              {suffix}
              <b className="font-display [font-variation-settings:'wght'_750,'wdth'_100]">{count}</b>
            </li>
          ))}
        </ul>
      )}
    </article>
  );
}

/** Scan row meta line: "scan · done · 12 Dec, 10:14" in the current language. */
function rowMeta(t: TFunction, lang: Lang, s: Scan): string {
  return t("home.rowMeta", { kind: kindName(t, s.kind), status: statusName(t, s.status), date: formatDateTimeIn(s.started, lang) });
}

export default function HuntPage() {
  const t = useT();
  const [lang] = useLang();
  const router = useRouter();
  const [scans, setScans] = useState<Scan[]>([]);
  const [stats, setStats] = useState<Stats>({});
  const [loadError, setLoadError] = useState<string | null>(null);
  const [regions, setRegions] = useState<RegionRow[]>([]);
  const [series, setSeries] = useState<TimeseriesPoint[]>([]);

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
        const [rows, ts] = await Promise.all([getRegions(), getTimeseries(30)]);
        if (alive) {
          setRegions(rows);
          setSeries(ts);
        }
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

  let sweepNotice: ReactNode = null;
  if (sweepMessage && "scanId" in sweepMessage) {
    sweepNotice = (
      <Notice tone="info">
        {t("home.sweepStarted")}{" "}
        <Link href={`/scan/${encodeURIComponent(sweepMessage.scanId)}`} className="kv-link">
          {t("home.openIt")}
        </Link>
      </Notice>
    );
  } else if (sweepMessage && "error" in sweepMessage) {
    sweepNotice = <Notice>{sweepMessage.error}</Notice>;
  }

  return (
    <div className="space-y-6">
      <PageHead
        eyebrow={t("home.eyebrow")}
        title={t("home.title")}
        accent={t("home.accent")}
        actions={
          <>
            <button type="button" onClick={onSweep} disabled={sweeping} className="kv-btn kv-btn-ghost">
              {sweeping ? t("common.sweeping") : t("home.sweep")}
            </button>
            <a href="#hunt" className="kv-btn kv-btn-signal">
              {t("home.newHunt")}
            </a>
          </>
        }
      />
      {sweepNotice}

      {loadError ? (
        <Notice>{t("common.apiOffline", { error: loadError })}</Notice>
      ) : (
        <div className="kv-rise">
          <Overview stats={stats} scans={scans} series={series} />
        </div>
      )}

      <div className="grid gap-3.5 lg:grid-cols-3">
        <form id="hunt" onSubmit={onStart} className="kv-card kv-rise flex flex-col gap-4 lg:col-span-2">
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0">
              <p className="kv-label">{t("home.newHuntLabel")}</p>
              <p className="kv-h2 mt-2">{t("home.searchTitle")}</p>
              <p className="mt-1.5 text-[13px] text-mute">{t("home.searchLede")}</p>
            </div>
            <Ring value={Math.min(100, maxQueries)} label={maxQueries} />
          </div>
          <div className="grid gap-3 md:grid-cols-[1fr_140px]">
            <label className="block min-w-0 space-y-1.5">
              <span className="kv-label block">{t("home.seeds")}</span>
              <textarea
                value={seeds}
                onChange={(e) => setSeeds(e.target.value)}
                rows={3}
                className="kv-input font-mono"
                placeholder={t("home.seedsPlaceholder")}
              />
            </label>
            <label className="block space-y-1.5">
              <span className="kv-label block">{t("home.maxQueries")}</span>
              <input
                type="number"
                min={1}
                max={100}
                value={maxQueries}
                onChange={(e) => setMaxQueries(Number(e.target.value) || 1)}
                className="kv-input font-mono"
              />
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <button type="submit" disabled={busy} className="kv-btn kv-btn-signal">
              {busy ? t("common.starting") : t("home.startHunt")}
            </button>
            <p className="font-mono text-[10px] uppercase tracking-[0.1em] text-mute">{t("home.quota")}</p>
          </div>
          {startError && <p role="alert" className="break-words text-[13px] font-medium text-red-700">{startError}</p>}
        </form>
        <SuffixCard stats={stats} />
      </div>

      <div className="grid gap-3.5 lg:grid-cols-[1.1fr_1fr]">
        <section className="kv-card kv-rise flex min-w-0 flex-col gap-3">
          <div className="flex items-center justify-between gap-3">
            <p className="kv-label">{t("home.indiaMap")}</p>
            <p className="kv-label">{t("home.states", { count: mapPoints.length })}</p>
          </div>
          <IndiaMapClient points={mapPoints} height={420} />
        </section>

        <section className="kv-card kv-rise flex min-h-0 min-w-0 flex-col">
          <header className="mb-3.5 flex flex-wrap items-center justify-between gap-2">
            <p className="kv-label">{t("home.recentScans", { count: scans.length })}</p>
            <p className="kv-label">{t("home.newestFirst")}</p>
          </header>
          {scans.length === 0 ? (
            <p className="text-[13px] text-mute">{t("home.noScans")}</p>
          ) : (
            <ul className="-mr-2 flex max-h-[520px] flex-col gap-2 overflow-y-auto pr-2">
              {scans.map((s, i) => (
                <li key={s.id}>
                  <Row
                    href={`/scan/${encodeURIComponent(s.id)}`}
                    selected={i === 0}
                    avatar={initials(s.domain || s.target)}
                    title={s.target || s.domain}
                    meta={rowMeta(t, lang, s)}
                    figure={
                      s.risk_score != null ? (
                        <span className={s.level === "red" ? "text-signal" : ""}>{s.risk_score}</span>
                      ) : (
                        "-"
                      )
                    }
                    sub={scanLevel(t, s.level)}
                  />
                </li>
              ))}
            </ul>
          )}
          <p className="kv-label mt-auto pt-3 leading-relaxed">
            {t("home.rowsHint")}{" "}
            <Link href="/evidence" className="kv-link normal-case tracking-normal">
              {t("home.allEvidence")}
            </Link>
          </p>
        </section>
      </div>
    </div>
  );
}

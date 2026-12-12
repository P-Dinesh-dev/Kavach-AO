"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { errorMessage } from "@/lib/api";
import {
  STATUS_LABEL,
  STATUS_ORDER,
  barColour,
  countByStatus,
  fetchUsage,
  formatLimitText,
  groupByCategory,
  liveFacts,
  limitPercent,
  relativeTime,
  statusBadgeClass,
  type UsageLimit,
  type UsageProvider,
  type UsageResponse,
  type UsageStatus,
} from "@/lib/usage";

const REFRESH_MS = 60_000;
const CLOCK_MS = 30_000;

export default function UsagePage() {
  const [data, setData] = useState<UsageResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  // Epoch ms of the last completed fetch, and a clock used for relative times.
  const [fetchedAt, setFetchedAt] = useState<number | null>(null);
  const [now, setNow] = useState(0);

  // State is only set inside promise callbacks, never synchronously in the effect body.
  const load = useCallback(
    () =>
      fetchUsage().then(
        (next) => {
          const t = Date.now();
          setData(next);
          setError(null);
          setFetchedAt(t);
          setNow(t);
          setLoading(false);
        },
        (err: unknown) => {
          const t = Date.now();
          setError(errorMessage(err));
          setFetchedAt(t);
          setNow(t);
          setLoading(false);
        },
      ),
    [],
  );

  useEffect(() => {
    void load();
    const refreshTimer = setInterval(() => {
      if (document.visibilityState === "visible") void load();
    }, REFRESH_MS);
    const clockTimer = setInterval(() => setNow(Date.now()), CLOCK_MS);
    const onVisible = () => {
      if (document.visibilityState === "visible") void load();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(refreshTimer);
      clearInterval(clockTimer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [load]);

  function onRefresh() {
    setRefreshing(true);
    void load().finally(() => setRefreshing(false));
  }

  const providers = useMemo(() => data?.providers ?? [], [data]);
  const counts = useMemo(() => countByStatus(providers), [providers]);
  const groups = useMemo(() => groupByCategory(providers), [providers]);

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold">API and free-tier usage</h1>
        {data?.note && <p className="rounded border border-slate-200 bg-white p-2 text-sm text-slate-700">{data.note}</p>}
      </div>

      <div className="flex flex-wrap items-center gap-3 rounded border border-slate-200 bg-white p-3">
        <ul className="flex flex-wrap gap-2 text-sm" aria-label="Provider status counts">
          {(["exhausted", "warn", "ok", "not_configured"] as UsageStatus[]).map((s) => (
            <li key={s} className={`rounded px-2 py-0.5 text-xs font-semibold ring-1 ${statusBadgeClass(s)}`}>
              {STATUS_LABEL[s]}: {counts[s]}
            </li>
          ))}
          {counts.unknown > 0 && (
            <li className={`rounded px-2 py-0.5 text-xs font-semibold ring-1 ${statusBadgeClass("unknown")}`}>
              {STATUS_LABEL.unknown}: {counts.unknown}
            </li>
          )}
        </ul>
        <div className="ml-auto flex items-center gap-3 text-xs text-slate-500">
          <span>
            {fetchedAt
              ? `updated ${new Date(fetchedAt).toLocaleTimeString()} (${relativeTime(fetchedAt, now) ?? "just now"})`
              : "not updated yet"}
          </span>
          <button
            type="button"
            onClick={onRefresh}
            disabled={refreshing}
            className="rounded border border-slate-300 px-3 py-1 text-sm text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            {refreshing ? "Refreshing…" : "Refresh"}
          </button>
        </div>
      </div>

      {error && <p className="text-sm text-amber-800">API offline or unreachable: {error}</p>}
      {loading && !data && <p className="text-sm text-slate-500">Loading usage…</p>}
      {!loading && data && providers.length === 0 && <p className="text-sm text-slate-500">No providers reported.</p>}

      {groups.map((g) => (
        <section key={g.category} className="space-y-3">
          <h2 className="text-lg font-semibold">{g.label}</h2>
          <div className="grid gap-3 md:grid-cols-2">
            {g.providers.map((p) => (
              <ProviderCard key={p.id} p={p} now={now} />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

function ProviderCard({ p, now }: { p: UsageProvider; now: number }) {
  const status = STATUS_ORDER.includes(p.status) ? p.status : "unknown";
  const showHintBox = status === "warn" || status === "exhausted";
  const facts = liveFacts(p.live);

  return (
    <article className="flex flex-col gap-3 rounded border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-base font-semibold">{p.name}</h3>
        <span className={`rounded px-2 py-0.5 text-xs font-semibold ring-1 ${statusBadgeClass(status)}`}>
          {STATUS_LABEL[status]}
        </span>
        {p.key_fingerprint && (
          <span className="font-mono text-xs text-slate-500">Key ····{p.key_fingerprint}</span>
        )}
      </div>

      {p.limits.length > 0 && (
        <div className="space-y-3">
          {p.limits.map((l, i) => (
            <LimitBar key={`${l.label}-${i}`} limit={l} now={now} />
          ))}
        </div>
      )}

      {facts.length > 0 && (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
          {facts.map((f) => (
            <div key={f.key} className="contents">
              <dt className="text-slate-500">{f.key}</dt>
              <dd className={f.isError ? "text-amber-800" : "text-slate-800"}>{f.value}</dd>
            </div>
          ))}
        </dl>
      )}

      {showHintBox ? (
        p.rotate_hint && (
          <p className="rounded border border-slate-200 bg-slate-50 p-2 text-xs text-slate-600">{p.rotate_hint}</p>
        )
      ) : (
        p.rotate_hint && (
          <details className="text-xs text-slate-500">
            <summary className="cursor-pointer">Rotation hint</summary>
            <p className="mt-1">{p.rotate_hint}</p>
          </details>
        )
      )}

      {(p.docs_url || p.console_url) && (
        <div className="flex flex-wrap gap-3 text-sm">
          {p.docs_url && (
            <a href={p.docs_url} target="_blank" rel="noopener noreferrer" className="text-blue-700 underline">
              Docs
            </a>
          )}
          {p.console_url && (
            <a href={p.console_url} target="_blank" rel="noopener noreferrer" className="text-blue-700 underline">
              Console
            </a>
          )}
        </div>
      )}
    </article>
  );
}

function LimitBar({ limit, now }: { limit: UsageLimit; now: number }) {
  const pct = limitPercent(limit);
  const reset = relativeTime(limit.reset_at, now);
  const shown = pct === null ? null : Math.round(pct);
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap justify-between gap-x-2 text-xs">
        <span className="font-medium text-slate-700">{limit.label}</span>
        <span className="text-slate-600">{formatLimitText(limit)}</span>
      </div>
      {pct === null ? (
        <p className="text-[11px] text-slate-500">no data yet</p>
      ) : (
        <div
          role="progressbar"
          aria-label={limit.label}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={shown ?? 0}
          aria-valuetext={`${shown}% used`}
          className="h-2 w-full overflow-hidden rounded bg-slate-200"
        >
          <div className={`h-full ${barColour(pct)}`} style={{ width: `${pct}%` }} />
        </div>
      )}
      {reset && <p className="text-[11px] text-slate-500">reset {reset}</p>}
    </div>
  );
}

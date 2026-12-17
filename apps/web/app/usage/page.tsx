"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import GuardDemo from "@/components/GuardDemo";
import { Empty, Notice, PageHead, Section, Spark, Stat } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { COST_NOTE, formatInr, formatUsd, getUsageCosts, type UsageCosts } from "@/lib/costs";
import { GUARD_EXPLAINER } from "@/lib/guard";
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
  // undefined = not loaded yet; null = the API sent no cost block (older API).
  const [costs, setCosts] = useState<UsageCosts | null | undefined>(undefined);
  const [costsError, setCostsError] = useState(false);

  // Costs are separate from the provider view: a failure here never hides the provider cards.
  const loadCosts = useCallback(
    () =>
      getUsageCosts().then(
        (c) => {
          setCosts(c);
          setCostsError(false);
        },
        () => setCostsError(true),
      ),
    [],
  );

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
    void loadCosts();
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
  }, [load, loadCosts]);

  function onRefresh() {
    setRefreshing(true);
    void Promise.all([load(), loadCosts()]).finally(() => setRefreshing(false));
  }

  const providers = useMemo(() => data?.providers ?? [], [data]);
  const counts = useMemo(() => countByStatus(providers), [providers]);
  const groups = useMemo(() => groupByCategory(providers), [providers]);

  const spendInr = costs ? formatInr(costs.cost_inr) : "–";
  const spendUsd = costs ? `${formatUsd(costs.cost_usd)} at list price, last 31 days` : "Last 31 days, at list price";
  const attention = counts.exhausted + counts.warn;

  // No daily cost series is sent, so the hero sparkline is the running total of cost by provider (largest first).
  const cumulativeSpend = (costs?.by_provider ?? [])
    .slice()
    .sort((a, b) => b.cost_usd - a.cost_usd)
    .reduce<number[]>((acc, p) => [...acc, (acc.at(-1) ?? 0) + (Number(p.cost_usd) || 0)], []);

  return (
    <div className="space-y-6">
      <PageHead
        eyebrow="Usage"
        title="What the agents cost"
        lede="API and free-tier usage, refreshed every minute."
        actions={
          <div className="flex flex-wrap items-center gap-3">
            <span className="kv-label">
              {fetchedAt
                ? `updated ${new Date(fetchedAt).toLocaleTimeString()} (${relativeTime(fetchedAt, now) ?? "just now"})`
                : "not updated yet"}
            </span>
            <button type="button" onClick={onRefresh} disabled={refreshing} className="kv-btn kv-btn-ghost kv-btn-sm">
              {refreshing ? "Refreshing…" : "Refresh"}
            </button>
          </div>
        }
      />

      {data?.note && <Notice tone="info">{data.note}</Notice>}

      <div className="grid grid-cols-2 gap-3.5 md:grid-cols-4">
        <Stat
          tone="ink"
          className="col-span-2 md:col-span-2 md:row-span-2 md:min-h-[260px]"
          label="Spend, last 31 days"
          value={spendInr}
          note={spendUsd}
        >
          <Spark values={cumulativeSpend} height={120} />
        </Stat>
        <Stat label="Providers" value={providers.length} note={`${groups.length} ${groups.length === 1 ? "category" : "categories"}`} />
        <Stat
          label="Needs attention"
          value={attention}
          note={`${counts.exhausted} exhausted, ${counts.warn} warning`}
          tone={attention > 0 ? "signal" : "light"}
        />
        <Stat label="Personal details masked" value={costs?.pii_redactions ?? 0} note="Before AI calls" />
        <article className="kv-card flex flex-col justify-between gap-3">
          <p className="kv-label">Status</p>
          <ul className="flex flex-wrap gap-1.5 text-sm" aria-label="Provider status counts">
            {(["exhausted", "warn", "ok", "not_configured"] as UsageStatus[]).map((s) => (
              <li
                key={s}
                className={`inline-flex h-6 items-center rounded-full px-2.5 font-mono text-[10px] uppercase tracking-[0.08em] ring-1 ring-inset ${statusBadgeClass(s)}`}
              >
                {STATUS_LABEL[s]}: {counts[s]}
              </li>
            ))}
            {counts.unknown > 0 && (
              <li
                className={`inline-flex h-6 items-center rounded-full px-2.5 font-mono text-[10px] uppercase tracking-[0.08em] ring-1 ring-inset ${statusBadgeClass("unknown")}`}
              >
                {STATUS_LABEL.unknown}: {counts.unknown}
              </li>
            )}
          </ul>
        </article>
      </div>

      {error && <Notice>API offline or unreachable: {error}</Notice>}
      {loading && !data && <p className="text-[13px] text-mute">Loading usage…</p>}
      {!loading && data && providers.length === 0 && <Empty>No providers reported.</Empty>}

      {groups.map((g) => (
        <Section key={g.category} title={g.label} label={`${g.providers.length} ${g.providers.length === 1 ? "provider" : "providers"}`}>
          <div className="grid gap-3.5 md:grid-cols-2 xl:grid-cols-3">
            {g.providers.map((p) => (
              <ProviderCard key={p.id} p={p} now={now} />
            ))}
          </div>
        </Section>
      ))}

      <Section title="Model costs" label="Last 31 days">
        <div className="kv-card space-y-4">
          <p className="text-[13px] leading-relaxed text-mute">{COST_NOTE}</p>
          <CostSummary costs={costs} failed={costsError} />
        </div>
      </Section>

      <Section title="Privacy guard" label="Personal details">
        <p className="text-[13px] leading-relaxed text-mute">{GUARD_EXPLAINER}</p>
        <GuardDemo />
      </Section>
    </div>
  );
}

function CostSummary({ costs, failed }: { costs: UsageCosts | null | undefined; failed: boolean }) {
  if (costs === undefined) {
    return (
      <p className="text-[13px] text-mute">{failed ? "Cost figures could not be loaded right now." : "Loading costs..."}</p>
    );
  }
  if (costs === null) {
    return <p className="text-[13px] text-mute">Cost figures are not available from this version of the API yet.</p>;
  }

  const rate = typeof costs.usd_inr_rate === "number" ? costs.usd_inr_rate : 85;
  const providers = costs.by_provider ?? [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-6">
        <div>
          <p className="kv-label">Total (list price)</p>
          <p className="kv-h2 mt-1">
            {formatInr(costs.cost_inr)} <span className="kv-serif text-mute">({formatUsd(costs.cost_usd)})</span>
          </p>
        </div>
        <div>
          <p className="kv-label">Personal details masked</p>
          <p className="kv-h2 mt-1">{costs.pii_redactions ?? 0}</p>
        </div>
      </div>

      {providers.length === 0 ? (
        <p className="text-[13px] text-mute">No AI calls in this period.</p>
      ) : (
        <div className="kv-inset overflow-x-auto p-2">
          <table className="kv-table">
            <thead>
              <tr>
                <th>Provider</th>
                <th className="text-right">Requests</th>
                <th className="text-right">Cost (USD)</th>
                <th className="text-right">Cost (INR)</th>
              </tr>
            </thead>
            <tbody>
              {providers.map((p) => (
                <tr key={p.provider}>
                  <td>{p.provider}</td>
                  <td className="text-right tabular-nums">{p.requests}</td>
                  <td className="text-right tabular-nums">{formatUsd(p.cost_usd)}</td>
                  <td className="text-right tabular-nums">{formatInr(p.cost_usd * rate)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function ProviderCard({ p, now }: { p: UsageProvider; now: number }) {
  const status = STATUS_ORDER.includes(p.status) ? p.status : "unknown";
  const showHintBox = status === "warn" || status === "exhausted";
  const facts = liveFacts(p.live);
  // The rotate hint is shown up front when the key needs attention; otherwise it sits in the collapsed details.
  const hintInDetails = !showHintBox && Boolean(p.rotate_hint);
  const hasDetails = facts.length > 0 || hintInDetails || Boolean(p.docs_url || p.console_url);

  return (
    <article className="kv-card flex flex-col gap-3.5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 space-y-1.5">
          <h3 className="kv-h3 break-words">{p.name}</h3>
          {p.key_fingerprint && <p className="break-all font-mono text-[11px] text-mute">Key ····{p.key_fingerprint}</p>}
        </div>
        <span
          className={`inline-flex h-6 flex-none items-center rounded-full px-2.5 font-mono text-[10px] uppercase tracking-[0.08em] ring-1 ring-inset ${statusBadgeClass(status)}`}
        >
          {STATUS_LABEL[status]}
        </span>
      </div>

      {p.limits.length > 0 && (
        <div className="space-y-3">
          {p.limits.map((l, i) => (
            <LimitBar key={`${l.label}-${i}`} limit={l} now={now} />
          ))}
        </div>
      )}

      {showHintBox && p.rotate_hint && <p className="kv-inset p-3 text-xs leading-relaxed text-mute">{p.rotate_hint}</p>}

      {hasDetails && (
        <details className="text-xs text-mute">
          <summary className="kv-label cursor-pointer select-none">Details</summary>
          <div className="mt-3 space-y-3">
            {facts.length > 0 && (
              <dl className="grid grid-cols-[auto_1fr] items-baseline gap-x-4 gap-y-1.5 text-xs">
                {facts.map((f) => (
                  <div key={f.key} className="contents">
                    <dt className="kv-label">{f.key}</dt>
                    <dd className={f.isError ? "w-fit rounded bg-gold/30 px-1.5 py-0.5 text-ink" : "break-all text-ink"}>
                      {f.value}
                    </dd>
                  </div>
                ))}
              </dl>
            )}

            {hintInDetails && (
              <div>
                <p className="kv-label">Rotation hint</p>
                <p className="mt-1.5 leading-relaxed">{p.rotate_hint}</p>
              </div>
            )}

            {(p.docs_url || p.console_url) && (
              <div className="flex flex-wrap gap-4 text-sm">
                {p.docs_url && (
                  <a href={p.docs_url} target="_blank" rel="noopener noreferrer" className="kv-link">
                    Docs
                  </a>
                )}
                {p.console_url && (
                  <a href={p.console_url} target="_blank" rel="noopener noreferrer" className="kv-link">
                    Console
                  </a>
                )}
              </div>
            )}
          </div>
        </details>
      )}
    </article>
  );
}

function LimitBar({ limit, now }: { limit: UsageLimit; now: number }) {
  const pct = limitPercent(limit);
  const reset = relativeTime(limit.reset_at, now);
  const shown = pct === null ? null : Math.round(pct);
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap justify-between gap-x-3 gap-y-0.5 text-xs">
        <span className="font-medium text-ink">{limit.label}</span>
        <span className="font-mono text-[11px] text-mute">{formatLimitText(limit)}</span>
      </div>
      {pct === null ? (
        <p className="text-[11px] text-mute">no data yet</p>
      ) : (
        <div
          role="progressbar"
          aria-label={limit.label}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={shown ?? 0}
          aria-valuetext={`${shown}% used`}
          className="h-1.5 w-full overflow-hidden rounded-full bg-ink/10"
        >
          <div className={`h-full rounded-full ${barColour(pct)}`} style={{ width: `${pct}%` }} />
        </div>
      )}
      {reset && <p className="font-mono text-[10px] uppercase tracking-[0.08em] text-mute">reset {reset}</p>}
    </div>
  );
}

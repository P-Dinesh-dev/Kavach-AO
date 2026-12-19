"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import GuardDemo from "@/components/GuardDemo";
import { Empty, Notice, PageHead, Section, Spark, Stat } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatInr, formatUsd, getUsageCosts, type UsageCosts } from "@/lib/costs";
import {
  STATUS_ORDER,
  barColour,
  countByStatus,
  fetchUsage,
  groupByCategory,
  liveFacts,
  limitPercent,
  statusBadgeClass,
  type CategoryGroup,
  type LiveTag,
  type UsageLimit,
  type UsageProvider,
  type UsageResponse,
  type UsageStatus,
} from "@/lib/usage";
import { LANG_TAGS, useLang, useT, type Lang, type MessageKey, type TFunction } from "@/lib/i18n";

const REFRESH_MS = 60_000;
const CLOCK_MS = 30_000;

const STATUS_KEYS: Record<UsageStatus, MessageKey> = {
  exhausted: "usage.status.exhausted",
  warn: "usage.status.warn",
  ok: "usage.status.ok",
  unknown: "usage.status.unknown",
  not_configured: "usage.status.notConfigured",
};

const CATEGORY_KEYS: Record<string, MessageKey> = {
  llm: "usage.cat.llm",
  search: "usage.cat.search",
  database: "usage.cat.database",
  tracing: "usage.cat.tracing",
  hosting: "usage.cat.hosting",
  cloud: "usage.cat.cloud",
};

// Units and periods come from the API (config/free_tiers.json and the usage service). The common ones are translated here;
// anything else is shown as the API sent it.
const PERIOD_KEYS: Partial<Record<string, MessageKey>> = {
  day: "usageExtra.period.day",
  month: "usageExtra.period.month",
};

const UNIT_KEYS: Partial<Record<string, MessageKey>> = {
  requests: "usageExtra.unit.requests",
  tokens: "usageExtra.unit.tokens",
  searches: "usageExtra.unit.searches",
  units: "usageExtra.unit.units",
};

const LIVE_TAG_KEYS: Record<LiveTag, MessageKey> = {
  yes: "usageExtra.yes",
  no: "usageExtra.no",
  null: "usageExtra.nullValue",
};

function periodWord(t: TFunction, period: string): string {
  const key = PERIOD_KEYS[period];
  return key ? t(key) : period;
}

function unitWord(t: TFunction, unit: string): string {
  const key = UNIT_KEYS[unit];
  return key ? t(key) : unit;
}

/** Heading of a provider group: a known category is translated; "other" is translated; anything else is the API's name. */
function categoryTitle(t: TFunction, group: CategoryGroup): string {
  const key = CATEGORY_KEYS[group.category] ?? (group.category === "other" ? "usageExtra.category.other" : undefined);
  return key ? t(key) : group.label;
}

/** "just now", "in 3h", "2d ago" in the current language; null for a missing or unparseable time. */
function relTime(t: TFunction, when: string | number | null | undefined, now: number): string | null {
  if (when == null) return null;
  const ms = typeof when === "number" ? when : Date.parse(when);
  if (!Number.isFinite(ms)) return null;
  const diff = ms - now;
  const abs = Math.abs(diff);
  if (abs < 60_000) return t("usage.justNow");
  const mins = Math.floor(abs / 60_000);
  const hours = Math.floor(abs / 3_600_000);
  const days = Math.floor(abs / 86_400_000);
  const text = days >= 1 ? t("usage.unit.days", { count: days }) : hours >= 1 ? t("usage.unit.hours", { count: hours }) : t("usage.unit.minutes", { count: mins });
  return diff > 0 ? t("usage.in", { text }) : t("usage.ago", { text });
}

/** The used / limit line of a quota, in the current language's number format. */
function limitText(t: TFunction, lang: Lang, l: UsageLimit): string {
  const n = (v: number) => v.toLocaleString(LANG_TAGS[lang]);
  const per = l.period && l.period !== "once" ? t("usage.per", { period: periodWord(t, l.period) }) : "";
  const unit = unitWord(t, l.unit);
  if (l.used == null && l.limit == null) return t("usage.noData");
  if (l.used != null && l.limit != null) return t("usage.limitBoth", { used: n(l.used), limit: n(l.limit), unit, per }).trim();
  if (l.used != null) return t("usage.limitUsed", { used: n(l.used), unit, per }).trim();
  return t("usage.limitOnly", { limit: n(l.limit ?? 0), unit, per }).trim();
}

export default function UsagePage() {
  const t = useT();
  const [lang] = useLang();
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
  const spendUsd = costs ? t("usage.spendUsd", { usd: formatUsd(costs.cost_usd) }) : t("usage.spendNone");
  const attention = counts.exhausted + counts.warn;

  // No daily cost series is sent, so the hero sparkline is the running total of cost by provider (largest first).
  const cumulativeSpend = (costs?.by_provider ?? [])
    .slice()
    .sort((a, b) => b.cost_usd - a.cost_usd)
    .reduce<number[]>((acc, p) => [...acc, (acc.at(-1) ?? 0) + (Number(p.cost_usd) || 0)], []);

  const statusPills: UsageStatus[] = ["exhausted", "warn", "ok", "not_configured"];

  return (
    <div className="min-w-0 space-y-6">
      <PageHead
        eyebrow={t("usage.eyebrow")}
        title={t("usage.title")}
        lede={t("usage.lede")}
        actions={
          <div className="flex flex-wrap items-center gap-3">
            <span className="kv-label break-words">
              {fetchedAt
                ? t("usage.updated", {
                    time: new Date(fetchedAt).toLocaleTimeString(LANG_TAGS[lang]),
                    relative: relTime(t, fetchedAt, now) ?? t("usage.justNow"),
                  })
                : t("usage.notUpdated")}
            </span>
            <button type="button" onClick={onRefresh} disabled={refreshing} className="kv-btn kv-btn-ghost kv-btn-sm">
              {refreshing ? t("usage.refreshing") : t("usage.refresh")}
            </button>
          </div>
        }
      />

      {data?.note && <Notice tone="info">{data.note}</Notice>}

      <div className="grid grid-cols-2 gap-3.5 md:grid-cols-4">
        <Stat tone="ink" className="col-span-2 md:col-span-2 md:row-span-2 md:min-h-[260px]" label={t("usage.spendLabel")} value={spendInr} note={spendUsd}>
          <Spark values={cumulativeSpend} height={120} />
        </Stat>
        <Stat
          label={t("usage.providers")}
          value={providers.length}
          note={groups.length === 1 ? t("usage.categoriesOne") : t("usage.categoriesMany", { count: groups.length })}
        />
        <Stat
          label={t("usage.attention")}
          value={attention}
          note={t("usage.attentionNote", { exhausted: counts.exhausted, warn: counts.warn })}
          tone={attention > 0 ? "signal" : "light"}
        />
        <Stat label={t("usage.masked")} value={costs?.pii_redactions ?? 0} note={t("usage.maskedNote")} />
        <article className="kv-card flex min-w-0 flex-col justify-between gap-3">
          <p className="kv-label">{t("usage.statusLabel")}</p>
          <ul className="flex flex-wrap gap-1.5 text-sm" aria-label={t("usage.statusAria")}>
            {statusPills.map((s) => (
              <li
                key={s}
                className={`inline-flex h-6 max-w-full items-center rounded-full px-2.5 font-mono text-[10px] uppercase tracking-[0.08em] ring-1 ring-inset ${statusBadgeClass(s)}`}
              >
                {t("usage.statusCount", { label: t(STATUS_KEYS[s]), count: counts[s] })}
              </li>
            ))}
            {counts.unknown > 0 && (
              <li
                className={`inline-flex h-6 max-w-full items-center rounded-full px-2.5 font-mono text-[10px] uppercase tracking-[0.08em] ring-1 ring-inset ${statusBadgeClass("unknown")}`}
              >
                {t("usage.statusCount", { label: t(STATUS_KEYS.unknown), count: counts.unknown })}
              </li>
            )}
          </ul>
        </article>
      </div>

      {error && <Notice>{t("common.apiOffline", { error })}</Notice>}
      {loading && !data && <p className="text-[13px] text-mute">{t("usage.loading")}</p>}
      {!loading && data && providers.length === 0 && <Empty>{t("usage.noProviders")}</Empty>}

      {groups.map((g) => (
        <Section
          key={g.category}
          title={categoryTitle(t, g)}
          label={g.providers.length === 1 ? t("usage.providersOne") : t("usage.providersMany", { count: g.providers.length })}
        >
          <div className="grid gap-3.5 md:grid-cols-2 xl:grid-cols-3">
            {g.providers.map((p) => (
              <ProviderCard key={p.id} p={p} now={now} />
            ))}
          </div>
        </Section>
      ))}

      <Section title={t("usage.costsTitle")} label={t("usage.costsLabel")}>
        <div className="kv-card min-w-0 space-y-4">
          <p className="text-[13px] leading-relaxed text-mute">{t("costCard.note")}</p>
          <CostSummary costs={costs} failed={costsError} />
        </div>
      </Section>

      <Section title={t("usage.guardTitle")} label={t("usage.guardLabel")}>
        <p className="text-[13px] leading-relaxed text-mute">{t("usage.guardExplainer")}</p>
        <GuardDemo />
      </Section>
    </div>
  );
}

function CostSummary({ costs, failed }: { costs: UsageCosts | null | undefined; failed: boolean }) {
  const t = useT();
  const [lang] = useLang();
  if (costs === undefined) {
    return <p className="text-[13px] text-mute">{failed ? t("usage.costsFailed") : t("usage.costsLoading")}</p>;
  }
  if (costs === null) {
    return <p className="text-[13px] text-mute">{t("usage.costsOld")}</p>;
  }

  const rate = typeof costs.usd_inr_rate === "number" ? costs.usd_inr_rate : 85;
  const providers = costs.by_provider ?? [];

  return (
    <div className="min-w-0 space-y-4">
      <div className="flex flex-wrap gap-6">
        <div>
          <p className="kv-label">{t("usage.totalList")}</p>
          <p className="kv-h2 mt-1">
            {formatInr(costs.cost_inr)} <span className="kv-serif text-mute">({formatUsd(costs.cost_usd)})</span>
          </p>
        </div>
        <div>
          <p className="kv-label">{t("usage.maskedLabel")}</p>
          <p className="kv-h2 mt-1">{costs.pii_redactions ?? 0}</p>
        </div>
      </div>

      {providers.length === 0 ? (
        <p className="text-[13px] text-mute">{t("usage.noCalls")}</p>
      ) : (
        <div className="kv-inset overflow-x-auto p-2">
          <table className="kv-table">
            <thead>
              <tr>
                <th>{t("costCard.th.provider")}</th>
                <th className="text-right">{t("usage.requests")}</th>
                <th className="text-right">{t("usage.costUsd")}</th>
                <th className="text-right">{t("usage.costInr")}</th>
              </tr>
            </thead>
            <tbody>
              {providers.map((p) => (
                <tr key={p.provider}>
                  <td className="break-words">{p.provider}</td>
                  <td className="text-right tabular-nums">{p.requests.toLocaleString(LANG_TAGS[lang])}</td>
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
  const t = useT();
  const status = STATUS_ORDER.includes(p.status) ? p.status : "unknown";
  const showHintBox = status === "warn" || status === "exhausted";
  const facts = liveFacts(p.live);
  // The rotate hint is shown up front when the key needs attention; otherwise it sits in the collapsed details.
  const hintInDetails = !showHintBox && Boolean(p.rotate_hint);
  const hasDetails = facts.length > 0 || hintInDetails || Boolean(p.docs_url || p.console_url);

  return (
    <article className="kv-card flex min-w-0 flex-col gap-3.5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 space-y-1.5">
          <h3 className="kv-h3 break-words">{p.name}</h3>
          {p.key_fingerprint && <p className="break-all font-mono text-[11px] text-mute">{t("usage.key", { fingerprint: p.key_fingerprint })}</p>}
        </div>
        <span
          className={`inline-flex h-6 flex-none items-center rounded-full px-2.5 font-mono text-[10px] uppercase tracking-[0.08em] ring-1 ring-inset ${statusBadgeClass(status)}`}
        >
          {t(STATUS_KEYS[status])}
        </span>
      </div>

      {p.limits.length > 0 && (
        <div className="space-y-3">
          {p.limits.map((l, i) => (
            <LimitBar key={`${l.label}-${i}`} limit={l} now={now} />
          ))}
        </div>
      )}

      {showHintBox && p.rotate_hint && <p className="kv-inset break-words p-3 text-xs leading-relaxed text-mute">{p.rotate_hint}</p>}

      {hasDetails && (
        <details className="text-xs text-mute">
          <summary className="kv-label cursor-pointer select-none">{t("usage.details")}</summary>
          <div className="mt-3 min-w-0 space-y-3">
            {facts.length > 0 && (
              <dl className="grid grid-cols-[auto_1fr] items-baseline gap-x-4 gap-y-1.5 text-xs">
                {facts.map((f) => (
                  <div key={f.key} className="contents">
                    <dt className="kv-label">{f.key}</dt>
                    <dd className={f.isError ? "w-fit rounded bg-gold/30 px-1.5 py-0.5 text-ink" : "break-all text-ink"}>
                      {f.tag ? t(LIVE_TAG_KEYS[f.tag]) : f.value}
                    </dd>
                  </div>
                ))}
              </dl>
            )}

            {hintInDetails && (
              <div>
                <p className="kv-label">{t("usage.rotationHint")}</p>
                <p className="mt-1.5 break-words leading-relaxed">{p.rotate_hint}</p>
              </div>
            )}

            {(p.docs_url || p.console_url) && (
              <div className="flex flex-wrap gap-4 text-sm">
                {p.docs_url && (
                  <a href={p.docs_url} target="_blank" rel="noopener noreferrer" className="kv-link">
                    {t("usage.docs")}
                  </a>
                )}
                {p.console_url && (
                  <a href={p.console_url} target="_blank" rel="noopener noreferrer" className="kv-link">
                    {t("usage.console")}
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
  const t = useT();
  const [lang] = useLang();
  const pct = limitPercent(limit);
  const reset = relTime(t, limit.reset_at, now);
  const shown = pct === null ? null : Math.round(pct);
  return (
    <div className="min-w-0 space-y-1.5">
      <div className="flex flex-wrap justify-between gap-x-3 gap-y-0.5 text-xs">
        <span className="min-w-0 break-words font-medium text-ink">{limit.label}</span>
        <span className="min-w-0 break-words font-mono text-[11px] text-mute">{limitText(t, lang, limit)}</span>
      </div>
      {pct === null ? (
        <p className="text-[11px] text-mute">{t("usage.noData")}</p>
      ) : (
        <div
          role="progressbar"
          aria-label={limit.label}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={shown ?? 0}
          aria-valuetext={t("usage.usedText", { percent: shown ?? 0 })}
          className="h-1.5 w-full overflow-hidden rounded-full bg-ink/10"
        >
          <div className={`h-full rounded-full ${barColour(pct)}`} style={{ width: `${pct}%` }} />
        </div>
      )}
      {reset && <p className="font-mono text-[10px] uppercase tracking-[0.08em] text-mute">{t("usage.reset", { time: reset })}</p>}
    </div>
  );
}

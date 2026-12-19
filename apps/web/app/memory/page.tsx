"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Dist, Empty, Notice, PageHead, Row, Section, Spark, Stat, initials } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTimeIn, useLang, useT, type MessageKey, type TFunction } from "@/lib/i18n";
import { getMemoryStats, searchMemory, type MemoryItem, type MemoryStats } from "@/lib/memory";

// Names for the memory kinds (the three the API uses today); anything else is shown as it came.
const KIND_KEYS: Record<string, MessageKey> = {
  spam_page: "memory.kind.spamPage",
  site_history: "memory.kind.siteHistory",
  note: "memory.kind.note",
};

function kindName(t: TFunction, kind: string): string {
  const key = KIND_KEYS[kind];
  return key ? t(key) : t("memoryExtra.kindOther", { kind: kind.replace(/_/g, " ") });
}

type Loaded = { q: string; items: MemoryItem[] } | { q: string; error: string };

// Memories per site, largest first. Counted from the memories currently listed.
function countBySite(items: MemoryItem[]): number[] {
  const counts = new Map<string, number>();
  for (const m of items) counts.set(m.subject, (counts.get(m.subject) ?? 0) + 1);
  return [...counts.values()].sort((a, b) => b - a);
}

export default function MemoryPage() {
  const t = useT();
  const [lang] = useLang();
  const [stats, setStats] = useState<MemoryStats | null>(null);
  const [statsError, setStatsError] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  // The query the results are for. Empty means "most recent".
  const [applied, setApplied] = useState("");
  const [loaded, setLoaded] = useState<Loaded | null>(null);

  useEffect(() => {
    let alive = true;
    getMemoryStats().then(
      (s) => {
        if (alive) setStats(s);
      },
      (err: unknown) => {
        if (alive) setStatsError(errorMessage(err));
      },
    );
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    let alive = true;
    const q = applied;
    searchMemory(q).then(
      (items) => {
        if (alive) setLoaded({ q, items });
      },
      (err: unknown) => {
        if (alive) setLoaded({ q, error: errorMessage(err) });
      },
    );
    return () => {
      alive = false;
    };
  }, [applied]);

  const current = loaded && loaded.q === applied ? loaded : null;

  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setApplied(draft.trim());
  }

  const kinds = stats ? Object.entries(stats.by_kind).sort((a, b) => b[1] - a[1]) : [];
  const listed = current && !("error" in current) ? current.items : [];
  const siteCounts = countBySite(listed);

  return (
    <div className="space-y-6">
      <PageHead eyebrow={t("memory.eyebrow")} title={t("memory.title")} lede={t("memory.explainer")} />

      {statsError && <Notice>{t("common.apiOffline", { error: statsError })}</Notice>}

      <div className="grid grid-cols-2 gap-3.5 md:grid-cols-3">
        <Stat
          tone="ink"
          className="col-span-2 md:col-span-2 md:row-span-2 md:min-h-[300px]"
          label={t("memory.total")}
          value={stats?.total ?? "–"}
          note={siteCounts.length > 0 ? t("memory.perSite") : undefined}
        >
          <Spark values={siteCounts} height={130} />
        </Stat>
        <Stat label={t("memory.sites")} value={stats?.subjects ?? "–"} className="col-span-2 md:col-span-1" />
        <article className="kv-card col-span-2 flex flex-col gap-3 md:col-span-1">
          <div className="flex items-end justify-between gap-3">
            <p className="kv-label">{t("memory.kinds")}</p>
            <p className="kv-kpi">{stats ? kinds.length : "–"}</p>
          </div>
          {kinds.length === 0 ? (
            <p className="text-[12.5px] text-mute">{t("memory.none")}</p>
          ) : (
            <Dist rows={kinds.map(([kind, n]) => ({ label: kindName(t, kind), value: n, tone: "ink" as const }))} />
          )}
        </article>
      </div>

      <form onSubmit={onSubmit} className="kv-card flex flex-wrap items-center gap-2">
        <label htmlFor="memory-query" className="sr-only">
          {t("memory.searchLabel")}
        </label>
        <input
          id="memory-query"
          type="search"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder={t("memory.placeholder")}
          className="kv-input min-w-0 flex-1"
        />
        <button type="submit" className="kv-btn">
          {t("memory.search")}
        </button>
        {applied && (
          <button
            type="button"
            onClick={() => {
              setDraft("");
              setApplied("");
            }}
            className="kv-btn kv-btn-ghost"
          >
            {t("memory.showRecent")}
          </button>
        )}
      </form>

      <Section label={t("memory.recall")} title={applied ? t("memory.similarTo", { query: applied }) : t("memory.recent")}>
        {current === null && <p className="text-[13px] text-mute">{t("memory.loading")}</p>}
        {current && "error" in current && <Notice>{t("common.apiOffline", { error: current.error })}</Notice>}
        {current && !("error" in current) && current.items.length === 0 && (
          <Empty>{applied ? t("memory.nothingSimilar") : t("memory.nothing")}</Empty>
        )}
        {current && !("error" in current) && current.items.length > 0 && (
          <ul className="grid grid-cols-1 gap-3.5 lg:grid-cols-2">
            {current.items.map((m, i) => {
              const sim = typeof m.score === "number" && Number.isFinite(m.score) ? t("memory.similar", { percent: Math.round(m.score * 100) }) : null;
              return (
                <li key={m.id} className="flex flex-col gap-2">
                  <Row
                    avatar={initials(m.subject)}
                    title={m.subject}
                    selected={i === 0}
                    figure={sim ?? undefined}
                    meta={
                      <span className="block whitespace-normal break-words">
                        {t("memory.meta", {
                          kind: kindName(t, m.kind),
                          date: formatDateTimeIn(m.last_seen, lang),
                          seen: m.hits === 1 ? t("memory.seenOne") : t("memory.seenMany", { count: m.hits }),
                        })}
                      </span>
                    }
                  />
                  <p className="break-words px-3 text-[13px] leading-relaxed text-mute">{m.content}</p>
                </li>
              );
            })}
          </ul>
        )}
      </Section>
    </div>
  );
}

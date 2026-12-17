"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Dist, Empty, Notice, PageHead, Row, Section, Spark, Stat, initials } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import {
  MEMORY_EXPLAINER,
  getMemoryStats,
  kindLabel,
  searchMemory,
  similarityText,
  type MemoryItem,
  type MemoryStats,
} from "@/lib/memory";

type Loaded = { q: string; items: MemoryItem[] } | { q: string; error: string };

// Memories per site, largest first. Counted from the memories currently listed.
function countBySite(items: MemoryItem[]): number[] {
  const counts = new Map<string, number>();
  for (const m of items) counts.set(m.subject, (counts.get(m.subject) ?? 0) + 1);
  return [...counts.values()].sort((a, b) => b - a);
}

export default function MemoryPage() {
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
      <PageHead eyebrow="Memory" title="What the agents remember" lede={MEMORY_EXPLAINER} />

      {statsError && <Notice>API offline or unreachable: {statsError}</Notice>}

      <div className="grid grid-cols-2 gap-3.5 md:grid-cols-3">
        <Stat
          tone="ink"
          className="col-span-2 md:col-span-2 md:row-span-2 md:min-h-[300px]"
          label="Total memories"
          value={stats?.total ?? "–"}
          note={siteCounts.length > 0 ? "Memories per site in the list below, largest first" : undefined}
        >
          <Spark values={siteCounts} height={130} />
        </Stat>
        <Stat label="Sites" value={stats?.subjects ?? "–"} className="col-span-2 md:col-span-1" />
        <article className="kv-card col-span-2 flex flex-col gap-3 md:col-span-1">
          <div className="flex items-end justify-between gap-3">
            <p className="kv-label">Kinds</p>
            <p className="kv-kpi">{stats ? kinds.length : "–"}</p>
          </div>
          {kinds.length === 0 ? (
            <p className="text-[12.5px] text-mute">None yet</p>
          ) : (
            <Dist rows={kinds.map(([kind, n]) => ({ label: kindLabel(kind), value: n, tone: "ink" as const }))} />
          )}
        </article>
      </div>

      <form onSubmit={onSubmit} className="kv-card flex flex-wrap items-center gap-2">
        <label htmlFor="memory-query" className="sr-only">
          Search memory
        </label>
        <input
          id="memory-query"
          type="search"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Describe a page or a site, for example a gambling redirect"
          className="kv-input min-w-0 flex-1"
        />
        <button type="submit" className="kv-btn">
          Search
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
            Show most recent
          </button>
        )}
      </form>

      <Section label="Recall" title={applied ? `Most similar to "${applied}"` : "Most recent"}>
        {current === null && <p className="text-[13px] text-mute">Loading...</p>}
        {current && "error" in current && <Notice>API offline or unreachable: {current.error}</Notice>}
        {current && !("error" in current) && current.items.length === 0 && (
          <Empty>{applied ? "Nothing similar has been remembered yet." : "Nothing has been remembered yet."}</Empty>
        )}
        {current && !("error" in current) && current.items.length > 0 && (
          <ul className="grid gap-3.5 lg:grid-cols-2">
            {current.items.map((m, i) => {
              const sim = similarityText(m.score);
              return (
                <li key={m.id} className="flex flex-col gap-2">
                  <Row
                    avatar={initials(m.subject)}
                    title={m.subject}
                    selected={i === 0}
                    figure={sim ?? undefined}
                    meta={
                      <span className="block whitespace-normal break-words">
                        {`${kindLabel(m.kind)} · last seen ${formatDateTime(m.last_seen)} · seen ${m.hits} ${m.hits === 1 ? "time" : "times"}`}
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

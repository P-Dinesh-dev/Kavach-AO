"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Empty, Notice, PageHead, Section, Stat } from "@/components/v1/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/v1/format";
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

  return (
    <div className="space-y-8">
      <PageHead eyebrow="Memory" title="What the agents remember" lede={MEMORY_EXPLAINER} />

      {statsError && <Notice>API offline or unreachable: {statsError}</Notice>}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        <Stat label="Total memories" value={stats?.total ?? "–"} tone="ink" />
        <Stat label="Sites" value={stats?.subjects ?? "–"} />
        <Stat
          label="Kinds"
          value={stats ? kinds.length : "–"}
          note={kinds.length === 0 ? "None yet" : kinds.map(([kind, n]) => `${kindLabel(kind)} ${n}`).join(" · ")}
        />
      </div>

      <form onSubmit={onSubmit} className="flex flex-wrap items-center gap-2">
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
        {current === null && <p className="text-sm text-mute">Loading...</p>}
        {current && "error" in current && <Notice>API offline or unreachable: {current.error}</Notice>}
        {current && !("error" in current) && current.items.length === 0 && (
          <Empty>{applied ? "Nothing similar has been remembered yet." : "Nothing has been remembered yet."}</Empty>
        )}
        {current && !("error" in current) && current.items.length > 0 && (
          <ul className="grid gap-3 md:grid-cols-2">
            {current.items.map((m) => {
              const sim = similarityText(m.score);
              return (
                <li key={m.id} className="kv-card flex flex-col gap-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 space-y-1">
                      <p className="kv-label">
                        {kindLabel(m.kind)} · last seen {formatDateTime(m.last_seen)}
                      </p>
                      <p className="break-all font-mono text-xs text-ink">{m.subject}</p>
                    </div>
                    {sim && <span className="kv-chip shrink-0">{sim}</span>}
                  </div>
                  <p className="break-words text-[15px] leading-relaxed text-ink">{m.content}</p>
                  <p className="kv-label mt-auto">
                    seen {m.hits} {m.hits === 1 ? "time" : "times"}
                  </p>
                </li>
              );
            })}
          </ul>
        )}
      </Section>
    </div>
  );
}

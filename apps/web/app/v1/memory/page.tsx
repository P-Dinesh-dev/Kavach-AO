"use client";

import { useEffect, useState, type FormEvent } from "react";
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
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold">Memory</h1>
        <p className="text-sm text-slate-700">{MEMORY_EXPLAINER}</p>
      </div>

      <section className="space-y-2 rounded border border-slate-200 bg-white p-4 text-sm">
        <h2 className="text-base font-semibold">What is remembered</h2>
        {statsError && <p className="text-amber-800">API offline or unreachable: {statsError}</p>}
        {!statsError && stats === null && <p className="text-slate-500">Loading...</p>}
        {stats && (
          <div className="flex flex-wrap gap-6">
            <div>
              <p className="text-xs text-slate-500">Total memories</p>
              <p className="text-xl font-semibold">{stats.total}</p>
            </div>
            <div>
              <p className="text-xs text-slate-500">Sites</p>
              <p className="text-xl font-semibold">{stats.subjects}</p>
            </div>
            <div>
              <p className="text-xs text-slate-500">By kind</p>
              {kinds.length === 0 ? (
                <p className="text-slate-600">None yet</p>
              ) : (
                <ul className="text-slate-800">
                  {kinds.map(([kind, n]) => (
                    <li key={kind}>
                      {kindLabel(kind)}: {n}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}
      </section>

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
          className="min-w-0 flex-1 rounded border border-slate-300 px-3 py-1.5 text-sm text-slate-800"
        />
        <button
          type="submit"
          className="rounded border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
        >
          Search
        </button>
        {applied && (
          <button
            type="button"
            onClick={() => {
              setDraft("");
              setApplied("");
            }}
            className="rounded px-3 py-1.5 text-sm text-blue-700 underline"
          >
            Show most recent
          </button>
        )}
      </form>

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">
          {applied ? `Most similar to "${applied}"` : "Most recent"}
        </h2>

        {current === null && <p className="text-sm text-slate-500">Loading...</p>}
        {current && "error" in current && (
          <p className="text-sm text-amber-800">API offline or unreachable: {current.error}</p>
        )}
        {current && !("error" in current) && current.items.length === 0 && (
          <p className="text-sm text-slate-400">
            {applied ? "Nothing similar has been remembered yet." : "Nothing has been remembered yet."}
          </p>
        )}
        {current && !("error" in current) && current.items.length > 0 && (
          <ul className="grid gap-3 md:grid-cols-2">
            {current.items.map((m) => {
              const sim = similarityText(m.score);
              return (
                <li key={m.id} className="space-y-2 rounded border border-slate-200 bg-white p-4 text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-700 ring-1 ring-slate-300">
                      {kindLabel(m.kind)}
                    </span>
                    {sim && (
                      <span className="rounded bg-blue-50 px-2 py-0.5 text-xs font-semibold text-blue-800 ring-1 ring-blue-200">
                        {sim}
                      </span>
                    )}
                  </div>
                  <p className="break-all font-mono text-xs text-slate-800">{m.subject}</p>
                  <p className="text-slate-800">{m.content}</p>
                  <p className="text-xs text-slate-500">
                    Last seen {formatDateTime(m.last_seen)} · seen {m.hits} {m.hits === 1 ? "time" : "times"}
                  </p>
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </div>
  );
}

"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import AgentTheatre from "@/components/v1/AgentTheatre";
import { errorMessage, getEvents } from "@/lib/api";
import type { Event } from "@/lib/types";

const SPEEDS = [1, 4, 16] as const;
// Long idle gaps in the original run are capped so a replay never stalls for minutes.
const MAX_GAP_MS = 5000;

export default function ReplayPage() {
  const { id } = useParams<{ id: string }>();
  const [events, setEvents] = useState<Event[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cursor, setCursor] = useState(0); // number of events revealed
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<(typeof SPEEDS)[number]>(1);

  useEffect(() => {
    let alive = true;
    getEvents(id)
      .then((list) => {
        if (!alive) return;
        const sorted = [...list].sort((a, b) => Date.parse(a.ts) - Date.parse(b.ts));
        setEvents(sorted);
      })
      .catch((err: unknown) => {
        if (alive) setError(errorMessage(err));
      });
    return () => {
      alive = false;
    };
  }, [id]);

  const total = events?.length ?? 0;
  const finished = events !== null && cursor >= total;
  const isPlaying = playing && !finished;

  // Schedule the next event using the gap from the original timestamps, scaled by speed.
  useEffect(() => {
    if (!events || !isPlaying) return;
    const prevTs = Date.parse(events[Math.max(cursor - 1, 0)].ts);
    const nextTs = Date.parse(events[cursor].ts);
    const gap = Math.min(Math.max(nextTs - prevTs, 0), MAX_GAP_MS);
    const timer = setTimeout(() => setCursor((c) => c + 1), Math.max(gap / speed, 15));
    return () => clearTimeout(timer);
  }, [events, isPlaying, cursor, speed]);

  const shown = events ? events.slice(0, cursor) : [];

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-baseline justify-between gap-2">
        <h1 className="text-2xl font-semibold">Replay</h1>
        <code className="text-xs text-slate-500">{id}</code>
      </header>

      {error && <p className="text-sm text-amber-800">API offline or unreachable: {error}</p>}
      {!error && events === null && <p className="text-sm text-slate-500">Loading events...</p>}

      {events && (
        <>
          <div className="flex flex-wrap items-center gap-3 rounded border border-slate-200 bg-white p-3 text-sm">
            <button
              type="button"
              onClick={() => {
                if (finished) {
                  setCursor(0);
                  setPlaying(true);
                } else {
                  setPlaying((p) => !p);
                }
              }}
              className="rounded bg-slate-900 px-3 py-1 font-medium text-white"
            >
              {isPlaying ? "Pause" : finished ? "Replay again" : "Play"}
            </button>
            <button
              type="button"
              onClick={() => {
                setPlaying(false);
                setCursor(0);
              }}
              className="rounded border border-slate-300 px-3 py-1"
            >
              Reset
            </button>
            <div className="flex items-center gap-1">
              <span className="text-slate-500">Speed</span>
              {SPEEDS.map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => setSpeed(s)}
                  className={`rounded px-2 py-1 ${speed === s ? "bg-slate-900 text-white" : "border border-slate-300"}`}
                >
                  {s}x
                </button>
              ))}
            </div>
            <span className="ml-auto text-slate-500">
              {cursor} / {total} events
            </span>
          </div>

          <AgentTheatre scanId={id} events={shown} />
        </>
      )}
    </div>
  );
}

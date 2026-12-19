"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import AgentTheatre from "@/components/AgentTheatre";
import { Notice, PageHead, Section } from "@/components/ui";
import { errorMessage, getEvents } from "@/lib/api";
import { LANG_TAGS, useLang, useT } from "@/lib/i18n";
import type { Event } from "@/lib/types";

const SPEEDS = [1, 4, 16] as const;
// Long idle gaps in the original run are capped so a replay never stalls for minutes.
const MAX_GAP_MS = 5000;

export default function ReplayPage() {
  const t = useT();
  const [lang] = useLang();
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
    <div className="space-y-6">
      <PageHead
        eyebrow={t("replay.eyebrow")}
        title={t("replay.title")}
        lede={t("replay.lede")}
        actions={<code className="kv-chip">{id}</code>}
      />

      {error && <Notice>{t("common.apiOffline", { error })}</Notice>}
      {!error && events === null && <p className="text-sm text-mute">{t("replay.loading")}</p>}

      {events && (
        <>
          <div className="kv-card space-y-4">
            <div className="flex flex-wrap items-center gap-3">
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
                className="kv-btn kv-btn-signal min-w-[112px]"
              >
                {isPlaying ? t("replay.pause") : finished ? t("replay.again") : t("replay.play")}
              </button>
              <button
                type="button"
                onClick={() => {
                  setPlaying(false);
                  setCursor(0);
                }}
                className="kv-btn kv-btn-ghost"
              >
                {t("replay.reset")}
              </button>
              <div className="flex items-center gap-1.5">
                <span className="kv-label mr-1">{t("replay.speed")}</span>
                {SPEEDS.map((s) => (
                  <button
                    key={s}
                    type="button"
                    aria-pressed={speed === s}
                    onClick={() => setSpeed(s)}
                    className={`kv-chip cursor-pointer font-mono ${speed === s ? "kv-chip-ink" : ""}`}
                  >
                    {s}x
                  </button>
                ))}
              </div>
              <span className="kv-label ml-auto">
                {t("replay.count", { cursor, total })}
              </span>
            </div>
            <div
              className="h-1.5 w-full overflow-hidden rounded-full bg-ink/10"
              role="progressbar"
              aria-label={t("replay.progress")}
              aria-valuemin={0}
              aria-valuemax={total}
              aria-valuenow={cursor}
            >
              <div
                className="h-full rounded-full bg-signal transition-[width] duration-300"
                style={{ width: `${total > 0 ? (cursor / total) * 100 : 0}%` }}
              />
            </div>
          </div>

          <AgentTheatre scanId={id} events={shown} />

          <Section label={t("replay.logLabel")} title={t("replay.logTitle")}>
            <div className="kv-term max-h-72 overflow-y-auto">
              {shown.length === 0 && <p className="text-mute-ink">{t("replay.pressPlay")}</p>}
              {shown.map((e) => (
                <p key={e.id} className="break-words">
                  <span className="text-mute-ink">{new Date(e.ts).toLocaleTimeString(LANG_TAGS[lang], { hour12: false })}</span>{" "}
                  <span className="text-signal">{e.agent}</span> {e.message}
                </p>
              ))}
            </div>
          </Section>
        </>
      )}
    </div>
  );
}

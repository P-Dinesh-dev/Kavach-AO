"use client";

import { formatTime } from "@/lib/format";
import { useT } from "@/lib/i18n";
import type { Event } from "@/lib/types";

const MAX_ROWS = 500;

/** All events, newest first. Expects events in arrival order (oldest first). */
export default function LiveFeed({ events }: { events: Event[] }) {
  const t = useT();
  const newest = events.slice(-MAX_ROWS).reverse();
  return (
    <section className="kv-card flex min-w-0 flex-col gap-3">
      <div className="flex items-center justify-between gap-3">
        <h2 className="kv-label">{t("liveFeed.title")}</h2>
        <p className="kv-label">{t("liveFeed.count", { count: events.length })}</p>
      </div>
      {events.length > MAX_ROWS && (
        <p className="text-[12px] text-mute">{t("liveFeed.showing", { max: MAX_ROWS, total: events.length })}</p>
      )}
      <ol className="kv-term max-h-96 space-y-1 overflow-y-auto">
        {newest.length === 0 && <li className="text-mute-ink">{t("liveFeed.empty")}</li>}
        {newest.map((e) => (
          <li key={e.id} className="flex flex-wrap gap-x-3 gap-y-0.5">
            <span className="shrink-0 text-mute-ink">{formatTime(e.ts)}</span>
            <span className="shrink-0 font-semibold text-paper sm:w-24">{e.agent}</span>
            <span className="shrink-0 text-mute-ink sm:w-20">{e.type}</span>
            <span className="break-all text-paper">{e.message}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

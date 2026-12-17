import { formatTime } from "@/lib/v1/format";
import type { Event } from "@/lib/types";

const MAX_ROWS = 500;

/** All events, newest first. Expects events in arrival order (oldest first). */
export default function LiveFeed({ events }: { events: Event[] }) {
  const newest = events.slice(-MAX_ROWS).reverse();
  return (
    <div className="kv-card flex flex-col gap-3">
      <h2 className="kv-label">Live feed</h2>
      {events.length > MAX_ROWS && (
        <p className="text-xs text-mute">
          Showing the newest {MAX_ROWS} of {events.length} events.
        </p>
      )}
      <ol className="kv-term max-h-96 space-y-1 overflow-y-auto">
        {newest.length === 0 && <li className="text-mute-ink">No events yet.</li>}
        {newest.map((e) => (
          <li key={e.id} className="flex gap-3">
            <span className="shrink-0 text-mute-ink">{formatTime(e.ts)}</span>
            <span className="w-24 shrink-0 font-semibold text-paper">{e.agent}</span>
            <span className="w-20 shrink-0 text-mute-ink">{e.type}</span>
            <span className="break-all text-paper">{e.message}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

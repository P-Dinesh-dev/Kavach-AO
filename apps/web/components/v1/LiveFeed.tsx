import { agentColour, formatTime } from "@/lib/v1/format";
import type { Event } from "@/lib/types";

const MAX_ROWS = 500;

/** All events, newest first. Expects events in arrival order (oldest first). */
export default function LiveFeed({ events }: { events: Event[] }) {
  const newest = events.slice(-MAX_ROWS).reverse();
  return (
    <div className="flex flex-col gap-2">
      <h2 className="text-lg font-semibold">Live feed</h2>
      {events.length > MAX_ROWS && (
        <p className="text-xs text-slate-500">Showing the newest {MAX_ROWS} of {events.length} events.</p>
      )}
      <ol className="max-h-96 space-y-1 overflow-y-auto rounded border border-slate-200 bg-white p-2 font-mono text-xs">
        {newest.length === 0 && <li className="text-slate-400">No events yet.</li>}
        {newest.map((e) => (
          <li key={e.id} className="flex gap-2">
            <span className="shrink-0 text-slate-400">{formatTime(e.ts)}</span>
            <span className={`shrink-0 w-24 font-semibold ${agentColour(e.agent)}`}>{e.agent}</span>
            <span className="shrink-0 w-20 text-slate-400">{e.type}</span>
            <span className="break-all text-slate-800">{e.message}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

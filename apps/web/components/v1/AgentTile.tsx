import { evidenceUrl } from "@/lib/api";
import { withVncTicket } from "@/lib/auth";
import type { AgentTileState } from "@/lib/derive";
import { agentColour, formatTime } from "@/lib/v1/format";
import type { Event } from "@/lib/types";
import { StateBadge } from "./Badges";

// Only Chameleon (and the Victim Simulator) drive a real browser. The others work through
// search results, public records and plain web requests, so they have no screen to show.
const NO_BROWSER: Record<string, string> = {
  hunter: "Hunter searches Google for spam on official sites. No browser screen; its log:",
  librarian: "Librarian checks which spam pages Google has indexed. No browser screen; its log:",
  locksmith: "Locksmith reads certificate logs, DNS and software versions. No browser screen; its log:",
  translator: "Translator writes the English and Telugu report. No browser screen; its log:",
};

const FINISHED = new Set(["done", "failed", "skipped"]);

function logText(e: Event): string {
  if (e.type === "tool_call") {
    const tool = typeof e.data.tool === "string" ? e.data.tool : "tool";
    return `→ ${tool}: ${e.message}`;
  }
  if (e.type === "finding") {
    const sev = typeof e.data.severity === "number" ? ` [${e.data.severity}]` : "";
    return `★ finding${sev}: ${e.message}`;
  }
  return e.message;
}

function logClass(e: Event): string {
  if (e.type === "finding") {
    const sev = typeof e.data.severity === "number" ? e.data.severity : 0;
    return sev >= 60 ? "text-red-300" : sev > 0 ? "text-amber-300" : "text-emerald-300";
  }
  if (e.type === "error") return "text-red-400";
  if (e.type === "tool_call") return "text-sky-300";
  return "";
}

export default function AgentTile({ tile }: { tile: AgentTileState }) {
  return (
    <div className="flex flex-col gap-2 rounded border border-slate-200 bg-white p-3">
      <div className="flex items-center justify-between">
        <span className={`font-semibold capitalize ${agentColour(tile.name)}`}>{tile.name}</span>
        <StateBadge state={tile.state} />
      </div>

      <div className="aspect-video w-full overflow-hidden rounded border border-slate-200 bg-slate-100">
        {/* Live desktop only while the agent works; once it is done the desktop is idle (black),
            so show its last screenshot instead. */}
        {tile.desktopUrl && !(FINISHED.has(tile.state ?? "") && tile.screenshotPath) ? (
          // View-only noVNC desktop. The sandbox keeps the remote page away from this origin.
          <iframe
            src={withVncTicket(tile.desktopUrl)}
            title={`${tile.name} live desktop`}
            className="h-full w-full"
            sandbox="allow-scripts allow-same-origin"
          />
        ) : tile.screenshotPath ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={evidenceUrl(tile.screenshotPath)}
            alt={`${tile.name} latest screenshot`}
            className="h-full w-full object-contain"
          />
        ) : tile.log.length > 0 ? (
          // No browser for this agent (search, certificate logs, DNS): show its work log instead.
          <ol className="h-full space-y-1 overflow-y-auto bg-slate-900 p-2 font-mono text-[11px] leading-snug text-slate-200">
            <li className="text-slate-400">{NO_BROWSER[tile.name] ?? "Works without a browser."}</li>
            {tile.log.map((e) => (
              <li key={e.id} className={logClass(e)}>
                <span className="text-slate-500">{formatTime(e.ts)}</span> {logText(e)}
              </li>
            ))}
          </ol>
        ) : (
          <div className="flex h-full items-center justify-center p-3 text-center text-xs text-slate-400">
            {tile.note ?? NO_BROWSER[tile.name] ?? "No view yet"}
          </div>
        )}
      </div>

      <ul className="space-y-1 text-xs text-slate-600">
        {tile.steps.length === 0 && !tile.note && <li className="text-slate-400">No steps yet</li>}
        {tile.steps.map((s) => (
          <li key={s.id}>
            <span className="text-slate-400">{formatTime(s.ts)}</span> {s.message}
          </li>
        ))}
      </ul>
    </div>
  );
}

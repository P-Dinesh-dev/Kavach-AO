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

// Colours for the dark log block (kv-term): signal = serious, gold = low, ok = clean.
function logClass(e: Event): string {
  if (e.type === "finding") {
    const sev = typeof e.data.severity === "number" ? e.data.severity : 0;
    return sev >= 60 ? "text-signal" : sev > 0 ? "text-gold" : "text-ok";
  }
  if (e.type === "error") return "text-signal";
  if (e.type === "tool_call") return "text-cool";
  return "";
}

export default function AgentTile({ tile }: { tile: AgentTileState }) {
  return (
    <div className="kv-card flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="kv-h3 flex items-center gap-2 capitalize">
          <span className={`inline-block size-2 shrink-0 rounded-full bg-current ${agentColour(tile.name)}`} />
          {tile.name}
        </h3>
        <StateBadge state={tile.state} />
      </div>

      <div className="aspect-video w-full overflow-hidden rounded-xl border border-line bg-paper-2">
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
          <ol className="kv-term h-full space-y-1 overflow-y-auto text-[11px]">
            <li className="text-mute-ink">{NO_BROWSER[tile.name] ?? "Works without a browser."}</li>
            {tile.log.map((e) => (
              <li key={e.id} className={logClass(e) || "text-paper"}>
                <span className="text-mute-ink">{formatTime(e.ts)}</span> {logText(e)}
              </li>
            ))}
          </ol>
        ) : (
          <div className="flex h-full items-center justify-center p-3 text-center text-xs text-mute">
            {tile.note ?? NO_BROWSER[tile.name] ?? "No view yet"}
          </div>
        )}
      </div>

      <ul className="space-y-1 text-xs text-ink">
        {tile.steps.length === 0 && !tile.note && <li className="text-mute">No steps yet</li>}
        {tile.steps.map((s) => (
          <li key={s.id}>
            <span className="kv-label mr-1 text-[10px]">{formatTime(s.ts)}</span> {s.message}
          </li>
        ))}
      </ul>
    </div>
  );
}

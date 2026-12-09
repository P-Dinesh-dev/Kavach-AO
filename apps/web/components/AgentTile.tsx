import { evidenceUrl } from "@/lib/api";
import type { AgentTileState } from "@/lib/derive";
import { agentColour, formatTime } from "@/lib/format";
import { StateBadge } from "./Badges";

export default function AgentTile({ tile }: { tile: AgentTileState }) {
  return (
    <div className="flex flex-col gap-2 rounded border border-slate-200 bg-white p-3">
      <div className="flex items-center justify-between">
        <span className={`font-semibold capitalize ${agentColour(tile.name)}`}>{tile.name}</span>
        <StateBadge state={tile.state} />
      </div>

      <div className="aspect-video w-full overflow-hidden rounded border border-slate-200 bg-slate-100">
        {tile.desktopUrl ? (
          // View-only noVNC desktop. The sandbox keeps the remote page away from this origin.
          <iframe
            src={tile.desktopUrl}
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
        ) : (
          <div className="flex h-full items-center justify-center text-xs text-slate-400">
            No view yet
          </div>
        )}
      </div>

      <ul className="space-y-1 text-xs text-slate-600">
        {tile.steps.length === 0 && <li className="text-slate-400">No steps yet</li>}
        {tile.steps.map((s) => (
          <li key={s.id}>
            <span className="text-slate-400">{formatTime(s.ts)}</span> {s.message}
          </li>
        ))}
      </ul>
    </div>
  );
}

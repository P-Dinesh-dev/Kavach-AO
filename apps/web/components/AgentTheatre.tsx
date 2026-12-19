import type { Event } from "@/lib/types";
import { agentNames, agentStats, agentTile, findingsOf, followUpDomains, reportText, rootCauseOf, screenshotsOf, verdictOf } from "@/lib/derive";
import { reportUrl } from "@/lib/api";
import { formatTime } from "@/lib/format";
import { Pulse } from "@/components/ui";
import AgentGraph from "./AgentGraph";
import AgentTile from "./AgentTile";
import EvidenceTray from "./EvidenceTray";
import FollowUps from "./FollowUps";
import HunterOrigin from "./HunterOrigin";
import FindingsList from "./FindingsList";
import LiveFeed from "./LiveFeed";
import ReportPanel from "./ReportPanel";
import RootCausePanel from "./RootCausePanel";
import VerdictBox from "./VerdictBox";

const FINISHED = new Set(["done", "failed", "skipped"]);

function compact(n: number): string {
  return n >= 1000 ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k` : String(n);
}

/**
 * The agent theatre: a mission strip, one big live screen per agent, then the verdict and evidence.
 * Renders from events only (live scans and replays alike); it does no fetching of its own.
 */
export default function AgentTheatre({ scanId, events }: { scanId: string; events: Event[] }) {
  const names = agentNames(events);
  const tiles = names.map((n) => ({ tile: agentTile(events, n), stats: agentStats(events, n) }));
  const shots = screenshotsOf(events);
  const findings = findingsOf(events);
  const report = reportText(events);
  const verdict = verdictOf(events);
  const followUps = followUpDomains(events);
  const rootCause = rootCauseOf(events, scanId);
  const writesReport = tiles.some(({ tile }) => tile.name === "translator" && tile.state !== "skipped");

  const finished = tiles.filter((t) => FINISHED.has(t.tile.state ?? "")).length;
  const running = tiles.filter((t) => t.tile.state === "running");
  const totals = tiles.reduce(
    (a, { stats }) => ({
      tools: a.tools + stats.toolCalls,
      llm: a.llm + stats.llmCalls,
      tokens: a.tokens + stats.tokens,
      shots: a.shots + stats.screenshots,
    }),
    { tools: 0, llm: 0, tokens: 0, shots: 0 },
  );
  const first = events[0]?.ts ?? null;
  const last = events.at(-1)?.ts ?? null;

  return (
    <div className="space-y-6">
      {/* ---- mission strip ---- */}
      <section className="kv-card-ink kv-rise grid gap-5 md:grid-cols-[1.2fr_2fr] md:items-center">
        <div className="space-y-2">
          <p className="kv-label flex items-center gap-2">
            {running.length > 0 ? <Pulse /> : <span className="h-2 w-2 rounded-full bg-ok" />}
            {running.length > 0 ? `${running.length} agent${running.length === 1 ? "" : "s"} working` : "All agents finished"}
          </p>
          <p className="font-display text-[34px] leading-none text-paper [font-variation-settings:'wght'_780,'wdth'_100]">
            {finished}
            <span className="text-mute-ink">/{tiles.length}</span>{" "}
            <span className="font-sans text-[14px] text-mute-ink [font-variation-settings:normal]">agents done</span>
          </p>
          {/* capacity-style segments: one per agent */}
          <div className="flex gap-1.5">
            {tiles.map(({ tile }) => (
              <i
                key={tile.name}
                title={`${tile.name}: ${tile.state ?? "waiting"}`}
                className={`h-1.5 flex-1 rounded-full ${
                  tile.state === "running"
                    ? "animate-pulse bg-signal"
                    : FINISHED.has(tile.state ?? "")
                      ? "bg-paper"
                      : "bg-paper/15"
                }`}
              />
            ))}
          </div>
        </div>
        <dl className="grid grid-cols-3 gap-4 sm:grid-cols-6">
          {[
            ["Events", compact(events.length)],
            ["Findings", String(findings.length)],
            ["Tool calls", compact(totals.tools)],
            ["AI calls", compact(totals.llm)],
            ["Tokens", compact(totals.tokens)],
            ["Screens", String(totals.shots)],
          ].map(([k, v]) => (
            <div key={k}>
              <dt className="font-mono text-[9px] uppercase tracking-[0.14em] text-mute-ink">{k}</dt>
              <dd
                className={`mt-1 font-display text-[26px] leading-none [font-variation-settings:'wght'_760,'wdth'_96] ${
                  k === "Findings" && findings.length > 0 ? "text-signal" : "text-paper"
                }`}
              >
                {v}
              </dd>
            </div>
          ))}
        </dl>
        {first && (
          <p className="font-mono text-[10px] uppercase tracking-[0.12em] text-mute-ink md:col-span-2">
            Started {formatTime(first)}
            {last && last !== first ? ` · last event ${formatTime(last)}` : ""}
          </p>
        )}
      </section>

      {/* ---- the agent screens ---- */}
      <section className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        {/* A full scan has no Hunter run of its own: its screen shows how Hunter found this site. */}
        {!names.includes("hunter") && writesReport && <HunterOrigin events={events} />}
        {tiles.map(({ tile, stats }) => (
          <AgentTile key={tile.name} tile={tile} stats={stats} report={tile.name === "translator" ? report : undefined} />
        ))}
      </section>

      {verdict && <VerdictBox scanId={scanId} verdict={verdict} />}

      {/* Pathfinder: how it was most likely hacked and why it stayed hacked */}
      {rootCause && <RootCausePanel rc={rootCause} />}

      {/* the report sits right under the verdict; hunts link the full scans that write theirs */}
      {report || writesReport ? (
        <section className="grid grid-cols-1 gap-3.5">
          <ReportPanel text={report} />
          {report && (
            <div className="flex flex-wrap gap-2">
              <a href={reportUrl(scanId, "html")} target="_blank" rel="noopener noreferrer" className="kv-btn kv-btn-sm">
                Open the full report (EN + Telugu)
              </a>
              <a href={reportUrl(scanId, "zip")} className="kv-btn kv-btn-ghost kv-btn-sm">
                Evidence pack (.zip, draft CERT-In email)
              </a>
            </div>
          )}
        </section>
      ) : followUps.domains.length > 0 ? (
        <FollowUps domains={followUps.domains} after={followUps.ts} />
      ) : null}

      <details className="kv-card">
        <summary className="kv-label cursor-pointer">How the agents connect</summary>
        <div className="mt-4">
          <AgentGraph events={events} />
        </div>
      </details>

      <section className="grid grid-cols-1 gap-3.5 lg:grid-cols-2">
        <LiveFeed events={events} />
        <EvidenceTray items={shots} />
      </section>

      <FindingsList findings={findings} />
    </div>
  );
}

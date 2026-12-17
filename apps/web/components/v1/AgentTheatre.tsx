import type { Event } from "@/lib/types";
import { agentColour } from "@/lib/v1/format";
import { agentNames, agentTile, findingsOf, reportText, screenshotsOf, verdictOf } from "@/lib/derive";
import AgentGraph from "./AgentGraph";
import AgentTile from "./AgentTile";
import EvidenceTray from "./EvidenceTray";
import FindingsList from "./FindingsList";
import LiveFeed from "./LiveFeed";
import ReportPanel from "./ReportPanel";
import VerdictBox from "./VerdictBox";

/**
 * Renders the whole agent theatre from a list of events. Used for both live scans
 * and replays, so it holds no data fetching of its own.
 */
export default function AgentTheatre({ scanId, events }: { scanId: string; events: Event[] }) {
  const names = agentNames(events);
  const shots = screenshotsOf(events);
  const findings = findingsOf(events);
  const report = reportText(events);
  const verdict = verdictOf(events);

  return (
    <div className="space-y-6">
      <details open className="rounded border border-slate-200 bg-white p-3">
        <summary className="cursor-pointer text-sm font-semibold">Agent graph</summary>
        <div className="mt-3">
          <AgentGraph events={events} />
        </div>
      </details>

      <section className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
        {names.map((n) => (
          <AgentTile key={n} tile={agentTile(events, n)} />
        ))}
      </section>

      {verdict && <VerdictBox scanId={scanId} verdict={verdict} />}

      <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <LiveFeed events={events} />
        <EvidenceTray items={shots} />
      </section>

      <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <FindingsList findings={findings} />
        <ReportPanel text={report} />
      </section>

      <p className="text-xs text-slate-400">
        Agents shown in
        {names.map((n) => (
          <span key={n} className={`mx-1 font-semibold ${agentColour(n)}`}>
            {n}
          </span>
        ))}
        | {events.length} events
      </p>
    </div>
  );
}

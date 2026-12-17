"use client";

import { useParams } from "next/navigation";
import ApiBanner from "@/components/v1/ApiBanner";
import AgentTheatre from "@/components/v1/AgentTheatre";
import { PageHead } from "@/components/v1/ui";
import { verdictOf } from "@/lib/derive";
import { useScanEvents } from "@/lib/api";

export default function ScanTheatrePage() {
  const { id } = useParams<{ id: string }>();
  const { events, status } = useScanEvents(id);
  const verdict = verdictOf(events);

  return (
    <div className="space-y-8">
      <PageHead
        eyebrow="Agent theatre"
        title={verdict?.headline || "Agent theatre"}
        actions={<span className="kv-chip break-all normal-case tracking-normal">{id}</span>}
      />
      <ApiBanner status={status} />
      <AgentTheatre scanId={id} events={events} />
    </div>
  );
}

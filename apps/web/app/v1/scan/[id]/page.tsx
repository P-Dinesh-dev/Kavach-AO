"use client";

import { useParams } from "next/navigation";
import ApiBanner from "@/components/v1/ApiBanner";
import AgentTheatre from "@/components/v1/AgentTheatre";
import { useScanEvents } from "@/lib/api";

export default function ScanTheatrePage() {
  const { id } = useParams<{ id: string }>();
  const { events, status } = useScanEvents(id);

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-baseline justify-between gap-2">
        <h1 className="text-2xl font-semibold">Agent theatre</h1>
        <code className="text-xs text-slate-500">{id}</code>
      </header>
      <ApiBanner status={status} />
      <AgentTheatre scanId={id} events={events} />
    </div>
  );
}

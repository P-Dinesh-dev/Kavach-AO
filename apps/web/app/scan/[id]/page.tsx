"use client";

import { useParams } from "next/navigation";
import ApiBanner from "@/components/ApiBanner";
import AgentTheatre from "@/components/AgentTheatre";
import { PageHead } from "@/components/ui";
import { verdictOf } from "@/lib/derive";
import { useScanEvents } from "@/lib/api";
import { useT } from "@/lib/i18n";

export default function ScanTheatrePage() {
  const t = useT();
  const { id } = useParams<{ id: string }>();
  const { events, status } = useScanEvents(id);
  const verdict = verdictOf(events);

  return (
    <div className="space-y-6">
      <PageHead
        eyebrow={t("theatre.title")}
        title={t("theatre.title")}
        lede={verdict?.headline || undefined}
        actions={<span className="kv-chip break-all normal-case tracking-normal">{id}</span>}
      />
      <ApiBanner status={status} />
      <AgentTheatre scanId={id} events={events} />
    </div>
  );
}

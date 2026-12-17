"use client";

import { useState } from "react";
import { evidenceUrl } from "@/lib/api";
import { PROFILE_LABELS, agentColour } from "@/lib/format";
import type { ScreenshotData } from "@/lib/types";

export interface EvidenceItem extends ScreenshotData {
  agent: string;
  ts: string;
}

export default function EvidenceTray({ items }: { items: EvidenceItem[] }) {
  const [open, setOpen] = useState<EvidenceItem | null>(null);

  return (
    <section className="kv-card flex min-w-0 flex-col gap-3">
      <h2 className="kv-label">Evidence</h2>
      {items.length === 0 && <p className="text-[13px] text-mute">No screenshots yet.</p>}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {items.map((it) => (
          <button
            key={`${it.path}-${it.ts}`}
            type="button"
            onClick={() => setOpen(it)}
            className="kv-tile flex flex-col text-left transition-transform duration-200 hover:-translate-y-0.5"
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={evidenceUrl(it.path)} alt={it.label} className="h-24 w-full object-cover" />
            <span className="kv-label truncate px-2.5 py-2 text-[10px] text-mute-ink">
              <span className={`font-semibold ${agentColour(it.agent)}`}>{it.agent}</span>{" "}
              {it.profile ? PROFILE_LABELS[it.profile] ?? it.profile : it.label}
            </span>
          </button>
        ))}
      </div>

      {open && (
        <div
          role="dialog"
          aria-label="Screenshot"
          className="fixed inset-0 z-50 flex cursor-zoom-out items-center justify-center bg-ink/80 p-4"
          onClick={() => setOpen(null)}
        >
          <div className="kv-card max-h-full max-w-5xl p-3">
            <p className="kv-label mb-2">
              {open.agent}: {open.label}
            </p>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={evidenceUrl(open.path)} alt={open.label} className="max-h-[80vh] w-auto rounded-lg" />
          </div>
        </div>
      )}
    </section>
  );
}

"use client";

import { useState } from "react";
import { evidenceUrl } from "@/lib/api";
import { PROFILE_LABELS, agentColour } from "@/lib/v1/format";
import type { ScreenshotData } from "@/lib/types";

export interface EvidenceItem extends ScreenshotData {
  agent: string;
  ts: string;
}

export default function EvidenceTray({ items }: { items: EvidenceItem[] }) {
  const [open, setOpen] = useState<EvidenceItem | null>(null);

  return (
    <div className="flex flex-col gap-2">
      <h2 className="text-lg font-semibold">Evidence</h2>
      {items.length === 0 && <p className="text-sm text-slate-400">No screenshots yet.</p>}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {items.map((it) => (
          <button
            key={`${it.path}-${it.ts}`}
            type="button"
            onClick={() => setOpen(it)}
            className="flex flex-col overflow-hidden rounded border border-slate-200 bg-white text-left hover:border-slate-400"
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={evidenceUrl(it.path)} alt={it.label} className="h-24 w-full object-cover" />
            <span className="p-1 text-xs">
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
          className="fixed inset-0 z-50 flex cursor-zoom-out items-center justify-center bg-black/80 p-4"
          onClick={() => setOpen(null)}
        >
          <div className="max-h-full max-w-5xl rounded bg-white p-2 text-sm">
            <p className="mb-2">
              {open.agent}: {open.label}
            </p>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={evidenceUrl(open.path)} alt={open.label} className="max-h-[80vh] w-auto" />
          </div>
        </div>
      )}
    </div>
  );
}

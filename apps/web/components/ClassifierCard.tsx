"use client";

import { useT, type MessageKey } from "@/lib/i18n";
import type { Finding } from "@/lib/types";

type ViewScore = { p_spam: number; label: string; lang: string | null; top_terms: string[] };

const VIEWS: { key: string; label: MessageKey }[] = [
  { key: "desktop", label: "classifierCard.desktop" },
  { key: "googlebot", label: "classifierCard.googlebot" },
  { key: "mobile_google", label: "classifierCard.mobile" },
];

function scoresOf(findings: Finding[]): Record<string, ViewScore> | null {
  for (const f of findings) {
    if (f.agent !== "chameleon") continue;
    const raw = f.data.classifier;
    if (raw && typeof raw === "object" && !Array.isArray(raw)) return raw as Record<string, ViewScore>;
  }
  return null;
}

/** The trained EN/HI/TE spam classifier's score for each visitor view (R2): a measured second opinion. */
export default function ClassifierCard({ findings }: { findings: Finding[] }) {
  const t = useT();
  const scores = scoresOf(findings);
  if (!scores) return null;
  return (
    <div className="kv-card grid gap-3 sm:grid-cols-3">
      {VIEWS.map(({ key, label }) => {
        const s = scores[key];
        if (!s) return null;
        const pct = Math.round(s.p_spam * 100);
        const spam = s.label === "spam";
        return (
          <div key={key} className="min-w-0 space-y-1.5">
            <p className="kv-label">{t(label)}</p>
            <p className={`font-display text-[28px] leading-none ${spam ? "text-signal" : "text-ok-ink"}`}>{pct}%</p>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-ink/10" aria-hidden="true">
              <div className={`h-full ${spam ? "bg-signal" : "bg-ok"}`} style={{ width: `${pct}%` }} />
            </div>
            <p className="text-[12.5px] text-mute-ink">
              {t(spam ? "classifierCard.spam" : "classifierCard.clean")}
              {s.lang ? ` · ${s.lang.toUpperCase()}` : ""}
            </p>
            {s.top_terms.length > 0 && (
              <p className="break-words font-mono text-[11.5px] text-mute-ink">{s.top_terms.join(", ")}</p>
            )}
          </div>
        );
      })}
    </div>
  );
}

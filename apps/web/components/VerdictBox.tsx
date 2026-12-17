import Link from "next/link";
import type { Verdict } from "@/lib/types";
import { Ring } from "@/components/ui";
import { LevelBadge } from "./Badges";

/** The site host as written in the scan target ("https://www.x.gov.in/a" -> "www.x.gov.in"). */
function hostOf(target: string): string {
  return target.trim().replace(/^https?:\/\//i, "").split(/[/?#]/)[0] ?? "";
}

/** The headline with the site host wrapped in a signal highlight wherever it appears. */
function highlight(headline: string, host: string) {
  if (!host) return headline;
  const parts = headline.split(host);
  if (parts.length === 1) return headline;
  return parts.flatMap((part, i) =>
    i === 0 ? [part] : [<mark key={`host-${i}`} className="kv-mark">{host}</mark>, part],
  );
}

export default function VerdictBox({ scanId, verdict }: { scanId: string; verdict: Verdict }) {
  return (
    <div className="kv-card-ink flex flex-col gap-6 md:flex-row md:items-end md:justify-between">
      <div className="min-w-0 space-y-4">
        <div className="flex flex-wrap items-center gap-3">
          <span className="kv-label">Verdict</span>
          <LevelBadge level={verdict.level} />
        </div>
        <h2 className="kv-sentence max-w-2xl text-paper">{highlight(verdict.headline, hostOf(verdict.target))}</h2>
      </div>
      <div className="flex flex-none items-center gap-5">
        <Ring value={verdict.risk_score} size={96} label={verdict.risk_score} />
        <div className="space-y-3">
          <p className="kv-label">Risk / 100</p>
          <Link href={`/scan/${encodeURIComponent(scanId)}/verdict`} className="kv-btn kv-btn-paper">
            Open verdict page
          </Link>
        </div>
      </div>
    </div>
  );
}

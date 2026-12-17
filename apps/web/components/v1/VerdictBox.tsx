import Link from "next/link";
import type { Verdict } from "@/lib/types";
import { LevelBadge } from "./Badges";

export default function VerdictBox({ scanId, verdict }: { scanId: string; verdict: Verdict }) {
  const serious = verdict.level === "red";
  return (
    <div className="kv-card-ink flex flex-wrap items-end justify-between gap-6">
      <div className="min-w-0 space-y-4">
        <div className="flex flex-wrap items-center gap-3">
          <span className="kv-label">Verdict</span>
          <LevelBadge level={verdict.level} />
        </div>
        <div className="flex items-end gap-3">
          <p className={`kv-big ${serious ? "text-signal" : ""}`}>{verdict.risk_score}</p>
          <p className="kv-label pb-1">Risk / 100</p>
        </div>
        <h2 className="kv-h2 max-w-2xl">{verdict.headline}</h2>
      </div>
      <Link href={`/scan/${encodeURIComponent(scanId)}/verdict`} className="kv-btn bg-paper text-ink hover:bg-card">
        Open verdict page
      </Link>
    </div>
  );
}

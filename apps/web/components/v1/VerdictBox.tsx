import Link from "next/link";
import type { Verdict } from "@/lib/types";
import { LevelBadge } from "./Badges";

export default function VerdictBox({ scanId, verdict }: { scanId: string; verdict: Verdict }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded border border-slate-300 bg-white p-4">
      <div className="space-y-1">
        <div className="flex items-center gap-2">
          <span className="text-sm text-slate-500">Verdict</span>
          <LevelBadge level={verdict.level} />
          <span className="text-sm">Risk {verdict.risk_score}/100</span>
        </div>
        <p className="font-medium">{verdict.headline}</p>
      </div>
      <Link href={`/scan/${encodeURIComponent(scanId)}/verdict`} className="text-sm text-blue-700 underline">
        Open verdict page
      </Link>
    </div>
  );
}

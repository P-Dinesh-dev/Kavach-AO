import Link from "next/link";
import { initials } from "@/components/ui";
import { formatDateTime } from "@/lib/format";
import type { Scan } from "@/lib/types";
import { LevelBadge } from "./Badges";

export default function ScanTable({ scans }: { scans: Scan[] }) {
  if (scans.length === 0) return <p className="kv-serif p-6 text-[20px] text-mute">No scans yet.</p>;
  return (
    <ul className="flex flex-col gap-2">
      {scans.map((s, i) => (
        <li key={s.id} className="kv-inset flex flex-col gap-3 p-3">
          <div className={`kv-row ${i === 0 ? "is-sel" : ""}`}>
            <span className="kv-av">{initials(s.domain || s.target)}</span>
            <span className="flex min-w-0 flex-col gap-1">
              <b className="break-all">{s.target || s.domain}</b>
              <small>
                {s.kind} · {s.status} · {formatDateTime(s.started)}
              </small>
            </span>
            <span className="kv-fig">
              {s.risk_score ?? "-"}
              <small className="mt-1 text-right !text-[8.5px]">{s.level ?? "no verdict"}</small>
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <LevelBadge level={s.level} />
            <Link href={`/scan/${encodeURIComponent(s.id)}`} className="kv-btn kv-btn-ghost kv-btn-sm">
              theatre
            </Link>
            <Link href={`/scan/${encodeURIComponent(s.id)}/verdict`} className="kv-btn kv-btn-ghost kv-btn-sm">
              verdict
            </Link>
            <Link href={`/replay/${encodeURIComponent(s.id)}`} className="kv-btn kv-btn-ghost kv-btn-sm">
              replay
            </Link>
          </div>
        </li>
      ))}
    </ul>
  );
}

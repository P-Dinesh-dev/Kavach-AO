import Link from "next/link";
import { formatDateTime } from "@/lib/v1/format";
import type { Scan } from "@/lib/types";
import { LevelBadge } from "./Badges";

export default function ScanTable({ scans }: { scans: Scan[] }) {
  if (scans.length === 0) return <p className="kv-serif p-6 text-[20px] text-mute">No scans yet.</p>;
  return (
    <table className="kv-table min-w-[720px]">
      <thead>
        <tr>
          <th>Started</th>
          <th>Kind</th>
          <th>Target</th>
          <th>Level</th>
          <th>Risk</th>
          <th>Status</th>
          <th>Links</th>
        </tr>
      </thead>
      <tbody>
        {scans.map((s) => (
          <tr key={s.id}>
            <td className="whitespace-nowrap font-mono text-[12px] text-mute">{formatDateTime(s.started)}</td>
            <td>{s.kind}</td>
            <td className="break-all">{s.target || s.domain}</td>
            <td>
              <LevelBadge level={s.level} />
            </td>
            <td className="font-mono tabular-nums">{s.risk_score ?? "-"}</td>
            <td>{s.status}</td>
            <td>
              <div className="flex flex-wrap gap-2">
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
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

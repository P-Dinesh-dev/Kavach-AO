import Link from "next/link";
import { formatDateTime } from "@/lib/v1/format";
import type { Scan } from "@/lib/types";
import { LevelBadge } from "./Badges";

export default function ScanTable({ scans }: { scans: Scan[] }) {
  if (scans.length === 0) return <p className="text-sm text-slate-400">No scans yet.</p>;
  return (
    <table className="w-full border-collapse text-sm">
      <thead>
        <tr className="border-b border-slate-200 text-left text-xs text-slate-500">
          <th className="py-1 pr-2">Started</th>
          <th className="py-1 pr-2">Kind</th>
          <th className="py-1 pr-2">Target</th>
          <th className="py-1 pr-2">Level</th>
          <th className="py-1 pr-2">Risk</th>
          <th className="py-1 pr-2">Status</th>
          <th className="py-1">Links</th>
        </tr>
      </thead>
      <tbody>
        {scans.map((s) => (
          <tr key={s.id} className="border-b border-slate-100">
            <td className="py-1 pr-2 whitespace-nowrap">{formatDateTime(s.started)}</td>
            <td className="py-1 pr-2">{s.kind}</td>
            <td className="py-1 pr-2 break-all">{s.target || s.domain}</td>
            <td className="py-1 pr-2">
              <LevelBadge level={s.level} />
            </td>
            <td className="py-1 pr-2">{s.risk_score ?? "-"}</td>
            <td className="py-1 pr-2">{s.status}</td>
            <td className="py-1 space-x-3">
              <Link href={`/scan/${encodeURIComponent(s.id)}`} className="text-blue-700 underline">
                theatre
              </Link>
              <Link href={`/scan/${encodeURIComponent(s.id)}/verdict`} className="text-blue-700 underline">
                verdict
              </Link>
              <Link href={`/replay/${encodeURIComponent(s.id)}`} className="text-blue-700 underline">
                replay
              </Link>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

import { pct, stateSectorRows } from "@/lib/health";
import type { RegionRow } from "@/lib/types";

// State x sector counts. Never shows domain names: the API does not send them.
export default function RegionTable({ rows }: { rows: RegionRow[] }) {
  if (rows.length === 0) return <p className="text-sm text-slate-400">No regional data yet.</p>;
  const table = stateSectorRows(rows);
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-sm">
        <thead>
          <tr className="border-b border-slate-200 text-left text-xs text-slate-500">
            <th className="py-1 pr-3">State or UT</th>
            <th className="py-1 pr-3">Sector</th>
            <th className="py-1 pr-3 text-right">Scanned</th>
            <th className="py-1 pr-3 text-right">Compromised</th>
            <th className="py-1 text-right">Share</th>
          </tr>
        </thead>
        <tbody>
          {table.map((r) => (
            <tr key={`${r.state}|${r.sector}`} className="border-b border-slate-100">
              <td className="py-1 pr-3">{r.state}</td>
              <td className="py-1 pr-3 capitalize">{r.sector}</td>
              <td className="py-1 pr-3 text-right tabular-nums">{r.scanned}</td>
              <td className="py-1 pr-3 text-right tabular-nums">{r.compromised}</td>
              <td className="py-1 text-right tabular-nums">{pct(r.rate)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

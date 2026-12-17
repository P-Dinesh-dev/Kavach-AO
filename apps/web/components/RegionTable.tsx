import { pct, stateSectorRows } from "@/lib/health";
import type { RegionRow } from "@/lib/types";
import { Empty } from "@/components/ui";

// State x sector counts. Never shows domain names: the API does not send them.
export default function RegionTable({ rows }: { rows: RegionRow[] }) {
  if (rows.length === 0) return <Empty>No regional data yet.</Empty>;
  const table = stateSectorRows(rows);
  return (
    <div className="kv-card overflow-x-auto p-2">
      <table className="kv-table">
        <thead>
          <tr>
            <th>State or UT</th>
            <th>Sector</th>
            <th className="text-right">Scanned</th>
            <th className="text-right">Compromised</th>
            <th className="text-right">Share</th>
          </tr>
        </thead>
        <tbody>
          {table.map((r) => (
            <tr key={`${r.state}|${r.sector}`}>
              <td>{r.state}</td>
              <td className="capitalize">{r.sector}</td>
              <td className="text-right tabular-nums">{r.scanned}</td>
              <td className="text-right tabular-nums">
                {r.compromised > 0 ? <span className="kv-chip kv-chip-signal font-semibold">{r.compromised}</span> : r.compromised}
              </td>
              <td className="text-right tabular-nums">{pct(r.rate)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

"use client";

import { UNKNOWN_STATE, pct, stateSectorRows } from "@/lib/health";
import { useT } from "@/lib/i18n";
import type { RegionRow } from "@/lib/types";
import { Empty } from "@/components/ui";

// State x sector counts. Never shows domain names: the API does not send them.
export default function RegionTable({ rows }: { rows: RegionRow[] }) {
  const t = useT();
  if (rows.length === 0) return <Empty>{t("regionTable.empty")}</Empty>;
  const table = stateSectorRows(rows);
  return (
    <div className="kv-card overflow-x-auto p-2">
      <table className="kv-table">
        <thead>
          <tr>
            <th>{t("regionTable.state")}</th>
            <th>{t("regionTable.sector")}</th>
            <th className="text-right">{t("regionTable.scanned")}</th>
            <th className="text-right">{t("regionTable.compromised")}</th>
            <th className="text-right">{t("regionTable.share")}</th>
          </tr>
        </thead>
        <tbody>
          {table.map((r) => (
            <tr key={`${r.state}|${r.sector}`}>
              <td className="break-words">{r.state === UNKNOWN_STATE ? t("regionTable.unknown") : r.state}</td>
              <td className="break-words capitalize">{r.sector === "Unknown" ? t("regionTable.unknown") : r.sector}</td>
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

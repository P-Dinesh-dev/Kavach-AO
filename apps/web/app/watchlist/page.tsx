"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { LevelBadge } from "@/components/Badges";
import { errorMessage, getWatchlist } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { WatchItem } from "@/lib/types";

export default function WatchlistPage() {
  const [items, setItems] = useState<WatchItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    getWatchlist()
      .then((list) => {
        if (alive) setItems(list);
      })
      .catch((err: unknown) => {
        if (alive) setError(errorMessage(err));
      });
    return () => {
      alive = false;
    };
  }, []);

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Watchlist</h1>
      <p className="text-sm text-slate-600">Sites confirmed as red, kept for follow-up.</p>

      {error && <p className="text-sm text-amber-800">API offline or unreachable: {error}</p>}
      {!error && items === null && <p className="text-sm text-slate-500">Loading...</p>}
      {items && items.length === 0 && <p className="text-sm text-slate-400">The watchlist is empty.</p>}

      {items && items.length > 0 && (
        <div className="overflow-x-auto rounded border border-slate-200 bg-white p-3">
          <table className="w-full border-collapse text-sm">
            <thead>
              <tr className="border-b border-slate-200 text-left text-xs text-slate-500">
                <th className="py-1 pr-2">Domain</th>
                <th className="py-1 pr-2">Level</th>
                <th className="py-1 pr-2">Risk</th>
                <th className="py-1 pr-2">Headline</th>
                <th className="py-1 pr-2">Last scan</th>
                <th className="py-1">Scan</th>
              </tr>
            </thead>
            <tbody>
              {items.map((w, i) => (
                <tr key={`${w.domain}-${i}`} className="border-b border-slate-100 align-top">
                  <td className="py-1 pr-2 break-all">{w.domain}</td>
                  <td className="py-1 pr-2">
                    <LevelBadge level={w.level} />
                  </td>
                  <td className="py-1 pr-2">{w.risk_score ?? "-"}</td>
                  <td className="py-1 pr-2">{w.headline ?? ""}</td>
                  <td className="py-1 pr-2 whitespace-nowrap">{formatDateTime(w.last_scan)}</td>
                  <td className="py-1">
                    {w.scan_id ? (
                      <Link href={`/scan/${encodeURIComponent(w.scan_id)}/verdict`} className="text-blue-700 underline">
                        verdict
                      </Link>
                    ) : (
                      "-"
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

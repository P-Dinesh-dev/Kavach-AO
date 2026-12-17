"use client";

import { useEffect, useState } from "react";
import { errorMessage } from "@/lib/api";
import {
  COST_NOTE,
  formatInr,
  formatTokens,
  formatUsd,
  getScanCost,
  plural,
  type ScanCost,
} from "@/lib/costs";

type Loaded = { id: string; cost?: ScanCost; error?: string };

export default function ScanCostCard({ scanId }: { scanId: string }) {
  const [loaded, setLoaded] = useState<Loaded | null>(null);

  useEffect(() => {
    let alive = true;
    getScanCost(scanId).then(
      (cost) => {
        if (alive) setLoaded({ id: scanId, cost });
      },
      (err: unknown) => {
        if (alive) setLoaded({ id: scanId, error: errorMessage(err) });
      },
    );
    return () => {
      alive = false;
    };
  }, [scanId]);

  const current = loaded && loaded.id === scanId ? loaded : null;

  // Errors are shown quietly: the cost card is extra detail, never a blocker for the verdict.
  if (!current) return <p className="text-xs text-slate-500">Working out AI costs...</p>;
  if (current.error || !current.cost) return <p className="text-xs text-slate-500">AI cost details are unavailable right now.</p>;

  const c = current.cost;
  const tokens = c.tokens_in + c.tokens_out;

  return (
    <div className="space-y-2 rounded border border-slate-200 bg-white p-4 text-sm">
      <h2 className="text-base font-semibold">AI cost for this scan</h2>

      {c.calls === 0 ? (
        <p className="text-slate-600">No AI calls recorded for this scan (older scans were not costed).</p>
      ) : (
        <>
          <p>
            This scan: {plural(c.calls, "AI call")}, {formatTokens(tokens)} tokens, ≈ {formatInr(c.cost_inr)} (list price)
          </p>
          {c.pii_redactions > 0 && (
            <p className="text-xs text-slate-600">
              Masked {plural(c.pii_redactions, "personal detail")} before the text was sent to a model.
            </p>
          )}
          {c.unpriced_calls > 0 && (
            <p className="text-xs text-slate-500">
              {plural(c.unpriced_calls, "call")} had no known list price and are not in the total.
            </p>
          )}
          {c.by_model.length > 0 && (
            <details className="text-xs text-slate-700">
              <summary className="cursor-pointer text-slate-600">Per model</summary>
              <div className="mt-2 overflow-x-auto">
                <table className="w-full text-left">
                  <thead className="text-slate-500">
                    <tr>
                      <th className="py-1 pr-3 font-medium">Model</th>
                      <th className="py-1 pr-3 font-medium">Provider</th>
                      <th className="py-1 pr-3 font-medium">Calls</th>
                      <th className="py-1 pr-3 font-medium">Tokens</th>
                      <th className="py-1 font-medium">Cost (list)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {c.by_model.map((m) => (
                      <tr key={`${m.provider}-${m.model}`} className="border-t border-slate-100">
                        <td className="py-1 pr-3 font-mono">{m.model}</td>
                        <td className="py-1 pr-3">{m.provider}</td>
                        <td className="py-1 pr-3">{m.calls}</td>
                        <td className="py-1 pr-3">{formatTokens(m.tokens_in + m.tokens_out)}</td>
                        <td className="py-1">{formatUsd(m.cost_usd)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          )}
        </>
      )}

      <p className="text-xs text-slate-500">{COST_NOTE}</p>
    </div>
  );
}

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
  if (!current) return <p className="text-sm text-mute">Working out AI costs...</p>;
  if (current.error || !current.cost) return <p className="text-sm text-mute">AI cost details are unavailable right now.</p>;

  const c = current.cost;
  const tokens = c.tokens_in + c.tokens_out;

  return (
    <div className="kv-card space-y-4 text-sm">
      <h2 className="kv-label">AI cost for this scan</h2>

      {c.calls === 0 ? (
        <p className="text-mute">No AI calls recorded for this scan (older scans were not costed).</p>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="kv-inset flex flex-col justify-between gap-3 p-4">
              <p className="kv-label">AI calls</p>
              <p className="kv-big text-[34px]">{c.calls}</p>
            </div>
            <div className="kv-inset flex flex-col justify-between gap-3 p-4">
              <p className="kv-label">Tokens</p>
              <p className="kv-big text-[34px]">{formatTokens(tokens)}</p>
            </div>
            <div className="kv-inset flex flex-col justify-between gap-3 p-4">
              <p className="kv-label">≈ Cost (list price)</p>
              <p className="kv-big text-[34px]">{formatInr(c.cost_inr)}</p>
            </div>
          </div>
          {c.pii_redactions > 0 && (
            <p className="text-xs text-mute">
              Masked {plural(c.pii_redactions, "personal detail")} before the text was sent to a model.
            </p>
          )}
          {c.unpriced_calls > 0 && (
            <p className="text-xs text-mute">
              {plural(c.unpriced_calls, "call")} had no known list price and are not in the total.
            </p>
          )}
          {c.by_model.length > 0 && (
            <details className="text-xs">
              <summary className="kv-label cursor-pointer">Per model</summary>
              <div className="mt-3 overflow-x-auto">
                <table className="kv-table">
                  <thead>
                    <tr>
                      <th>Model</th>
                      <th>Provider</th>
                      <th>Calls</th>
                      <th>Tokens</th>
                      <th>Cost (list)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {c.by_model.map((m) => (
                      <tr key={`${m.provider}-${m.model}`}>
                        <td className="font-mono">{m.model}</td>
                        <td>{m.provider}</td>
                        <td>{m.calls}</td>
                        <td>{formatTokens(m.tokens_in + m.tokens_out)}</td>
                        <td>{formatUsd(m.cost_usd)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          )}
        </>
      )}

      <p className="text-xs text-mute">{COST_NOTE}</p>
    </div>
  );
}

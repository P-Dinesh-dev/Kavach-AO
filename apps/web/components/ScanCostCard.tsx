"use client";

import { useEffect, useState } from "react";
import { errorMessage } from "@/lib/api";
import { formatInr, formatTokens, formatUsd, getScanCost, type ScanCost } from "@/lib/costs";
import { useT } from "@/lib/i18n";
import { Stat } from "@/components/ui";

type Loaded = { id: string; cost?: ScanCost; error?: string };

export default function ScanCostCard({ scanId }: { scanId: string }) {
  const t = useT();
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
  if (!current) return <p className="text-[13px] text-mute">{t("costCard.working")}</p>;
  if (current.error || !current.cost) return <p className="text-[13px] text-mute">{t("costCard.unavailable")}</p>;

  const c = current.cost;
  const tokens = c.tokens_in + c.tokens_out;

  return (
    <section className="kv-card flex flex-col gap-4 text-[13px]">
      <h2 className="kv-label">{t("costCard.title")}</h2>

      {c.calls === 0 ? (
        <p className="text-mute">{t("costCard.noCalls")}</p>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-3">
            <Stat label={t("theatreView.stat.aiCalls")} value={c.calls} />
            <Stat label={t("theatreView.stat.tokens")} value={formatTokens(tokens)} />
            <Stat label={t("costCard.cost")} value={formatInr(c.cost_inr)} />
          </div>
          {c.pii_redactions > 0 && (
            <p className="text-[12px] text-mute">
              {c.pii_redactions === 1 ? t("costCard.maskedOne") : t("costCard.maskedMany", { count: c.pii_redactions })}
            </p>
          )}
          {c.unpriced_calls > 0 && (
            <p className="text-[12px] text-mute">
              {c.unpriced_calls === 1 ? t("costCard.unpricedOne") : t("costCard.unpricedMany", { count: c.unpriced_calls })}
            </p>
          )}
          {c.by_model.length > 0 && (
            <details className="text-[12px]">
              <summary className="kv-label cursor-pointer">{t("costCard.perModel")}</summary>
              <div className="mt-3 overflow-x-auto">
                <table className="kv-table min-w-[480px]">
                  <thead>
                    <tr>
                      <th>{t("costCard.th.model")}</th>
                      <th>{t("costCard.th.provider")}</th>
                      <th>{t("costCard.th.calls")}</th>
                      <th>{t("costCard.th.tokens")}</th>
                      <th>{t("costCard.th.cost")}</th>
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

      <p className="text-[12px] text-mute">{t("costCard.note")}</p>
    </section>
  );
}

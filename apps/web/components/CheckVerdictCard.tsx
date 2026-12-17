import { formatDateTime } from "@/lib/format";
import { VERDICT_COPY } from "@/lib/verdicts";
import type { CheckResult } from "@/lib/types";

export default function CheckVerdictCard({ result }: { result: CheckResult }) {
  // Fall back to the "could not decide" copy if the API sends a verdict this build does not know.
  const copy = VERDICT_COPY[result.verdict] ?? VERDICT_COPY.unknown;
  // Red verdicts (hacked, look-alike, dangerous) get the dark hero card; everything else stays light.
  const dangerous = copy.tone === "red";
  const muted = dangerous ? "text-mute-ink" : "text-mute";
  const rule = dangerous ? "border-line-ink" : "border-line";
  const inset = dangerous ? "bg-ink-3" : "bg-paper-2";

  return (
    <article className={`kv-rise flex flex-col gap-5 ${dangerous ? "kv-card-ink" : "kv-card"}`}>
      <header className="space-y-3">
        <p className="kv-label flex items-center gap-2">
          {dangerous && <span className="kv-dot" />}
          Verdict for {result.host}
        </p>
        <h2 className="kv-sentence">{copy.title}</h2>
        <p className={`max-w-2xl text-[13px] leading-relaxed ${muted}`}>{copy.explain(result)}</p>
      </header>

      <div className={`space-y-2 rounded-xl p-4 ${inset}`}>
        <p className="kv-label">What to do</p>
        <p className="text-[13px] leading-relaxed">{copy.action(result)}</p>
      </div>

      {result.reasons.length > 0 && (
        <div className="space-y-3">
          <p className="kv-label">Why we think so</p>
          <ul className="flex flex-col gap-2.5">
            {result.reasons.map((r, i) => (
              <li key={`${i}-${r}`} className="kv-check text-[13px] leading-relaxed">
                <i>✓</i>
                <span>{r}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {result.on_watchlist && <p className="text-sm font-medium text-signal">This domain is on the Kavach watchlist.</p>}

      <dl className={`grid grid-cols-1 gap-x-6 gap-y-4 border-t pt-5 md:grid-cols-2 ${rule}`}>
        <div className="space-y-1">
          <dt className="kv-label">Final address after redirects</dt>
          <dd className="break-all font-mono text-[12px]">{result.quick.final_url || "-"}</dd>
        </div>
        <div className="space-y-1">
          <dt className="kv-label">Page title</dt>
          <dd className="text-[13px]">{result.quick.title || "-"}</dd>
        </div>
        <div className="space-y-1">
          <dt className="kv-label">HTTP status</dt>
          <dd className="font-mono text-[13px]">{result.quick.status ?? "no response"}</dd>
        </div>
        <div className="space-y-1">
          <dt className="kv-label">Checked at</dt>
          <dd className="font-mono text-[13px]">{formatDateTime(result.checked_at)}</dd>
        </div>
      </dl>
    </article>
  );
}

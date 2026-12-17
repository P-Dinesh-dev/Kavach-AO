import { formatDateTime } from "@/lib/v1/format";
import { TONE_CLASS, VERDICT_COPY } from "@/lib/v1/verdicts";
import type { CheckResult } from "@/lib/types";

export default function CheckVerdictCard({ result }: { result: CheckResult }) {
  // Fall back to the "could not decide" copy if the API sends a verdict this build does not know.
  const copy = VERDICT_COPY[result.verdict] ?? VERDICT_COPY.unknown;

  return (
    <article className={`space-y-4 rounded-lg border-2 p-5 ${TONE_CLASS[copy.tone]}`}>
      <header className="space-y-1">
        <p className="text-xs uppercase tracking-wide opacity-75">Verdict for {result.host}</p>
        <h2 className="text-2xl font-bold">{copy.title}</h2>
      </header>

      <p className="text-base">{copy.explain(result)}</p>

      <div className="rounded bg-white/70 p-3 text-sm">
        <p className="font-semibold">What to do</p>
        <p>{copy.action(result)}</p>
      </div>

      {result.reasons.length > 0 && (
        <div className="text-sm">
          <p className="font-semibold">Why we think so</p>
          <ul className="ml-5 list-disc space-y-1">
            {result.reasons.map((r, i) => (
              <li key={`${i}-${r}`}>{r}</li>
            ))}
          </ul>
        </div>
      )}

      {result.on_watchlist && (
        <p className="text-sm font-medium">This domain is on the Kavach watchlist.</p>
      )}

      <dl className="grid grid-cols-1 gap-2 text-xs opacity-90 md:grid-cols-2">
        <div>
          <dt className="font-semibold">Final address after redirects</dt>
          <dd className="break-all font-mono">{result.quick.final_url || "-"}</dd>
        </div>
        <div>
          <dt className="font-semibold">Page title</dt>
          <dd>{result.quick.title || "-"}</dd>
        </div>
        <div>
          <dt className="font-semibold">HTTP status</dt>
          <dd>{result.quick.status ?? "no response"}</dd>
        </div>
        <div>
          <dt className="font-semibold">Checked at</dt>
          <dd>{formatDateTime(result.checked_at)}</dd>
        </div>
      </dl>
    </article>
  );
}

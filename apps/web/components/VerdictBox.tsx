import Link from "next/link";
import AlertBanner from "@/components/AlertBanner";
import { Ring } from "@/components/ui";
import { levelClass } from "@/lib/format";
import { levelName, useT, type MessageKey } from "@/lib/i18n";
import type { AlertLevel } from "@/lib/alerts";
import type { Level, Verdict } from "@/lib/types";

/** The site host as written in the scan target ("https://www.x.gov.in/a" -> "www.x.gov.in"). */
function hostOf(target: string): string {
  return target.trim().replace(/^https?:\/\//i, "").split(/[/?#]/)[0] ?? "";
}

/** The headline with the site host wrapped in a signal highlight wherever it appears. */
function highlight(headline: string, host: string) {
  if (!host) return headline;
  const parts = headline.split(host);
  if (parts.length === 1) return headline;
  return parts.flatMap((part, i) =>
    i === 0 ? [part] : [<mark key={`host-${i}`} className="kv-mark">{host}</mark>, part],
  );
}

const ALERT: Record<Level, AlertLevel> = { red: "danger", amber: "warning", green: "ok", unknown: "warning" };
const ALERT_TEXT: Record<Level, MessageKey> = {
  red: "alerts.dangerText",
  amber: "alerts.warningText",
  green: "alerts.okText",
  unknown: "alerts.warningText",
};

export default function VerdictBox({ scanId, verdict }: { scanId: string; verdict: Verdict }) {
  const t = useT();
  const level = verdict.level;
  return (
    <div className="kv-card-ink flex flex-col gap-6">
      <AlertBanner
        level={ALERT[level]}
        text={t(ALERT_TEXT[level])}
        speakKey={`verdict:${scanId}:${level}`}
      />
      <div className="flex flex-col gap-6 md:flex-row md:items-end md:justify-between">
        <div className="min-w-0 space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <span className="kv-label">{t("verdict.label")}</span>
            <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 font-mono text-[10.5px] font-medium uppercase tracking-[0.08em] ring-1 ring-inset ${levelClass(level)}`}>
              {levelName(t, level)}
            </span>
          </div>
          <h2 className="kv-sentence max-w-2xl break-words text-paper">{highlight(verdict.headline, hostOf(verdict.target))}</h2>
        </div>
        <div className="flex flex-none flex-wrap items-center gap-5">
          <Ring value={verdict.risk_score} size={96} label={verdict.risk_score} />
          <div className="space-y-3">
            <p className="kv-label">{t("verdict.riskOf100")}</p>
            <Link href={`/scan/${encodeURIComponent(scanId)}/verdict`} className="kv-btn kv-btn-paper">
              {t("verdict.openPage")}
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}

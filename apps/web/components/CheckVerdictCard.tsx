import AlertBanner from "@/components/AlertBanner";
import { formatDateTimeIn, useLang, useT, type TFunction } from "@/lib/i18n";
import type { AlertLevel } from "@/lib/alerts";
import type { CheckResult, CheckVerdict } from "@/lib/types";

type Tone = "red" | "amber" | "green";

const TONE: Record<CheckVerdict, Tone> = {
  compromised: "red",
  lookalike: "red",
  dangerous: "red",
  official: "green",
  unknown: "amber",
  no_known_issues: "green",
};

const ALERT: Record<Tone, AlertLevel> = { red: "danger", amber: "warning", green: "ok" };

/** Translated title, explanation and advice for a verdict. Unknown verdicts fall back to "could not decide". */
function copyFor(t: TFunction, r: CheckResult): { title: string; explain: string; action: string } {
  switch (r.verdict) {
    case "compromised":
      return {
        title: t("verdict.compromised.title"),
        explain: t("verdict.compromised.explain"),
        action: t("verdict.compromised.action"),
      };
    case "lookalike":
      return {
        title: t("verdict.lookalike.title"),
        explain: t("verdict.lookalike.explain", { host: r.host }),
        action: r.lookalike_of
          ? t("verdict.lookalike.actionOf", { real: r.lookalike_of })
          : t("verdict.lookalike.action"),
      };
    case "dangerous":
      return {
        title: t("verdict.dangerous.title"),
        explain:
          r.safe_browsing.threats.length > 0
            ? t("verdict.dangerous.explainThreats", { threats: r.safe_browsing.threats.join(", ") })
            : t("verdict.dangerous.explain"),
        action: t("verdict.dangerous.action"),
      };
    case "official":
      return {
        title: t("verdict.official.title"),
        explain: t("verdict.official.explain", { host: r.host }),
        action: t("verdict.official.action"),
      };
    case "no_known_issues":
      return {
        title: t("verdict.no_known_issues.title"),
        explain: t("verdict.no_known_issues.explain"),
        action: t("verdict.no_known_issues.action"),
      };
    default:
      return {
        title: t("verdict.unknown.title"),
        explain: t("verdict.unknown.explain"),
        action: t("verdict.unknown.action"),
      };
  }
}

export default function CheckVerdictCard({ result }: { result: CheckResult }) {
  const t = useT();
  const [lang] = useLang();
  const tone: Tone = TONE[result.verdict] ?? "amber";
  const copy = copyFor(t, result);
  // Red verdicts (hacked, look-alike, dangerous) get the dark hero card; everything else stays light.
  const dangerous = tone === "red";
  const muted = dangerous ? "text-mute-ink" : "text-mute";
  const rule = dangerous ? "border-line-ink" : "border-line";
  const inset = dangerous ? "bg-ink-3" : "bg-paper-2";

  return (
    <article className={`kv-rise flex flex-col gap-5 ${dangerous ? "kv-card-ink" : "kv-card"}`}>
      <AlertBanner
        level={ALERT[tone]}
        text={`${copy.title}. ${copy.action}`}
        speakKey={`check:${result.url}:${result.checked_at}`}
      />

      <header className="space-y-3">
        <p className="kv-label flex items-center gap-2">
          {dangerous && <span className="kv-dot" aria-hidden="true" />}
          {t("check.verdictFor", { host: result.host })}
        </p>
        <h2 className="kv-sentence break-words">{copy.title}</h2>
        <p className={`max-w-2xl text-[13px] leading-relaxed ${muted}`}>{copy.explain}</p>
      </header>

      <div className={`space-y-2 rounded-xl p-4 ${inset}`}>
        <p className="kv-label">{t("check.whatToDo")}</p>
        <p className="text-[13px] leading-relaxed">{copy.action}</p>
      </div>

      {result.reasons.length > 0 && (
        <div className="space-y-3">
          <p className="kv-label">{t("check.whyWeThink")}</p>
          <ul className="flex flex-col gap-2.5">
            {result.reasons.map((r, i) => (
              <li key={`${i}-${r}`} className="kv-check text-[13px] leading-relaxed">
                <i aria-hidden="true">✓</i>
                <span className="min-w-0 break-words">{r}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {result.on_watchlist && <p className="text-sm font-medium text-signal">{t("check.onWatchlist")}</p>}

      <dl className={`grid grid-cols-1 gap-x-6 gap-y-4 border-t pt-5 md:grid-cols-2 ${rule}`}>
        <div className="min-w-0 space-y-1">
          <dt className="kv-label">{t("check.finalUrl")}</dt>
          <dd className="break-all font-mono text-[12px]">{result.quick.final_url || "-"}</dd>
        </div>
        <div className="min-w-0 space-y-1">
          <dt className="kv-label">{t("check.pageTitle")}</dt>
          <dd className="break-words text-[13px]">{result.quick.title || "-"}</dd>
        </div>
        <div className="space-y-1">
          <dt className="kv-label">{t("check.httpStatus")}</dt>
          <dd className="font-mono text-[13px]">{result.quick.status ?? t("check.noResponse")}</dd>
        </div>
        <div className="space-y-1">
          <dt className="kv-label">{t("check.checkedAt")}</dt>
          <dd className="font-mono text-[13px]">{formatDateTimeIn(result.checked_at, lang)}</dd>
        </div>
      </dl>
    </article>
  );
}

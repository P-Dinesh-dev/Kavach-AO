"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Empty, Notice, PageHead, Ring, Row, Section, initials } from "@/components/ui";
import { errorMessage, getLookalikes } from "@/lib/api";
import { formatDateTimeIn, useLang, useT } from "@/lib/i18n";
import { cleanDomain, similarityPercent, startTwins } from "@/lib/twins";
import type { LookalikeRow } from "@/lib/types";

// A look-alike reads as likely phishing when its verdict says so, or it copies the name very closely.
function isLikelyPhishing(r: LookalikeRow): boolean {
  // Only the agent's own verdict decides this; similarity alone is not evidence of phishing.
  return /phish|spoof|fake/i.test(r.verdict ?? "");
}

export default function TwinsPage() {
  const t = useT();
  const [lang] = useLang();
  const [rows, setRows] = useState<LookalikeRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [domain, setDomain] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [scanId, setScanId] = useState<string | null>(null);

  const loadRows = useCallback(() => {
    return getLookalikes()
      .then((list) => {
        setRows(list);
        setError(null);
      })
      .catch((err: unknown) => setError(errorMessage(err)));
  }, []);

  useEffect(() => {
    let alive = true;
    getLookalikes()
      .then((list) => {
        if (alive) setRows(list);
      })
      .catch((err: unknown) => {
        if (alive) setError(errorMessage(err));
      });
    return () => {
      alive = false;
    };
  }, []);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const host = cleanDomain(domain);
    if (!host) {
      setFormError(t("twins.needDomain"));
      return;
    }
    setBusy(true);
    setFormError(null);
    setScanId(null);
    try {
      const res = await startTwins(host);
      setScanId(res.scan_id);
      setDomain(host);
    } catch (err) {
      setFormError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-w-0 space-y-6">
      <PageHead eyebrow={t("twins.eyebrow")} title={t("twins.title")} lede={t("twins.lede")} />

      <form onSubmit={onSubmit} className="kv-card kv-rise grid gap-3 md:grid-cols-[1fr_auto] md:items-end">
        <label className="block min-w-0 space-y-2">
          <span className="kv-label block">{t("twins.formLabel")}</span>
          <input
            value={domain}
            onChange={(e) => setDomain(e.target.value)}
            placeholder="example.gov.in"
            className="kv-input min-w-0 break-all font-mono"
          />
        </label>
        <button type="submit" disabled={busy} className="kv-btn kv-btn-signal">
          {busy ? t("twins.starting") : t("twins.start")}
        </button>
        {formError && <p className="text-[13px] text-signal md:col-span-2">{formError}</p>}
        {scanId && (
          <p className="text-[13px] text-ok-ink md:col-span-2">
            {t("twins.started")}{" "}
            <Link href={`/scan/${encodeURIComponent(scanId)}`} className="kv-link">
              {t("twins.follow")}
            </Link>
          </p>
        )}
      </form>

      <Section
        label={t("twins.resultsLabel")}
        title={t("twins.resultsTitle")}
        aside={
          <button type="button" onClick={() => void loadRows()} className="kv-btn kv-btn-ghost kv-btn-sm">
            {t("twins.refresh")}
          </button>
        }
      >
        {error && <Notice>{t("common.apiOffline", { error })}</Notice>}
        {!error && rows === null && <p className="kv-label">{t("twins.loading")}</p>}
        {rows && rows.length === 0 && <Empty>{t("twins.empty")}</Empty>}

        {rows && rows.length > 0 && (
          <ul className="flex min-w-0 flex-col gap-2">
            {rows.map((r) => {
              const likely = isLikelyPhishing(r);
              const score = typeof r.similarity === "number" ? similarityPercent(r.similarity) : null;
              const age =
                r.age_days == null
                  ? t("twins.ageUnknown")
                  : r.age_days === 1
                    ? t("twins.dayOne")
                    : t("twins.dayMany", { count: r.age_days });
              return (
                <li key={r.domain} className="min-w-0 space-y-1.5">
                  <Row
                    avatar={initials(r.domain)}
                    title={r.domain}
                    meta={`${t("twins.resembles", { domain: r.resembles })} · ${age}`}
                    figure={score === null ? "-" : <Ring value={score} size={48} label={`${score}%`} />}
                    sub={t("twins.firstSeen", { date: formatDateTimeIn(r.first_seen, lang) })}
                  />
                  <p className={`break-words px-3 text-[13px] ${likely ? "font-medium text-signal" : "text-mute"}`}>
                    {r.verdict || "-"}
                  </p>
                </li>
              );
            })}
          </ul>
        )}
      </Section>
    </div>
  );
}

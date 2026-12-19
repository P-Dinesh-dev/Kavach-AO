"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { LevelBadge } from "@/components/Badges";
import OwnershipPanel from "@/components/OwnershipPanel";
import { Empty, Notice, PageHead, Ring, Row, Spark, Stat, initials } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTimeIn, useLang, useT } from "@/lib/i18n";
import { listWatchRows, recheckDomain, setReported, type WatchRow } from "@/lib/watchlist";

function WatchRowView({ row, onChange }: { row: WatchRow; onChange: (r: WatchRow) => void }) {
  const t = useT();
  const [lang] = useLang();
  const [busy, setBusy] = useState<"report" | "recheck" | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [scanId, setScanId] = useState<string | null>(null);
  const [showOwner, setShowOwner] = useState(false);

  const reportedOn = row.reported_to_certin ?? null;
  const cleanOnRecheck = row.still_compromised === false;

  async function onReport(reported: boolean) {
    setBusy("report");
    setActionError(null);
    try {
      const updated = await setReported(row.domain, reported);
      onChange({ ...row, ...updated });
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function onRecheck() {
    setBusy("recheck");
    setActionError(null);
    try {
      const { scan_id } = await recheckDomain(row.domain);
      setScanId(scan_id);
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <article className="kv-card flex flex-1 flex-col gap-4">
        <Row
          avatar={initials(row.domain)}
          title={row.domain}
          meta={t("watchlist.lastScan", { date: formatDateTimeIn(row.last_scan, lang) })}
          figure={
            <span className="flex items-center gap-2">
              <span className="kv-label">{t("watchlist.risk")}</span>
              <Ring value={row.risk_score ?? 0} size={48} label={row.risk_score ?? "-"} />
            </span>
          }
        />

        <div className="flex flex-wrap items-center gap-2">
          <LevelBadge level={row.level} />
          {row.verified_owner && <span className="kv-chip text-ok-ink">{t("watchlist.ownerVerified")}</span>}
        </div>

        <div className="space-y-2">
          <p className="text-[14px] leading-relaxed text-ink">{row.headline ?? ""}</p>
          {cleanOnRecheck && (
            <p className="text-[12.5px] text-ok-ink">
              {t("watchlist.cleanOnRecheck")}
              {row.notes ? <span className="block text-mute">{row.notes}</span> : null}
            </p>
          )}
          <p className="text-[12.5px] text-mute">
            {row.scan_id ? (
              <Link href={`/scan/${encodeURIComponent(row.scan_id)}/verdict`} className="kv-link">
                {t("watchlist.verdict")}
              </Link>
            ) : (
              "-"
            )}
          </p>
        </div>

        <div className="mt-auto flex flex-wrap items-center gap-2 border-t border-line pt-4">
          {/* Reporting to CERT-In */}
          {reportedOn ? (
            <span className="flex flex-wrap items-center gap-2 text-[12.5px] text-mute">
              {t("watchlist.reportedOn", { date: formatDateTimeIn(reportedOn, lang) })}
              <button
                type="button"
                onClick={() => onReport(false)}
                disabled={busy !== null}
                className="kv-btn kv-btn-ghost kv-btn-sm"
              >
                {t("watchlist.undo")}
              </button>
            </span>
          ) : (
            <button
              type="button"
              onClick={() => onReport(true)}
              disabled={busy !== null}
              className="kv-btn kv-btn-ghost kv-btn-sm"
            >
              {busy === "report" ? t("watchlist.saving") : t("watchlist.markReported")}
            </button>
          )}

          {/* Re-check */}
          {scanId ? (
            <Link href={`/scan/${encodeURIComponent(scanId)}`} className="kv-btn kv-btn-ghost kv-btn-sm">
              {t("watchlist.scanStarted")}
            </Link>
          ) : (
            <button
              type="button"
              onClick={onRecheck}
              disabled={busy !== null}
              className="kv-btn kv-btn-ghost kv-btn-sm"
            >
              {busy === "recheck" ? t("watchlist.starting") : t("watchlist.recheck")}
            </button>
          )}

          {/* Owner */}
          {!row.verified_owner && (
            <button
              type="button"
              onClick={() => setShowOwner((v) => !v)}
              aria-expanded={showOwner}
              className="kv-btn kv-btn-ghost kv-btn-sm"
            >
              {showOwner ? t("watchlist.hideOwner") : t("watchlist.owner")}
            </button>
          )}
        </div>

        <p className="text-[12.5px] text-mute">
          {t("watchlist.cleaned")}{" "}
          <Link href="/guide" className="kv-link">
            {t("watchlist.cleanGuide")}
          </Link>
        </p>

        {actionError && <p className="text-[13px] text-signal">{actionError}</p>}
      </article>

      {showOwner && !row.verified_owner && (
        <OwnershipPanel domain={row.domain} onVerified={() => onChange({ ...row, verified_owner: true })} />
      )}
    </div>
  );
}

export default function WatchlistPage() {
  const t = useT();
  const [items, setItems] = useState<WatchRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    listWatchRows()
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

  function replaceRow(index: number, next: WatchRow) {
    setItems((prev) => (prev ? prev.map((r, i) => (i === index ? next : r)) : prev));
  }

  // Bento figures, derived from the watchlist rows.
  const reportedCount = items?.filter((r) => r.reported_to_certin).length ?? 0;
  const redCount = items?.filter((r) => r.level === "red").length ?? 0;

  return (
    <div className="space-y-6">
      <PageHead
        eyebrow={t("watchlist.eyebrow")}
        title={t("watchlist.title")}
        lede={t("watchlist.lede")}
      />

      {error && <Notice>{t("common.apiOffline", { error })}</Notice>}
      {!error && items === null && <p className="kv-label">{t("watchlist.loading")}</p>}
      {items && items.length === 0 && <Empty>{t("watchlist.empty")}</Empty>}

      {items && items.length > 0 && (
        <>
          <div className="kv-rise grid gap-3.5 md:grid-cols-4">
            <Stat
              tone="ink"
              className="md:col-span-2 md:min-h-[190px]"
              label={t("watchlist.sitesWatched")}
              value={items.length}
              note={t("watchlist.sitesNote")}
            >
              <Spark values={items.map((r) => r.risk_score ?? 0)} height={110} />
            </Stat>
            <Stat label={t("watchlist.reported")} value={reportedCount} note={t("watchlist.reportedNote")} />
            <Stat label={t("watchlist.red")} value={redCount} tone={redCount > 0 ? "signal" : "light"} note={t("watchlist.redNote")} />
          </div>

          <div className="grid gap-3.5 lg:grid-cols-2">
            {items.map((w, i) => (
              <WatchRowView key={`${w.domain}-${i}`} row={w} onChange={(next) => replaceRow(i, next)} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}

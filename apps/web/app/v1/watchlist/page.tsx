"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { LevelBadge } from "@/components/v1/Badges";
import OwnershipPanel from "@/components/v1/OwnershipPanel";
import { Empty, Notice, PageHead } from "@/components/v1/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/v1/format";
import { listWatchRows, recheckDomain, setReported, type WatchRow } from "@/lib/watchlist";

function WatchRowView({ row, onChange }: { row: WatchRow; onChange: (r: WatchRow) => void }) {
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
    <div className="space-y-3">
      <article className="kv-card space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 space-y-3">
            <p className="kv-h3 break-all font-mono">{row.domain}</p>
            <div className="flex flex-wrap items-center gap-2">
              <LevelBadge level={row.level} />
              {row.verified_owner && <span className="kv-chip text-ok">Owner: verified</span>}
            </div>
          </div>
          <div className="text-right">
            <p className="kv-label">Risk</p>
            <p className={`kv-big ${row.level === "red" ? "text-signal" : ""}`}>{row.risk_score ?? "-"}</p>
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1">
            <p className="kv-label">Headline</p>
            <p className="text-[14px] leading-relaxed text-ink">{row.headline ?? ""}</p>
            {cleanOnRecheck && (
              <p className="pt-1 text-[12.5px] text-ok">
                Clean on re-check
                {row.notes ? <span className="block text-mute">{row.notes}</span> : null}
              </p>
            )}
          </div>
          <div className="space-y-1">
            <p className="kv-label">Last scan</p>
            <p className="text-[14px] text-ink">{formatDateTime(row.last_scan)}</p>
            <p className="pt-1 text-[12.5px] text-mute">
              {row.scan_id ? (
                <Link href={`/scan/${encodeURIComponent(row.scan_id)}/verdict`} className="kv-link">
                  verdict
                </Link>
              ) : (
                "-"
              )}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4">
          {/* Reporting to CERT-In */}
          {reportedOn ? (
            <span className="flex flex-wrap items-center gap-2 text-[12.5px] text-mute">
              Reported on {reportedOn}
              <button
                type="button"
                onClick={() => onReport(false)}
                disabled={busy !== null}
                className="kv-btn kv-btn-ghost kv-btn-sm"
              >
                Undo
              </button>
            </span>
          ) : (
            <button
              type="button"
              onClick={() => onReport(true)}
              disabled={busy !== null}
              className="kv-btn kv-btn-ghost kv-btn-sm"
            >
              {busy === "report" ? "Saving..." : "Mark as reported"}
            </button>
          )}

          {/* Re-check */}
          {scanId ? (
            <Link href={`/scan/${encodeURIComponent(scanId)}`} className="kv-btn kv-btn-ghost kv-btn-sm">
              Scan started
            </Link>
          ) : (
            <button
              type="button"
              onClick={onRecheck}
              disabled={busy !== null}
              className="kv-btn kv-btn-ghost kv-btn-sm"
            >
              {busy === "recheck" ? "Starting..." : "Re-check now"}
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
              {showOwner ? "Hide owner verification" : "Owner verification"}
            </button>
          )}
        </div>

        <p className="text-[12.5px] text-mute">
          Cleaned?{" "}
          <Link href="/guide" className="kv-link">
            See how to clean a hacked site
          </Link>
        </p>

        {actionError && <p className="text-sm text-signal">{actionError}</p>}
      </article>

      {showOwner && !row.verified_owner && (
        <OwnershipPanel domain={row.domain} onVerified={() => onChange({ ...row, verified_owner: true })} />
      )}
    </div>
  );
}

export default function WatchlistPage() {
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

  return (
    <div className="space-y-8">
      <PageHead
        eyebrow="Watchlist"
        title="Red sites, kept for follow-up"
        lede="Sites confirmed as red, kept for follow-up. Mark a site as reported once you have told its IT team or CERT-In, then re-check it after cleaning."
      />

      {error && <Notice>API offline or unreachable: {error}</Notice>}
      {!error && items === null && <p className="kv-label">Loading...</p>}
      {items && items.length === 0 && <Empty>The watchlist is empty.</Empty>}

      {items && items.length > 0 && (
        <div className="grid gap-4">
          {items.map((w, i) => (
            <WatchRowView key={`${w.domain}-${i}`} row={w} onChange={(next) => replaceRow(i, next)} />
          ))}
        </div>
      )}
    </div>
  );
}

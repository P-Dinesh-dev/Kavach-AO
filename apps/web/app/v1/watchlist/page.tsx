"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { LevelBadge } from "@/components/v1/Badges";
import OwnershipPanel from "@/components/v1/OwnershipPanel";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/v1/format";
import { listWatchRows, recheckDomain, setReported, type WatchRow } from "@/lib/watchlist";

const COLUMNS = 7;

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
    <>
      <tr className="border-b border-slate-100 align-top">
        <td className="py-1 pr-2 break-all">{row.domain}</td>
        <td className="py-1 pr-2">
          <LevelBadge level={row.level} />
          {cleanOnRecheck && (
            <span className="mt-1 block text-xs text-green-800">
              Clean on re-check
              {row.notes ? <span className="block text-slate-500">{row.notes}</span> : null}
            </span>
          )}
        </td>
        <td className="py-1 pr-2">{row.risk_score ?? "-"}</td>
        <td className="py-1 pr-2">{row.headline ?? ""}</td>
        <td className="py-1 pr-2 whitespace-nowrap">{formatDateTime(row.last_scan)}</td>
        <td className="py-1 pr-2">
          {row.scan_id ? (
            <Link href={`/scan/${encodeURIComponent(row.scan_id)}/verdict`} className="text-blue-700 underline">
              verdict
            </Link>
          ) : (
            "-"
          )}
        </td>
        <td className="py-1 space-y-2 text-xs">
          {/* Reporting to CERT-In */}
          <div>
            {reportedOn ? (
              <span className="text-slate-700">
                Reported on {reportedOn}{" "}
                <button
                  type="button"
                  onClick={() => onReport(false)}
                  disabled={busy !== null}
                  className="text-blue-700 underline disabled:opacity-50"
                >
                  Undo
                </button>
              </span>
            ) : (
              <button
                type="button"
                onClick={() => onReport(true)}
                disabled={busy !== null}
                className="rounded border border-slate-300 px-2 py-1 text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                {busy === "report" ? "Saving..." : "Mark as reported"}
              </button>
            )}
          </div>

          {/* Re-check */}
          <div>
            {scanId ? (
              <Link href={`/scan/${encodeURIComponent(scanId)}`} className="text-blue-700 underline">
                Scan started
              </Link>
            ) : (
              <button
                type="button"
                onClick={onRecheck}
                disabled={busy !== null}
                className="rounded border border-slate-300 px-2 py-1 text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                {busy === "recheck" ? "Starting..." : "Re-check now"}
              </button>
            )}
          </div>

          {/* Cleaning hint */}
          <div className="text-slate-500">
            Cleaned?{" "}
            <Link href="/guide" className="text-blue-700 underline">
              See how to clean a hacked site
            </Link>
          </div>

          {/* Owner */}
          <div>
            {row.verified_owner ? (
              <span className="inline-block rounded bg-green-100 px-2 py-0.5 font-medium text-green-800 ring-1 ring-inset ring-green-300">
                Owner: verified
              </span>
            ) : (
              <button
                type="button"
                onClick={() => setShowOwner((v) => !v)}
                aria-expanded={showOwner}
                className="rounded border border-slate-300 px-2 py-1 text-slate-700 hover:bg-slate-50"
              >
                {showOwner ? "Hide owner verification" : "Owner verification"}
              </button>
            )}
          </div>

          {actionError && <p className="text-red-700">{actionError}</p>}
        </td>
      </tr>
      {showOwner && !row.verified_owner && (
        <tr className="border-b border-slate-100">
          <td colSpan={COLUMNS} className="py-2">
            <OwnershipPanel domain={row.domain} onVerified={() => onChange({ ...row, verified_owner: true })} />
          </td>
        </tr>
      )}
    </>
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
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Watchlist</h1>
      <p className="text-sm text-slate-600">
        Sites confirmed as red, kept for follow-up. Mark a site as reported once you have told its IT team or
        CERT-In, then re-check it after cleaning.
      </p>

      {error && <p className="text-sm text-amber-800">API offline or unreachable: {error}</p>}
      {!error && items === null && <p className="text-sm text-slate-500">Loading...</p>}
      {items && items.length === 0 && <p className="text-sm text-slate-400">The watchlist is empty.</p>}

      {items && items.length > 0 && (
        <div className="overflow-x-auto rounded border border-slate-200 bg-white p-3">
          <table className="w-full border-collapse text-sm">
            <thead>
              <tr className="border-b border-slate-200 text-left text-xs text-slate-500">
                <th className="py-1 pr-2">Domain</th>
                <th className="py-1 pr-2">Level</th>
                <th className="py-1 pr-2">Risk</th>
                <th className="py-1 pr-2">Headline</th>
                <th className="py-1 pr-2">Last scan</th>
                <th className="py-1 pr-2">Scan</th>
                <th className="py-1">Actions</th>
              </tr>
            </thead>
            <tbody>
              {items.map((w, i) => (
                <WatchRowView key={`${w.domain}-${i}`} row={w} onChange={(next) => replaceRow(i, next)} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

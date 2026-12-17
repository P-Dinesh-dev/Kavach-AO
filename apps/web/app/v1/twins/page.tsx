"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { errorMessage, getLookalikes } from "@/lib/api";
import { formatDateTime } from "@/lib/v1/format";
import { cleanDomain, similarityPercent, startTwins } from "@/lib/twins";
import type { LookalikeRow } from "@/lib/types";

export default function TwinsPage() {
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
      setFormError("Enter a domain, for example example.gov.in.");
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
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold">Lookalikes</h1>
        <p className="text-sm text-slate-600">Look-alike domains copy an official site&rsquo;s name to fool people.</p>
      </div>

      <form onSubmit={onSubmit} className="max-w-xl space-y-3 rounded border border-slate-200 bg-white p-4">
        <label className="block text-sm">
          <span className="mb-1 block font-medium">Check look-alikes for a site</span>
          <input
            value={domain}
            onChange={(e) => setDomain(e.target.value)}
            placeholder="example.gov.in"
            className="w-full rounded border border-slate-300 p-2 text-sm"
          />
        </label>
        <button
          type="submit"
          disabled={busy}
          className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          {busy ? "Starting..." : "Start Twin Hunter"}
        </button>
        {formError && <p className="text-sm text-red-700">{formError}</p>}
        {scanId && (
          <p className="text-sm text-emerald-800">
            Started. <Link href={`/scan/${encodeURIComponent(scanId)}`} className="underline">Follow the run</Link>.
          </p>
        )}
      </form>

      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">Found so far</h2>
          <button
            type="button"
            onClick={() => void loadRows()}
            className="rounded border border-slate-300 px-3 py-1 text-sm text-slate-700 hover:bg-slate-50"
          >
            Refresh
          </button>
        </div>

        {error && <p className="text-sm text-amber-800">API offline or unreachable: {error}</p>}
        {!error && rows === null && <p className="text-sm text-slate-500">Loading...</p>}
        {rows && rows.length === 0 && <p className="text-sm text-slate-400">No look-alike domains found yet.</p>}

        {rows && rows.length > 0 && (
          <div className="overflow-x-auto rounded border border-slate-200 bg-white p-3">
            <table className="w-full border-collapse text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-left text-xs text-slate-500">
                  <th className="py-1 pr-2">Domain</th>
                  <th className="py-1 pr-2">Looks like</th>
                  <th className="py-1 pr-2">Similarity</th>
                  <th className="py-1 pr-2">Age</th>
                  <th className="py-1 pr-2">Verdict</th>
                  <th className="py-1">First seen</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.domain} className="border-b border-slate-100 align-top">
                    <td className="py-1 pr-2 break-all font-mono">{r.domain}</td>
                    <td className="py-1 pr-2 break-all font-mono">{r.resembles}</td>
                    <td className="py-1 pr-2 whitespace-nowrap">
                      {typeof r.similarity === "number" ? `${similarityPercent(r.similarity)}%` : "-"}
                    </td>
                    <td className="py-1 pr-2 whitespace-nowrap">
                      {r.age_days == null ? "-" : `${r.age_days} day${r.age_days === 1 ? "" : "s"}`}
                    </td>
                    <td className="py-1 pr-2">{r.verdict || "-"}</td>
                    <td className="py-1 whitespace-nowrap">{formatDateTime(r.first_seen)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

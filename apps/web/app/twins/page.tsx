"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Empty, Notice, PageHead, Ring, Row, Section, initials } from "@/components/ui";
import { errorMessage, getLookalikes } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { cleanDomain, similarityPercent, startTwins } from "@/lib/twins";
import type { LookalikeRow } from "@/lib/types";

// A look-alike reads as likely phishing when its verdict says so, or it copies the name very closely.
function isLikelyPhishing(r: LookalikeRow): boolean {
  // Only the agent's own verdict decides this; similarity alone is not evidence of phishing.
  return /phish|spoof|fake/i.test(r.verdict ?? "");
}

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
      <PageHead
        eyebrow="Lookalikes"
        title="Domains copying official sites"
        lede="Look-alike domains copy an official site’s name to fool people."
      />

      <form onSubmit={onSubmit} className="kv-card kv-rise grid gap-3 md:grid-cols-[1fr_auto] md:items-end">
        <label className="block space-y-2">
          <span className="kv-label block">Check look-alikes for a site</span>
          <input
            value={domain}
            onChange={(e) => setDomain(e.target.value)}
            placeholder="example.gov.in"
            className="kv-input font-mono"
          />
        </label>
        <button type="submit" disabled={busy} className="kv-btn kv-btn-signal">
          {busy ? "Starting..." : "Start Twin Hunter"}
        </button>
        {formError && <p className="text-[13px] text-signal md:col-span-2">{formError}</p>}
        {scanId && (
          <p className="text-[13px] text-ok md:col-span-2">
            Started. <Link href={`/scan/${encodeURIComponent(scanId)}`} className="kv-link">Follow the run</Link>.
          </p>
        )}
      </form>

      <Section
        label="Results"
        title="Found so far"
        aside={
          <button type="button" onClick={() => void loadRows()} className="kv-btn kv-btn-ghost kv-btn-sm">
            Refresh
          </button>
        }
      >
        {error && <Notice>API offline or unreachable: {error}</Notice>}
        {!error && rows === null && <p className="kv-label">Loading...</p>}
        {rows && rows.length === 0 && <Empty>No look-alike domains found yet.</Empty>}

        {rows && rows.length > 0 && (
          <ul className="flex flex-col gap-2">
            {rows.map((r) => {
              const likely = isLikelyPhishing(r);
              const score = typeof r.similarity === "number" ? similarityPercent(r.similarity) : null;
              return (
                <li key={r.domain} className="space-y-1.5">
                  <Row
                    avatar={initials(r.domain)}
                    title={r.domain}
                    meta={`RESEMBLES ${r.resembles} · ${
                      r.age_days == null ? "age -" : `${r.age_days} day${r.age_days === 1 ? "" : "s"} old`
                    }`}
                    figure={score === null ? "-" : <Ring value={score} size={48} label={`${score}%`} />}
                    sub={`first seen ${formatDateTime(r.first_seen)}`}
                  />
                  <p className={`px-3 text-[13px] ${likely ? "font-medium text-signal" : "text-mute"}`}>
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

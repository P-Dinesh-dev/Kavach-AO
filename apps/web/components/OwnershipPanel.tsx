"use client";

import { useEffect, useState } from "react";
import { errorMessage } from "@/lib/api";
import { getOwnership, verifyOwnership, type Ownership, type VerifyResult } from "@/lib/watchlist";

function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);

  async function onCopy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard can be blocked by the browser. The text is still on screen to select by hand.
    }
  }

  return (
    <button
      type="button"
      onClick={onCopy}
      className="rounded border border-slate-300 px-2 py-1 text-xs text-slate-700 hover:bg-slate-50"
      aria-label={`Copy ${label}`}
    >
      {copied ? "Copied" : "Copy"}
    </button>
  );
}

/**
 * Lets a site's own IT team prove they own a domain by adding a DNS TXT record. Shows the record
 * to add, then checks the public DNS for it.
 */
export default function OwnershipPanel({ domain, onVerified }: { domain: string; onVerified?: () => void }) {
  const [info, setInfo] = useState<Ownership | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [result, setResult] = useState<VerifyResult | null>(null);
  const [checkError, setCheckError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    getOwnership(domain)
      .then((o) => {
        if (!alive) return;
        setInfo(o);
        setLoadError(null);
      })
      .catch((err: unknown) => {
        if (alive) setLoadError(errorMessage(err));
      });
    return () => {
      alive = false;
    };
  }, [domain]);

  async function onCheck() {
    setChecking(true);
    setCheckError(null);
    try {
      const r = await verifyOwnership(domain);
      setResult(r);
      if (r.verified) onVerified?.();
    } catch (err) {
      setCheckError(errorMessage(err));
    } finally {
      setChecking(false);
    }
  }

  const verified = result?.verified ?? info?.verified ?? false;

  return (
    <div className="space-y-3 rounded border border-slate-200 bg-slate-50 p-3 text-sm">
      <h3 className="font-semibold">Owner verification: {domain}</h3>

      {loadError && <p className="text-amber-800">Could not load the record: {loadError}</p>}
      {!loadError && !info && <p className="text-slate-500">Loading...</p>}

      {info && verified && (
        <p className="rounded border border-green-300 bg-green-50 p-2 text-green-900">
          Owner verified. The site&apos;s own team has confirmed this domain.
        </p>
      )}

      {info && !verified && (
        <>
          <p>Ask the site&apos;s IT team to add this DNS TXT record, then press Check.</p>
          <dl className="space-y-2">
            <div>
              <dt className="text-xs text-slate-500">Record name</dt>
              <dd className="flex flex-wrap items-center gap-2">
                <code className="break-all rounded bg-white px-2 py-1 font-mono text-xs">{info.record_name}</code>
                <CopyButton text={info.record_name} label="record name" />
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-500">Record value</dt>
              <dd className="flex flex-wrap items-center gap-2">
                <code className="break-all rounded bg-white px-2 py-1 font-mono text-xs">{info.record_value}</code>
                <CopyButton text={info.record_value} label="record value" />
              </dd>
            </div>
          </dl>
          <p className="text-xs text-slate-500">
            The value is a random code. It does not give Kavach any access to the site. DNS changes can take a few
            hours to show up, so press Check again later if needed.
          </p>
          <button
            type="button"
            onClick={onCheck}
            disabled={checking}
            className="rounded bg-slate-900 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
          >
            {checking ? "Checking..." : "Check"}
          </button>
        </>
      )}

      {result && !result.verified && (
        <div className="space-y-1 rounded border border-amber-300 bg-amber-50 p-2 text-amber-900">
          <p>Not found yet. {result.detail}</p>
          {result.found.length > 0 && (
            <p className="break-all font-mono text-xs">Found TXT values: {result.found.join(" | ")}</p>
          )}
        </div>
      )}
      {checkError && <p className="text-red-700">Check failed: {checkError}</p>}
    </div>
  );
}

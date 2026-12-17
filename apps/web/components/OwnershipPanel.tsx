"use client";

import { useEffect, useState } from "react";
import { Notice } from "@/components/ui";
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
    <button type="button" onClick={onCopy} className="kv-btn kv-btn-ghost kv-btn-sm" aria-label={`Copy ${label}`}>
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
    <div className="kv-card space-y-3 text-[13px]">
      <h3 className="kv-h3">Owner verification: {domain}</h3>

      {loadError && <Notice>Could not load the record: {loadError}</Notice>}
      {!loadError && !info && <p className="text-mute">Loading...</p>}

      {info && verified && (
        <p className="rounded-xl border border-ok/50 bg-ok/10 p-3 text-ink">
          Owner verified. The site&apos;s own team has confirmed this domain.
        </p>
      )}

      {info && !verified && (
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            void onCheck();
          }}
        >
          <p className="text-mute">Ask the site&apos;s IT team to add this DNS TXT record, then press Check.</p>
          <dl className="grid gap-3">
            <div className="space-y-1">
              <dt className="kv-label">Record name</dt>
              <dd className="flex items-center gap-2">
                <input
                  readOnly
                  value={info.record_name}
                  aria-label="Record name"
                  onFocus={(e) => e.currentTarget.select()}
                  className="kv-input min-w-0 flex-1 font-mono text-xs"
                />
                <CopyButton text={info.record_name} label="record name" />
              </dd>
            </div>
            <div className="space-y-1">
              <dt className="kv-label">Record value</dt>
              <dd className="flex items-center gap-2">
                <input
                  readOnly
                  value={info.record_value}
                  aria-label="Record value"
                  onFocus={(e) => e.currentTarget.select()}
                  className="kv-input min-w-0 flex-1 font-mono text-xs"
                />
                <CopyButton text={info.record_value} label="record value" />
              </dd>
            </div>
          </dl>
          <p className="text-[11.5px] text-mute">
            The value is a random code. It does not give Kavach any access to the site. DNS changes can take a few
            hours to show up, so press Check again later if needed.
          </p>
          <button type="submit" disabled={checking} className="kv-btn">
            {checking ? "Checking..." : "Check"}
          </button>
        </form>
      )}

      {result && !result.verified && (
        <Notice>
          <p>Not found yet. {result.detail}</p>
          {result.found.length > 0 && (
            <p className="break-all font-mono text-xs">Found TXT values: {result.found.join(" | ")}</p>
          )}
        </Notice>
      )}
      {checkError && <p className="font-medium text-signal">Check failed: {checkError}</p>}
    </div>
  );
}

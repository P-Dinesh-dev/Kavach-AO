"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { errorMessage, startScan } from "@/lib/api";
import { PageHead } from "@/components/ui";

export default function NewScanPage() {
  const router = useRouter();
  const [target, setTarget] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const value = target.trim();
    if (!value) {
      setError("Enter a domain or URL.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const { scan_id } = await startScan(value);
      router.push(`/scan/${encodeURIComponent(scan_id)}`);
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHead
        eyebrow="New scan"
        title="Scan a site"
        lede={
          <>
            Enter a domain (for example <code className="font-mono text-[12px]">example.gov.in</code>) or a full URL. The
            scan opens the agent theatre.
          </>
        }
      />
      <form onSubmit={onSubmit} className="kv-card kv-rise flex flex-col gap-3">
        <label htmlFor="scan-target" className="kv-label">
          Target
        </label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            id="scan-target"
            value={target}
            onChange={(e) => setTarget(e.target.value)}
            placeholder="example.gov.in or https://example.gov.in/page"
            className="kv-input min-w-0 flex-1"
          />
          <button type="submit" disabled={busy} className="kv-btn kv-btn-signal">
            {busy ? "Starting..." : "Start scan"}
          </button>
        </div>
        {error && <p className="text-[13px] text-signal">{error}</p>}
      </form>
    </div>
  );
}

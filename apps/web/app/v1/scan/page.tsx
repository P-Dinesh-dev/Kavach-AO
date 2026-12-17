"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { errorMessage, startScan } from "@/lib/api";
import { PageHead } from "@/components/v1/ui";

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
    <div className="space-y-8">
      <PageHead
        eyebrow="New scan"
        title="Scan a site"
        lede={
          <>
            Enter a domain (for example <code className="font-mono text-[13px]">example.gov.in</code>) or a full URL. The
            scan opens the agent theatre.
          </>
        }
      />
      <form onSubmit={onSubmit} className="kv-card max-w-xl space-y-5">
        <label className="block space-y-2">
          <span className="kv-label block">Target</span>
          <input
            value={target}
            onChange={(e) => setTarget(e.target.value)}
            placeholder="example.gov.in or https://example.gov.in/page"
            className="kv-input"
          />
        </label>
        <div className="flex flex-wrap items-center gap-4">
          <button type="submit" disabled={busy} className="kv-btn kv-btn-signal">
            {busy ? "Starting..." : "Start scan"}
          </button>
          {error && <p className="text-sm text-signal">{error}</p>}
        </div>
      </form>
    </div>
  );
}

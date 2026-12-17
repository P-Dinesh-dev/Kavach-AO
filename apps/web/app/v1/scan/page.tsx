"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { errorMessage, startScan } from "@/lib/api";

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
    <div className="max-w-xl space-y-4">
      <h1 className="text-2xl font-semibold">Scan a site</h1>
      <p className="text-sm text-slate-600">
        Enter a domain (for example <code>example.gov.in</code>) or a full URL. The scan opens the agent theatre.
      </p>
      <form onSubmit={onSubmit} className="space-y-3 rounded border border-slate-200 bg-white p-4">
        <label className="block text-sm">
          <span className="mb-1 block font-medium">Target</span>
          <input
            value={target}
            onChange={(e) => setTarget(e.target.value)}
            placeholder="example.gov.in or https://example.gov.in/page"
            className="w-full rounded border border-slate-300 p-2 text-sm"
          />
        </label>
        <button
          type="submit"
          disabled={busy}
          className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          {busy ? "Starting..." : "Start scan"}
        </button>
        {error && <p className="text-sm text-red-700">{error}</p>}
      </form>
    </div>
  );
}

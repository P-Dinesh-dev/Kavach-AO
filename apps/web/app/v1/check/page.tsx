"use client";

import { useState, type FormEvent } from "react";
import CheckVerdictCard from "@/components/v1/CheckVerdictCard";
import { checkLink, errorMessage } from "@/lib/api";
import type { CheckResult } from "@/lib/types";

export default function CheckPage() {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<CheckResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const target = url.trim();
    if (!target) {
      setError("Paste a link first.");
      return;
    }
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(await checkLink(target));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <section className="space-y-3">
        <h1 className="text-2xl font-semibold">Check a link</h1>
        <p className="text-sm text-slate-600">
          Got a link that claims to be an official government website? Paste it here before you enter
          any details. We check the address and the page, and explain what we find in plain language.
        </p>
        <form onSubmit={onSubmit} className="flex flex-col gap-3 rounded border border-slate-200 bg-white p-4 md:flex-row">
          <label className="flex-1 text-sm">
            <span className="mb-1 block font-medium">Link to check</span>
            <input
              type="text"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://example.gov.in"
              autoComplete="off"
              spellCheck={false}
              className="w-full rounded border border-slate-300 p-2 font-mono text-sm"
            />
          </label>
          <button
            type="submit"
            disabled={busy}
            className="self-end rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
          >
            {busy ? "Checking..." : "Check link"}
          </button>
        </form>
        {error && (
          <p className="rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
            Could not check this link: {error}
          </p>
        )}
      </section>

      {result && <CheckVerdictCard result={result} />}
    </div>
  );
}

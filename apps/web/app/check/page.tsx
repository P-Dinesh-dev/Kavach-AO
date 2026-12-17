"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";
import CheckVerdictCard from "@/components/CheckVerdictCard";
import { Notice, PageHead } from "@/components/ui";
import { checkLink, errorMessage } from "@/lib/api";
import type { CheckResult } from "@/lib/types";

export default function CheckPage() {
  return (
    <div className="space-y-6">
      <PageHead
        eyebrow="Check a link"
        title="Is this link safe?"
        lede="Got a link that claims to be an official government website? Paste it here before you enter any details. We check the address and the page, and explain what we find in plain language."
      />
      {/* useSearchParams needs a Suspense boundary for static rendering. */}
      <Suspense fallback={<div className="kv-card h-[92px]" aria-hidden="true" />}>
        <CheckBody />
      </Suspense>
    </div>
  );
}

function CheckBody() {
  // The top bar search sends people here as /check?url=...: prefill the input once, never auto-submit.
  const searchParams = useSearchParams();
  const [url, setUrl] = useState(() => searchParams.get("url") ?? "");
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
    <>
      <section className="space-y-4">
        <form onSubmit={onSubmit} className="kv-card flex flex-col gap-3 md:flex-row md:items-end">
          <label className="flex-1 space-y-2">
            <span className="kv-label block">Link to check</span>
            <input
              type="text"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://example.gov.in"
              autoComplete="off"
              spellCheck={false}
              className="kv-input font-mono text-[13px]"
            />
          </label>
          <button type="submit" disabled={busy} className="kv-btn kv-btn-signal h-10 px-6">
            {busy ? "Checking..." : "Check link"}
          </button>
        </form>
        {error && <Notice>Could not check this link: {error}</Notice>}
      </section>

      {result && <CheckVerdictCard result={result} />}
    </>
  );
}

"use client";

import { useState, type FormEvent } from "react";
import CheckVerdictCard from "@/components/v1/CheckVerdictCard";
import { Notice, PageHead } from "@/components/v1/ui";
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
    <div className="space-y-8">
      <PageHead
        eyebrow="Check a link"
        title="Is this link safe?"
        lede="Got a link that claims to be an official government website? Paste it here before you enter any details. We check the address and the page, and explain what we find in plain language."
      />

      <section className="space-y-4">
        <form onSubmit={onSubmit} className="kv-card flex flex-col gap-3 p-4 md:flex-row md:items-end md:p-5">
          <label className="flex-1 space-y-2">
            <span className="kv-label block">Link to check</span>
            <input
              type="text"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://example.gov.in"
              autoComplete="off"
              spellCheck={false}
              className="kv-input py-3.5 font-mono text-[15px]"
            />
          </label>
          <button type="submit" disabled={busy} className="kv-btn kv-btn-signal h-12 px-7 text-[14px]">
            {busy ? "Checking..." : "Check link"}
          </button>
        </form>
        {error && <Notice>Could not check this link: {error}</Notice>}
      </section>

      {result && <CheckVerdictCard result={result} />}
    </div>
  );
}

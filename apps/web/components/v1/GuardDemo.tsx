"use client";

import { useState } from "react";
import { errorMessage } from "@/lib/api";
import { GUARD_MAX_CHARS, countsText, redactText, type GuardResult } from "@/lib/guard";

export default function GuardDemo() {
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<GuardResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  function onMask() {
    setBusy(true);
    setError(null);
    redactText(input).then(
      (res) => {
        setResult(res);
        setBusy(false);
      },
      (err: unknown) => {
        setResult(null);
        setError(errorMessage(err));
        setBusy(false);
      },
    );
  }

  return (
    <div className="space-y-3">
      <div className="space-y-1">
        <label htmlFor="guard-input" className="block text-sm font-medium text-slate-700">
          Paste text to check
        </label>
        <textarea
          id="guard-input"
          rows={5}
          maxLength={GUARD_MAX_CHARS}
          value={input}
          onChange={(e) => {
            setInput(e.target.value);
            setResult(null);
          }}
          placeholder="For example, a phone number or an email address"
          className="w-full rounded border border-slate-300 p-2 font-mono text-xs text-slate-800"
        />
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={onMask}
          disabled={busy || input.trim() === ""}
          className="rounded border border-slate-300 px-3 py-1 text-sm text-slate-700 hover:bg-slate-50 disabled:opacity-50"
        >
          {busy ? "Masking..." : "Mask personal details"}
        </button>
        {error && <span className="text-xs text-amber-800">Could not mask the text right now: {error}</span>}
      </div>

      {result && (
        <div className="space-y-2">
          <p className="text-xs text-slate-600">
            {result.total === 0 ? "No personal details found." : `Masked ${result.total}: ${countsText(result.counts)}.`}
          </p>
          <pre className="whitespace-pre-wrap break-words rounded border border-slate-200 bg-slate-50 p-2 font-mono text-xs text-slate-800">
            {result.text}
          </pre>
        </div>
      )}
    </div>
  );
}

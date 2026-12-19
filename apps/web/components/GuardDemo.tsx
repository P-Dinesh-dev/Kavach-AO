"use client";

import { useState } from "react";
import { errorMessage } from "@/lib/api";
import { GUARD_MAX_CHARS, countsText, redactText, type GuardResult } from "@/lib/guard";
import { useT } from "@/lib/i18n";

// Masked placeholders look like [EMAIL_1] or [AADHAAR_1]. Split on them so each one can be highlighted.
const MASK_PATTERN = /(\[[A-Z_]+_\d+\])/;

export default function GuardDemo() {
  const t = useT();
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
    <div className="kv-card-ink space-y-4">
      <div className="space-y-2">
        <label htmlFor="guard-input" className="kv-label block">
          {t("guard.label")}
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
          placeholder={t("guard.placeholder")}
          className="kv-input bg-ink-3 font-mono text-xs text-paper border-line-ink"
        />
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={onMask}
          disabled={busy || input.trim() === ""}
          className="kv-btn kv-btn-signal"
        >
          {busy ? t("guard.masking") : t("guard.mask")}
        </button>
        {error && <span className="text-xs text-signal">{t("guard.failed", { error })}</span>}
      </div>

      {result && (
        <div className="space-y-2">
          <p className="kv-label">
            {result.total === 0 ? t("guard.none") : t("guard.masked", { total: result.total, counts: countsText(result.counts) })}
          </p>
          <div className="kv-term whitespace-pre-wrap break-words">
            {result.text.split(MASK_PATTERN).map((part, i) =>
              MASK_PATTERN.test(part) ? (
                <mark key={i} className="kv-chip kv-chip-signal mx-0.5 !h-5 align-middle font-mono text-[10.5px] font-semibold">
                  {part}
                </mark>
              ) : (
                <span key={i}>{part}</span>
              ),
            )}
          </div>
        </div>
      )}
    </div>
  );
}

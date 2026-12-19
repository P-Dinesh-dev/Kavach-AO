"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { errorMessage, startScan } from "@/lib/api";
import { PageHead } from "@/components/ui";
import { useT } from "@/lib/i18n";

export default function NewScanPage() {
  const t = useT();
  const router = useRouter();
  const [target, setTarget] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const value = target.trim();
    if (!value) {
      setError(t("scan.enterTarget"));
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
        eyebrow={t("scan.eyebrow")}
        title={t("scan.title")}
        lede={
          <>
            {t("scan.ledeBefore")} <code className="break-all font-mono text-[12px]">example.gov.in</code> {t("scan.ledeAfter")}
          </>
        }
      />
      <form onSubmit={onSubmit} className="kv-card kv-rise flex flex-col gap-3">
        <label htmlFor="scan-target" className="kv-label">
          {t("scan.target")}
        </label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            id="scan-target"
            value={target}
            onChange={(e) => setTarget(e.target.value)}
            placeholder={t("scan.placeholder")}
            autoComplete="off"
            spellCheck={false}
            aria-invalid={error ? true : undefined}
            aria-describedby={error ? "scan-target-error" : undefined}
            className="kv-input min-w-0 flex-1 break-all"
          />
          <button type="submit" disabled={busy} className="kv-btn kv-btn-signal">
            {busy ? t("common.starting") : t("scan.start")}
          </button>
        </div>
        {error && (
          <p id="scan-target-error" role="alert" className="break-words text-[13px] font-medium text-red-700">
            {error}
          </p>
        )}
      </form>
    </div>
  );
}

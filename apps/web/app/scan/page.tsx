"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { errorMessage, startScan, type ScanMode } from "@/lib/api";
import { PageHead } from "@/components/ui";
import { useT } from "@/lib/i18n";

export default function NewScanPage() {
  const t = useT();
  const router = useRouter();
  const [target, setTarget] = useState("");
  const [mode, setMode] = useState<ScanMode>("deep");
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
      const { scan_id } = await startScan(value, mode);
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
        <fieldset className="flex flex-col gap-2">
          <legend className="kv-label mb-1">{t("scanMode.legend")}</legend>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {(["deep", "quick"] as const).map((m) => (
              <label
                key={m}
                className={`flex cursor-pointer flex-col gap-0.5 rounded-xl px-3 py-2 ring-1 ring-inset ${
                  mode === m ? "bg-ink/[0.06] ring-ink" : "ring-line hover:bg-ink/[0.03]"
                }`}
              >
                <span className="flex items-center gap-2 text-[14px] font-semibold">
                  <input type="radio" name="scan-mode" value={m} checked={mode === m} onChange={() => setMode(m)} />
                  {t(m === "deep" ? "scanMode.deep" : "scanMode.quick")}
                </span>
                <span className="text-[12.5px] text-mute-ink">
                  {t(m === "deep" ? "scanMode.deepHelp" : "scanMode.quickHelp")}
                </span>
              </label>
            ))}
          </div>
        </fieldset>
        {error && (
          <p id="scan-target-error" role="alert" className="break-words text-[13px] font-medium text-red-700">
            {error}
          </p>
        )}
      </form>
    </div>
  );
}

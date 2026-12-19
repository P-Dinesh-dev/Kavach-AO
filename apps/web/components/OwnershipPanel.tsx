"use client";

import { useEffect, useState } from "react";
import { Notice } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { getOwnership, verifyOwnership, type Ownership, type VerifyResult } from "@/lib/watchlist";

function CopyButton({ text, label }: { text: string; label: string }) {
  const t = useT();
  const [copied, setCopied] = useState(false);

  async function onCopy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard can be blocked by the browser. The text is still on screen to select by hand.
    }
  }

  return (
    <button type="button" onClick={onCopy} className="kv-btn kv-btn-ghost kv-btn-sm" aria-label={t("ownership.copyAria", { label })}>
      {copied ? t("ownership.copied") : t("ownership.copy")}
    </button>
  );
}

/**
 * Lets a site's own IT team prove they own a domain by adding a DNS TXT record. Shows the record
 * to add, then checks the public DNS for it.
 */
export default function OwnershipPanel({ domain, onVerified }: { domain: string; onVerified?: () => void }) {
  const t = useT();
  const [info, setInfo] = useState<Ownership | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [result, setResult] = useState<VerifyResult | null>(null);
  const [checkError, setCheckError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    getOwnership(domain)
      .then((o) => {
        if (!alive) return;
        setInfo(o);
        setLoadError(null);
      })
      .catch((err: unknown) => {
        if (alive) setLoadError(errorMessage(err));
      });
    return () => {
      alive = false;
    };
  }, [domain]);

  async function onCheck() {
    setChecking(true);
    setCheckError(null);
    try {
      const r = await verifyOwnership(domain);
      setResult(r);
      if (r.verified) onVerified?.();
    } catch (err) {
      setCheckError(errorMessage(err));
    } finally {
      setChecking(false);
    }
  }

  const verified = result?.verified ?? info?.verified ?? false;

  return (
    <div className="kv-card space-y-3 text-[13px]">
      <h3 className="kv-h3 break-all">{t("ownership.title", { domain })}</h3>

      {loadError && <Notice>{t("ownership.loadFailed", { error: loadError })}</Notice>}
      {!loadError && !info && <p className="text-mute">{t("ownership.loading")}</p>}

      {info && verified && (
        <p className="rounded-xl border border-ok/50 bg-ok/10 p-3 text-ink">
          {t("ownership.verified")}
        </p>
      )}

      {info && !verified && (
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            void onCheck();
          }}
        >
          <p className="text-mute">{t("ownership.ask")}</p>
          <dl className="grid gap-3">
            <div className="space-y-1">
              <dt className="kv-label">{t("ownership.recordName")}</dt>
              <dd className="flex items-center gap-2">
                <input
                  readOnly
                  value={info.record_name}
                  aria-label={t("ownership.recordName")}
                  onFocus={(e) => e.currentTarget.select()}
                  className="kv-input min-w-0 flex-1 font-mono text-xs"
                />
                <CopyButton text={info.record_name} label={t("ownership.recordName")} />
              </dd>
            </div>
            <div className="space-y-1">
              <dt className="kv-label">{t("ownership.recordValue")}</dt>
              <dd className="flex items-center gap-2">
                <input
                  readOnly
                  value={info.record_value}
                  aria-label={t("ownership.recordValue")}
                  onFocus={(e) => e.currentTarget.select()}
                  className="kv-input min-w-0 flex-1 font-mono text-xs"
                />
                <CopyButton text={info.record_value} label={t("ownership.recordValue")} />
              </dd>
            </div>
          </dl>
          <p className="text-[11.5px] text-mute">
            {t("ownership.note")}
          </p>
          <button type="submit" disabled={checking} className="kv-btn">
            {checking ? t("ownership.checking") : t("ownership.check")}
          </button>
        </form>
      )}

      {result && !result.verified && (
        <Notice>
          <p>{t("ownership.notFound", { detail: result.detail })}</p>
          {result.found.length > 0 && (
            <p className="break-all font-mono text-xs">{t("ownership.found", { values: result.found.join(" | ") })}</p>
          )}
        </Notice>
      )}
      {checkError && <p className="font-medium text-signal">{t("ownership.checkFailed", { error: checkError })}</p>}
    </div>
  );
}

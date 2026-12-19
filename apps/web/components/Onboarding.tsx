"use client";

import { usePathname } from "next/navigation";
import { useEffect, useId, useRef, useState, useSyncExternalStore, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { useT, type MessageKey } from "@/lib/i18n";

const SEEN_KEY = "kavach.onboarded";
const SEEN_EVENT = "kavach:onboarded";
const TOUR_EVENT = "kavach:tour";

// The five steps of the first-run tour: what it does, check or scan, the theatre, the verdict, re-scan and the watchlist.
const STEPS: readonly { title: MessageKey; body: MessageKey }[] = [
  { title: "onboarding.s1Title", body: "onboarding.s1Body" },
  { title: "onboarding.s2Title", body: "onboarding.s2Body" },
  { title: "onboarding.s3Title", body: "onboarding.s3Body" },
  { title: "onboarding.s4Title", body: "onboarding.s4Body" },
  { title: "onboarding.s5Title", body: "onboarding.s5Body" },
];

const FOCUSABLE = 'button:not([disabled]), a[href], input:not([disabled]), select, textarea, [tabindex]:not([tabindex="-1"])';

/** Opens the tour again (used by the "Take the tour" button in the top bar). */
export function replayTour(): void {
  window.dispatchEvent(new Event(TOUR_EVENT));
}

// Seen flag in localStorage. If storage is blocked, the tour is treated as seen so it does not pop up on every page.
function readSeen(): boolean {
  try {
    return window.localStorage.getItem(SEEN_KEY) === "1";
  } catch {
    return true;
  }
}

function markSeen(): void {
  try {
    window.localStorage.setItem(SEEN_KEY, "1");
  } catch {
    // Storage blocked: nothing to record.
  }
  window.dispatchEvent(new Event(SEEN_EVENT));
}

function subscribeSeen(onChange: () => void): () => void {
  window.addEventListener(SEEN_EVENT, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(SEEN_EVENT, onChange);
    window.removeEventListener("storage", onChange);
  };
}

/** Shows the tour on the first visit (not on the login page), and again whenever replayTour() is called. */
export default function Onboarding() {
  const pathname = usePathname();
  const seen = useSyncExternalStore(subscribeSeen, readSeen, () => true);
  const [replaying, setReplaying] = useState(false);

  useEffect(() => {
    const open = () => setReplaying(true);
    window.addEventListener(TOUR_EVENT, open);
    return () => window.removeEventListener(TOUR_EVENT, open);
  }, []);

  const open = replaying || (!seen && pathname !== "/login");
  if (!open) return null;
  return (
    <TourDialog
      onClose={() => {
        setReplaying(false);
        markSeen();
      }}
    />
  );
}

function TourDialog({ onClose }: { onClose: () => void }) {
  const t = useT();
  const [step, setStep] = useState(0);
  const panelRef = useRef<HTMLDivElement>(null);
  const primaryRef = useRef<HTMLButtonElement>(null);
  const titleId = useId();
  const last = STEPS.length - 1;
  const current = STEPS[step];

  // Focus the primary button on open, lock the page scroll, and give focus back when the tour closes.
  useEffect(() => {
    const before = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    primaryRef.current?.focus();
    return () => {
      document.body.style.overflow = overflow;
      before?.focus();
    };
  }, []);

  function onKeyDown(e: ReactKeyboardEvent<HTMLDivElement>) {
    if (e.key === "Escape") {
      e.preventDefault();
      onClose();
      return;
    }
    if (e.key !== "Tab" || !panelRef.current) return;
    // Focus trap: Tab and Shift+Tab stay inside the dialog.
    const items = Array.from(panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE));
    if (items.length === 0) return;
    const first = items[0];
    const lastItem = items[items.length - 1];
    const active = document.activeElement;
    if (e.shiftKey && active === first) {
      e.preventDefault();
      lastItem.focus();
    } else if (!e.shiftKey && active === lastItem) {
      e.preventDefault();
      first.focus();
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-ink/60 p-3 backdrop-blur-[2px] sm:items-center sm:p-6">
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-label={t("onboarding.dialogLabel")}
        onKeyDown={onKeyDown}
        className="kv-rise w-full max-w-md space-y-5 rounded-2xl border border-line bg-paper p-5 shadow-[0_30px_60px_-30px_rgba(5,5,6,.6)] sm:p-6"
      >
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-1.5" aria-hidden="true">
            {STEPS.map((_, i) => (
              <span key={i} className={`h-1.5 rounded-full transition-all ${i === step ? "w-6 bg-signal" : "w-1.5 bg-ink/20"}`} />
            ))}
          </div>
          <p className="kv-label">{t("onboarding.stepOf", { step: step + 1, total: STEPS.length })}</p>
          <button
            type="button"
            onClick={onClose}
            aria-label={t("onboarding.closeTour")}
            className="grid h-11 w-11 flex-none place-items-center rounded-full text-ink hover:bg-ink/10"
          >
            <svg viewBox="0 0 24 24" width={18} height={18} fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden="true">
              <path d="m6 6 12 12M18 6 6 18" />
            </svg>
          </button>
        </div>

        <div key={step} className="kv-rise space-y-3">
          <h2 id={titleId} className="kv-h2">
            {t(current.title)}
          </h2>
          <p className="text-[15px] leading-relaxed text-slate-700">{t(current.body)}</p>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <button type="button" onClick={onClose} className="kv-btn kv-btn-ghost min-h-11">
            {t("onboarding.skip")}
          </button>
          <div className="flex items-center gap-2">
            {step > 0 && (
              <button type="button" onClick={() => setStep(step - 1)} className="kv-btn kv-btn-ghost min-h-11">
                {t("common.back")}
              </button>
            )}
            <button
              ref={primaryRef}
              type="button"
              onClick={() => (step === last ? onClose() : setStep(step + 1))}
              className="kv-btn kv-btn-signal min-h-11"
            >
              {step === last ? t("onboarding.finish") : t("common.next")}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

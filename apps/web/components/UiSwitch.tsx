"use client";

import { UI_COOKIE, type UiVersion } from "@/lib/uiVersion";

/** Saves the choice for a year, then reloads so the server serves the chosen design. */
function chooseUi(v: UiVersion): void {
  document.cookie = `${UI_COOKIE}=${v}; path=/; max-age=31536000; samesite=lax`;
  window.location.reload();
}

/** Small "UI 1 / UI 2" toggle: stores the choice in a cookie for a year and reloads. */
export default function UiSwitch({ current, className = "" }: { current: UiVersion; className?: string }) {
  function pick(v: UiVersion) {
    if (v !== current) chooseUi(v);
  }
  return (
    <div
      role="group"
      aria-label="Dashboard design"
      className={`inline-flex items-center gap-1 rounded-full p-1 text-[11px] font-semibold shadow-[0_6px_18px_-8px_rgba(5,5,6,.6)] ${className}`}
      style={{ background: "#edebe6", color: "#050506", boxShadow: "inset 0 0 0 1px rgba(5,5,6,.12)" }}
    >
      <span className="px-2 font-mono text-[10px] uppercase tracking-[0.14em] opacity-70">UI</span>
      {(["1", "2"] as const).map((v) => (
        <button
          key={v}
          type="button"
          onClick={() => pick(v)}
          aria-pressed={v === current}
          className={`h-6 min-w-7 rounded-full px-2 transition-colors ${
            v === current ? "bg-[#ff4f1a] text-[#050506]" : "opacity-70 hover:opacity-100"
          }`}
        >
          {v}
        </button>
      ))}
    </div>
  );
}

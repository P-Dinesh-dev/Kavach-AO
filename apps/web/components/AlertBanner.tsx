"use client";

import { useEffect } from "react";
import { announce, announceOnce, useMuted, type AlertLevel } from "@/lib/alerts";
import { useLang, useT, type MessageKey } from "@/lib/i18n";

const TITLE: Record<AlertLevel, MessageKey> = {
  danger: "alerts.danger",
  warning: "alerts.warning",
  ok: "alerts.ok",
};

// Colour and shape both carry the level, so the alert reads without colour: a solid triangle, an outlined triangle, a check.
const TONE: Record<AlertLevel, string> = {
  danger: "border-signal bg-signal text-ink",
  warning: "border-gold bg-gold text-ink",
  ok: "border-ok bg-ok/15 text-ink",
};

function LevelIcon({ level }: { level: AlertLevel }) {
  if (level === "ok") {
    return (
      <svg viewBox="0 0 24 24" width={24} height={24} fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <circle cx="12" cy="12" r="9.5" />
        <path d="m7.8 12.4 2.8 2.7 5.6-5.8" />
      </svg>
    );
  }
  if (level === "danger") {
    return (
      <svg viewBox="0 0 24 24" width={24} height={24} aria-hidden="true">
        <path d="M12 2.8 22.4 20.6a1 1 0 0 1-.9 1.5H2.5a1 1 0 0 1-.9-1.5z" fill="currentColor" />
        <path d="M12 9v5" stroke="#ff4f1a" strokeWidth={2.4} strokeLinecap="round" />
        <circle cx="12" cy="17.4" r="1.4" fill="#ff4f1a" />
      </svg>
    );
  }
  return (
    <svg viewBox="0 0 24 24" width={24} height={24} fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinejoin="round" aria-hidden="true">
      <path d="M12 3.2 22 20.4H2z" />
      <path d="M12 9.5v4.6M12 16.8v.2" strokeLinecap="round" />
    </svg>
  );
}

function SpeakerIcon({ muted }: { muted: boolean }) {
  return (
    <svg viewBox="0 0 24 24" width={20} height={20} fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" />
      {muted ? <path d="m16 9.5 5 5M21 9.5l-5 5" /> : <path d="M16 9a4.5 4.5 0 0 1 0 6M18.8 6.4a8.5 8.5 0 0 1 0 11.2" />}
    </svg>
  );
}

/**
 * A verdict alert: icon, colour and text together, role="alert". With speakKey it buzzes and speaks once
 * per page session when it first appears; the speaker button replays it, the other button mutes sound.
 */
export default function AlertBanner({
  level,
  text,
  speakKey,
  className = "",
}: {
  level: AlertLevel;
  text: string;
  /** Key for the once-per-session announcement; leave out to stay silent until replayed. */
  speakKey?: string;
  className?: string;
}) {
  const t = useT();
  const [lang] = useLang();
  const [muted, setMuted] = useMuted();

  useEffect(() => {
    if (speakKey) announceOnce(speakKey, level, text, lang);
  }, [speakKey, level, text, lang]);

  return (
    <div
      role="alert"
      className={`flex flex-wrap items-center gap-3 rounded-xl border-2 px-3.5 py-3 ${TONE[level]} ${className}`}
    >
      <span className={`grid h-9 w-9 flex-none place-items-center rounded-full bg-ink/10 ${level === "danger" ? "motion-safe:animate-pulse" : ""}`}>
        <LevelIcon level={level} />
      </span>
      <div className="min-w-0 flex-1 basis-[180px] space-y-0.5">
        <p className="font-display text-[15px] font-bold uppercase tracking-[0.02em] [font-variation-settings:'wght'_780,'wdth'_100]">{t(TITLE[level])}</p>
        <p className="break-words text-[13px] leading-snug">{text}</p>
      </div>
      <div className="flex flex-none items-center gap-2">
        <button
          type="button"
          onClick={() => announce(level, text, lang)}
          disabled={muted}
          aria-label={t("alerts.replay")}
          title={t("alerts.replay")}
          className="grid h-11 w-11 place-items-center rounded-full bg-ink text-paper transition-colors hover:bg-ink-4 disabled:opacity-40"
        >
          <SpeakerIcon muted={false} />
        </button>
        <button
          type="button"
          onClick={() => setMuted(!muted)}
          aria-pressed={muted}
          aria-label={t("alerts.mute")}
          title={t("alerts.mute")}
          className="grid h-11 w-11 place-items-center rounded-full bg-ink/15 text-ink transition-colors hover:bg-ink/25"
        >
          <SpeakerIcon muted={muted} />
        </button>
      </div>
    </div>
  );
}

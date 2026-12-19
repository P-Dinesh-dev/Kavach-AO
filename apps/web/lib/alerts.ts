// Alert cues for verdicts: a short buzzer pattern (Web Audio) followed by the spoken text (Web Speech API).
// Sound can be muted; the choice is kept in localStorage. Nothing here is needed to read the screen:
// every alert also has an icon, a colour and visible text.

import { useSyncExternalStore } from "react";
import { LANG_TAGS, type Lang } from "./i18n";

export type AlertLevel = "danger" | "warning" | "ok";

type Beep = { at: number; dur: number; from: number; to: number; wave: OscillatorType };

// Seconds from the start of the cue. Danger: three harsh beeps. Warning: one beep. OK: a rising tone.
const BEEPS: Record<AlertLevel, Beep[]> = {
  danger: [0, 0.34, 0.68].map((at) => ({ at, dur: 0.22, from: 880, to: 880, wave: "square" })),
  warning: [{ at: 0, dur: 0.35, from: 660, to: 660, wave: "triangle" }],
  ok: [{ at: 0, dur: 0.4, from: 523.25, to: 783.99, wave: "sine" }],
};

const MUTE_KEY = "kavach.mute";
const MUTE_EVENT = "kavach:mute";

type WebkitWindow = Window & { webkitAudioContext?: typeof AudioContext };

let audio: AudioContext | null = null;

function audioContext(): AudioContext | null {
  if (typeof window === "undefined") return null;
  if (audio === null) {
    const Ctor = window.AudioContext ?? (window as WebkitWindow).webkitAudioContext;
    if (!Ctor) return null;
    audio = new Ctor();
  }
  return audio;
}

/** True when alert sound is muted (stored in localStorage as kavach.mute). */
export function isMuted(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(MUTE_KEY) === "1";
  } catch {
    return false;
  }
}

/** Mutes or unmutes alert sound for this browser. */
export function setMuted(value: boolean): void {
  try {
    window.localStorage.setItem(MUTE_KEY, value ? "1" : "0");
  } catch {
    // Storage blocked: the setting lasts for this page view only.
  }
  window.dispatchEvent(new Event(MUTE_EVENT));
}

function subscribeMuted(onChange: () => void): () => void {
  window.addEventListener(MUTE_EVENT, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(MUTE_EVENT, onChange);
    window.removeEventListener("storage", onChange);
  };
}

/** The mute flag as React state: const [muted, setMuted] = useMuted(). */
export function useMuted(): [boolean, (value: boolean) => void] {
  const muted = useSyncExternalStore(subscribeMuted, isMuted, () => false);
  return [muted, setMuted];
}

/** Plays the buzzer pattern for a level. Silent when audio is unavailable. */
export function playBuzzer(level: AlertLevel): void {
  const ctx = audioContext();
  if (!ctx) return;
  const play = () => {
    const start = ctx.currentTime + 0.02;
    for (const beep of BEEPS[level]) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      const t0 = start + beep.at;
      const t1 = t0 + beep.dur;
      osc.type = beep.wave;
      osc.frequency.setValueAtTime(beep.from, t0);
      if (beep.to !== beep.from) osc.frequency.linearRampToValueAtTime(beep.to, t1);
      gain.gain.setValueAtTime(0.0001, t0);
      gain.gain.exponentialRampToValueAtTime(0.18, t0 + 0.01);
      gain.gain.exponentialRampToValueAtTime(0.0001, t1);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(t0);
      osc.stop(t1 + 0.02);
    }
  };
  if (ctx.state === "suspended") {
    void ctx.resume().then(play, () => undefined);
  } else {
    play();
  }
}

/** The installed voice for a language: the exact tag first, then any voice of the same language. */
function pickVoice(voices: SpeechSynthesisVoice[], lang: Lang): SpeechSynthesisVoice | undefined {
  const tag = LANG_TAGS[lang].toLowerCase();
  return (
    voices.find((v) => v.lang.toLowerCase().replace("_", "-") === tag) ??
    voices.find((v) => v.lang.toLowerCase().startsWith(lang))
  );
}

/** Speaks text in the language's voice (the default voice when none is installed). */
export function speak(text: string, lang: Lang): void {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  const synth = window.speechSynthesis;
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = LANG_TAGS[lang];
  const voice = pickVoice(synth.getVoices(), lang);
  if (voice) utterance.voice = voice;
  synth.cancel();
  synth.speak(utterance);
}

/** Buzzer, then the spoken text. Does nothing when sound is muted. */
export function announce(level: AlertLevel, text: string, lang: Lang): void {
  if (isMuted()) return;
  playBuzzer(level);
  const beeps = BEEPS[level];
  const end = Math.max(...beeps.map((b) => b.at + b.dur));
  window.setTimeout(() => {
    if (!isMuted()) speak(text, lang);
  }, end * 1000 + 150);
}

const announced = new Set<string>();

/** announce, but only once per key for this page session (a verdict is not repeated on every re-render). */
export function announceOnce(key: string, level: AlertLevel, text: string, lang: Lang): void {
  if (announced.has(key)) return;
  announced.add(key);
  announce(level, text, lang);
}

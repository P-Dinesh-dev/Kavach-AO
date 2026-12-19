"use client";

import enAdmin from "@/locales/admin/en.json";
import hiAdmin from "@/locales/admin/hi.json";
import teAdmin from "@/locales/admin/te.json";
import enBase from "@/locales/en.json";
import hiBase from "@/locales/hi.json";
import enScreens from "@/locales/screens/en.json";
import hiScreens from "@/locales/screens/hi.json";
import teScreens from "@/locales/screens/te.json";
import teBase from "@/locales/te.json";
import { createContext, useCallback, useContext, useEffect, useMemo, useSyncExternalStore, type ReactNode } from "react";

/** The three UI languages. English is the source; te and hi must carry every key (checked below). */
export const LANGS = ["en", "te", "hi"] as const;
export type Lang = (typeof LANGS)[number];

/** Language names in their own script, for the switch's accessible names. */
export const LANG_NAMES: Record<Lang, string> = { en: "English", te: "తెలుగు", hi: "हिन्दी" };

/** BCP 47 tags: speech voices and date formats. */
export const LANG_TAGS: Record<Lang, string> = { en: "en-IN", te: "te-IN", hi: "hi-IN" };

// Messages live in three files per language (main screens, sign-in/admin, the other screens), each with its own
// top-level sections, merged here. Splitting them lets the screens be translated in parallel without clashes.
const en = { ...enBase, ...enAdmin, ...enScreens };
const te = { ...teBase, ...teAdmin, ...teScreens };
const hi = { ...hiBase, ...hiAdmin, ...hiScreens };

type Messages = typeof en;

/** Every dotted key of en.json ("home.title", "guide.s3a"...). Unknown keys fail the type check. */
type Leaves<T, P extends string = ""> = {
  [K in keyof T & string]: T[K] extends string ? `${P}${K}` : Leaves<T[K], `${P}${K}.`>;
}[keyof T & string];
export type MessageKey = Leaves<Messages>;

export type TFunction = (key: MessageKey, vars?: Record<string, string | number>) => string;

// Compile-time coverage check: te and hi must have every English key with the same shape.
const DICTS: Record<Lang, Messages> = { en, te, hi };

function flatten(node: unknown, prefix: string, out: Map<string, string>): void {
  if (typeof node === "string") {
    out.set(prefix, node);
    return;
  }
  if (typeof node !== "object" || node === null) return;
  for (const [key, value] of Object.entries(node)) {
    flatten(value, prefix ? `${prefix}.${key}` : key, out);
  }
}

const TABLES: Record<Lang, Map<string, string>> = { en: new Map(), te: new Map(), hi: new Map() };
for (const lang of LANGS) flatten(DICTS[lang], "", TABLES[lang]);

/** Translated text for a key. Falls back to English, then to the key itself. {name} placeholders are filled from vars. */
export function translate(lang: Lang, key: MessageKey, vars?: Record<string, string | number>): string {
  const text = TABLES[lang].get(key) ?? TABLES.en.get(key) ?? key;
  if (!vars) return text;
  return text.replace(/\{(\w+)\}/g, (whole, name: string) =>
    Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : whole,
  );
}

export function isLang(value: unknown): value is Lang {
  return typeof value === "string" && (LANGS as readonly string[]).includes(value);
}

const STORAGE_KEY = "kavach.lang";
const CHANGE_EVENT = "kavach:lang";
const SERVER_LANG: Lang = "en";

/** Saved choice first, then the browser language (te or hi), else English. */
function readLang(): Lang {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (isLang(saved)) return saved;
  } catch {
    // Storage blocked (private mode): fall through to the browser language.
  }
  const browser = navigator.language.toLowerCase();
  if (browser.startsWith("te")) return "te";
  if (browser.startsWith("hi")) return "hi";
  return "en";
}

function subscribeLang(onChange: () => void): () => void {
  window.addEventListener(CHANGE_EVENT, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(CHANGE_EVENT, onChange);
    window.removeEventListener("storage", onChange);
  };
}

/** Saves the language and tells every mounted provider to re-render. */
export function saveLang(lang: Lang): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, lang);
  } catch {
    // Storage blocked: the change still applies for this page view.
  }
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

type I18nValue = { lang: Lang; setLang: (lang: Lang) => void; t: TFunction };

const DEFAULT_VALUE: I18nValue = {
  lang: SERVER_LANG,
  setLang: () => undefined,
  t: (key, vars) => translate(SERVER_LANG, key, vars),
};

const I18nContext = createContext<I18nValue>(DEFAULT_VALUE);

/**
 * Holds the UI language. Server render and the first client render use English, so hydration matches;
 * the saved or browser language is applied right after.
 */
export function I18nProvider({ children }: { children: ReactNode }) {
  const lang = useSyncExternalStore(subscribeLang, readLang, () => SERVER_LANG);

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  const setLang = useCallback((next: Lang) => saveLang(next), []);
  const value = useMemo<I18nValue>(
    () => ({ lang, setLang, t: (key, vars) => translate(lang, key, vars) }),
    [lang, setLang],
  );
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

/** The translate function for the current language. */
export function useT(): TFunction {
  return useContext(I18nContext).t;
}

/** The current language and a setter: const [lang, setLang] = useLang(). */
export function useLang(): [Lang, (lang: Lang) => void] {
  const { lang, setLang } = useContext(I18nContext);
  return [lang, setLang];
}

/** "3 min", "2 h", "4 d" since the timestamp, in the current language ("-" when unknown). */
export function relativeTime(ts: string | null | undefined, t: TFunction, now: number = Date.now()): string {
  if (!ts) return "-";
  const then = new Date(ts).getTime();
  if (Number.isNaN(then)) return "-";
  const minutes = Math.max(0, Math.round((now - then) / 60000));
  if (minutes < 60) return t("common.minutes", { count: minutes });
  const hours = Math.round(minutes / 60);
  if (hours < 48) return t("common.hours", { count: hours });
  return t("common.days", { count: Math.round(hours / 24) });
}

/** Date and time in the current language's format ("-" when missing). */
export function formatDateTimeIn(ts: string | null | undefined, lang: Lang): string {
  if (!ts) return "-";
  const d = new Date(ts);
  return Number.isNaN(d.getTime()) ? ts : d.toLocaleString(LANG_TAGS[lang]);
}

/** Date alone in the current language's format. */
export function formatDateIn(date: Date, lang: Lang, options: Intl.DateTimeFormatOptions): string {
  return date.toLocaleDateString(LANG_TAGS[lang], options);
}

export const LEVEL_KEYS = {
  red: "verdict.level.red",
  amber: "verdict.level.amber",
  green: "verdict.level.green",
  unknown: "verdict.level.unknown",
} as const satisfies Record<string, MessageKey>;

/** Translated name of a verdict level; unknown values from the API show as "Unknown". */
export function levelName(t: TFunction, level: string | null | undefined): string {
  if (level === "red" || level === "amber" || level === "green") return t(LEVEL_KEYS[level]);
  return t(LEVEL_KEYS.unknown);
}

export const STATUS_KEYS = {
  running: "common.status.running",
  done: "common.status.done",
  failed: "common.status.failed",
  queued: "common.status.queued",
  skipped: "common.status.skipped",
} as const satisfies Record<string, MessageKey>;

/** Translated scan status; anything the API adds later is shown as it came. */
export function statusName(t: TFunction, status: string): string {
  return Object.prototype.hasOwnProperty.call(STATUS_KEYS, status) ? t(STATUS_KEYS[status as keyof typeof STATUS_KEYS]) : status;
}

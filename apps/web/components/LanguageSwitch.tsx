"use client";

import { LANGS, LANG_NAMES, useLang, useT, type Lang } from "@/lib/i18n";

// The short label shown on each button. The accessible name starts with that label (WCAG 2.5.3 "label in name"),
// then the language's own name: "EN English", "తె తెలుగు", "हि हिन्दी".
const SHORT: Record<Lang, string> = { en: "EN", te: "తె", hi: "हि" };

/** Three buttons (EN / తె / हि) for the UI language. aria-pressed marks the current one. */
export default function LanguageSwitch({ className = "" }: { className?: string }) {
  const [current, setLang] = useLang();
  const t = useT();
  return (
    <div role="group" aria-label={t("nav.language")} className={`inline-flex h-8 items-center rounded-full bg-ink/[0.06] p-0.5 ${className}`}>
      {LANGS.map((lang) => {
        const on = lang === current;
        return (
          <button
            key={lang}
            type="button"
            lang={lang}
            aria-pressed={on}
            aria-label={`${SHORT[lang]} ${LANG_NAMES[lang]}`}
            onClick={() => setLang(lang)}
            className={`grid h-7 min-w-[34px] place-items-center rounded-full px-2 font-display text-[12px] font-semibold transition-colors [font-variation-settings:'wght'_750,'wdth'_100] ${
              on ? "bg-ink text-paper" : "text-ink hover:bg-ink/10"
            }`}
          >
            <span lang={lang} aria-hidden="true">
              {SHORT[lang]}
            </span>
          </button>
        );
      })}
    </div>
  );
}

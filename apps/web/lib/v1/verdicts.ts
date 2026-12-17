// Plain-English copy for each link-check verdict. Kept out of components so the wording can be
// edited (or translated) without touching layout.

import type { CheckResult, CheckVerdict } from "../types";

export type Tone = "red" | "amber" | "green";

export interface VerdictCopy {
  title: string;
  tone: Tone;
  explain: (r: CheckResult) => string;
  action: (r: CheckResult) => string;
}

export const VERDICT_COPY: Record<CheckVerdict, VerdictCopy> = {
  compromised: {
    title: "This page looks hacked",
    tone: "red",
    explain: () =>
      "Spam or hidden content appears to have been added to a real website without its owner's permission.",
    action: () =>
      "Do not enter passwords, Aadhaar, bank or payment details. Report it to the site's owner and to CERT-In.",
  },
  lookalike: {
    title: "Fake look-alike site",
    tone: "red",
    explain: (r) => `The domain ${r.host} imitates an official website.`,
    action: (r) =>
      r.lookalike_of
        ? `Do not enter details here. The real site is ${r.lookalike_of}. Type that address yourself.`
        : "Do not enter details here. Type the official address yourself instead of using this link.",
  },
  dangerous: {
    title: "Flagged as dangerous",
    tone: "red",
    explain: (r) =>
      r.safe_browsing.threats.length > 0
        ? `Google Safe Browsing flags this link as unsafe (${r.safe_browsing.threats.join(", ")}).`
        : "A safety service flags this link as unsafe.",
    action: () =>
      "Do not open it. Close the tab, and do not click other links from the message that sent this one.",
  },
  official: {
    title: "Official government site",
    tone: "green",
    explain: (r) => `${r.host} is recognised as an official Indian government website.`,
    action: () => "It looks legitimate. Still check the address bar before entering details.",
  },
  unknown: {
    title: "We could not decide",
    tone: "amber",
    explain: () => "We could not confirm whether this site is safe or unsafe.",
    action: () =>
      "Be careful. Do not enter passwords or payment details until you have checked the site through its official source.",
  },
  no_known_issues: {
    title: "No known issues",
    tone: "green",
    explain: () => "We found no known problems with this link.",
    action: () => "This is not a guarantee of safety. Check the address before you enter details.",
  },
};

export const TONE_CLASS: Record<Tone, string> = {
  red: "border-red-400 bg-red-50 text-red-900",
  amber: "border-amber-400 bg-amber-50 text-amber-900",
  green: "border-green-500 bg-green-50 text-green-900",
};

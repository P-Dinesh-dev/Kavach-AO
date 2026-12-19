"use client";

import { levelClass, severityClass, stateClass } from "@/lib/format";
import { levelName, statusName, useT } from "@/lib/i18n";
import type { Level } from "@/lib/types";

const BASE =
  "inline-flex max-w-full items-center break-all rounded-full px-2.5 py-0.5 font-mono text-[10.5px] font-medium uppercase tracking-[0.08em] ring-1 ring-inset";

export function LevelBadge({ level }: { level: Level | null | undefined }) {
  const t = useT();
  return <span className={`${BASE} ${levelClass(level)}`}>{levelName(t, level)}</span>;
}

export function SeverityBadge({ severity }: { severity: number }) {
  return <span className={`${BASE} ${severityClass(severity)}`}>{severity}</span>;
}

export function StateBadge({ state }: { state: string | null }) {
  const t = useT();
  return <span className={`${BASE} ${stateClass(state)}`}>{state ? statusName(t, state) : t("theatreView.waiting")}</span>;
}

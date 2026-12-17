import { levelClass, severityClass, stateClass } from "@/lib/v1/format";
import type { Level } from "@/lib/types";

const BASE =
  "inline-flex items-center rounded-full px-2.5 py-0.5 font-mono text-[10.5px] font-medium uppercase tracking-[0.08em] ring-1 ring-inset";

export function LevelBadge({ level }: { level: Level | null | undefined }) {
  return <span className={`${BASE} ${levelClass(level)}`}>{level ?? "unknown"}</span>;
}

export function SeverityBadge({ severity }: { severity: number }) {
  return <span className={`${BASE} ${severityClass(severity)}`}>{severity}</span>;
}

export function StateBadge({ state }: { state: string | null }) {
  return <span className={`${BASE} ${stateClass(state)}`}>{state ?? "waiting"}</span>;
}

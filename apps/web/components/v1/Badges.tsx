import { levelClass, severityClass, stateClass } from "@/lib/v1/format";
import type { Level } from "@/lib/types";

const BASE = "inline-block rounded px-2 py-0.5 text-xs font-medium ring-1 ring-inset";

export function LevelBadge({ level }: { level: Level | null | undefined }) {
  return <span className={`${BASE} ${levelClass(level)}`}>{level ?? "unknown"}</span>;
}

export function SeverityBadge({ severity }: { severity: number }) {
  return <span className={`${BASE} ${severityClass(severity)}`}>{severity}</span>;
}

export function StateBadge({ state }: { state: string | null }) {
  return <span className={`${BASE} ${stateClass(state)}`}>{state ?? "waiting"}</span>;
}

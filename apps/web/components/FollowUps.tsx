"use client";

import { useEffect, useState } from "react";
import { listScans } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { Scan } from "@/lib/types";
import { Row, initials } from "@/components/ui";

const POLL_MS = 10_000;

/**
 * A hunt or sweep writes no report of its own: each site it confirms gets a full scan, and that scan
 * writes the report. This card links those scans (found by domain, started after the hand-off) and
 * keeps polling while any of them still runs.
 */
export default function FollowUps({ domains, after }: { domains: string[]; after: string | null }) {
  const [scans, setScans] = useState<Scan[] | null>(null);
  // A stable key: the parent rebuilds the array on every event.
  const key = domains.join(",");

  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const t0 = after ? new Date(after).getTime() - 60_000 : 0;
    const wanted = key.split(",").filter(Boolean);
    const load = async () => {
      try {
        const all = await listScans(200);
        const mine = wanted
          .map((d) =>
            all
              .filter((s) => s.kind === "scan" && (s.domain === d || s.target.includes(d)))
              .filter((s) => !s.started || new Date(s.started).getTime() >= t0)
              .sort((a, b) => (b.started ?? "").localeCompare(a.started ?? ""))[0],
          )
          .filter((s): s is Scan => Boolean(s));
        if (!alive) return;
        setScans(mine);
        if (mine.length < wanted.length || mine.some((s) => s.status === "running")) {
          timer = setTimeout(load, POLL_MS);
        }
      } catch {
        if (alive) timer = setTimeout(load, POLL_MS);
      }
    };
    void load();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [key, after]);

  return (
    <section className="kv-card flex min-w-0 flex-col gap-3">
      <div className="flex items-center justify-between gap-3">
        <h2 className="kv-label">Reports · full scans started</h2>
        <span className="kv-label">{domains.length} sites</span>
      </div>
      <p className="text-[13px] text-mute">
        A hunt does not write a report itself. Each site it confirmed gets its own full scan, and that scan
        writes the report (English and Telugu) and the CERT-In evidence pack. Open one below.
      </p>
      <ul className="flex flex-col gap-2">
        {domains.map((d, i) => {
          const s = scans?.find((x) => x.domain === d || x.target.includes(d));
          return (
            <li key={d}>
              <Row
                href={s ? `/scan/${encodeURIComponent(s.id)}` : undefined}
                selected={i === 0}
                avatar={initials(d)}
                title={d}
                meta={
                  s
                    ? `${s.status === "running" ? "Scanning now" : s.status} · ${formatDateTime(s.started)}`
                    : scans === null
                      ? "Looking for its scan…"
                      : "Queued, not started yet"
                }
                figure={s?.risk_score != null ? s.risk_score : s?.status === "running" ? "…" : "-"}
                sub={s?.level ?? (s ? "no verdict yet" : "")}
              />
            </li>
          );
        })}
      </ul>
    </section>
  );
}

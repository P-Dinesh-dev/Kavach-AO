"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getEvents, listScans } from "@/lib/api";
import { formatTime } from "@/lib/format";
import { formatDateTimeIn, useLang, useT, type MessageKey } from "@/lib/i18n";
import type { Event } from "@/lib/types";

/** Host of a URL or bare domain, lower-case, without "www.". */
function hostOf(raw: string): string {
  const h = raw.trim().replace(/^https?:\/\//i, "").split(/[/?#:]/)[0] ?? "";
  return h.toLowerCase().replace(/^www\./, "");
}

/** The site this scan is about, from the first event that carries a URL (or the verdict target). */
export function scanSite(events: Event[]): string {
  for (const e of events) {
    const d = e.data as Record<string, unknown>;
    for (const k of ["url", "target"]) {
      const v = d[k];
      if (typeof v === "string" && v) return hostOf(v);
    }
    const m = /https?:\/\/[^\s)]+/i.exec(e.message);
    if (m) return hostOf(m[0]);
  }
  return "";
}

interface Origin {
  huntId: string;
  huntLabel: string;
  started: string | null;
  searches: Event[]; // Hunter's search steps in that hunt
  hits: Event[]; // Hunter's suspect findings on this site
  totalSuspects: number;
}

const LOOKBACK_HUNTS = 6;

/**
 * Hunter's screen in a full scan. Hunter does not run in a full scan (it searches Google across many
 * sites), so this shows how it found THIS site: the hunt or sweep before this scan whose Hunter or
 * Sweeper reported a suspect page on this domain, with its searches and the pages it flagged here.
 */
export default function HunterOrigin({ events }: { events: Event[] }) {
  const t = useT();
  const [lang] = useLang();
  const site = scanSite(events);
  const startedAt = events[0]?.ts ?? null;
  const [origin, setOrigin] = useState<Origin | null | undefined>(undefined);

  useEffect(() => {
    if (!site) return;
    let alive = true;
    (async () => {
      try {
        const t0 = startedAt ? new Date(startedAt).getTime() : Date.now();
        const scans = (await listScans(200))
          .filter((s) => (s.kind === "hunt" || s.kind === "sweep") && s.started && new Date(s.started).getTime() <= t0)
          .sort((a, b) => (b.started ?? "").localeCompare(a.started ?? ""))
          .slice(0, LOOKBACK_HUNTS);
        for (const h of scans) {
          const evs = await getEvents(h.id);
          const finder = evs.filter((e) => e.agent === "hunter" || e.agent === "sweeper");
          const hits = finder.filter((e) => {
            if (e.type !== "finding") return false;
            const url = (e.data as Record<string, unknown>).url;
            const host = typeof url === "string" ? hostOf(url) : "";
            return host === site || host.endsWith(`.${site}`) || site.endsWith(`.${host}`);
          });
          if (hits.length > 0) {
            if (alive)
              setOrigin({
                huntId: h.id,
                huntLabel: h.target,
                started: h.started,
                searches: finder.filter((e) => e.type === "step"),
                hits,
                totalSuspects: finder.filter((e) => e.type === "finding").length,
              });
            return;
          }
        }
        if (alive) setOrigin(null);
      } catch {
        if (alive) setOrigin(null);
      }
    })();
    return () => {
      alive = false;
    };
  }, [site, startedAt]);

  // No site to trace (no URL in the events yet) counts as "not used".
  const traced = site ? origin : null;
  const found = traced ?? null;
  const stats: [MessageKey, number, boolean][] = [
    ["hunterOrigin.stat.searches", found ? found.searches.length : 0, false],
    ["hunterOrigin.stat.suspects", found ? found.totalSuspects : 0, false],
    ["hunterOrigin.stat.onSite", found ? found.hits.length : 0, true],
  ];
  return (
    <article className="flex flex-col gap-3">
      <div className="kv-tile flex flex-col ring-1 ring-paper/5">
        <header className="flex items-center gap-3 border-b border-paper/10 px-4 py-3">
          <span className="flex gap-1.5" aria-hidden="true">
            <i className="h-2.5 w-2.5 rounded-full bg-paper/15" />
            <i className="h-2.5 w-2.5 rounded-full bg-paper/15" />
            <i className={`h-2.5 w-2.5 rounded-full ${found ? "bg-ok" : "bg-paper/15"}`} />
          </span>
          <div className="min-w-0 flex-1">
            <h3 className="font-display text-[18px] leading-none text-paper [font-variation-settings:'wght'_760,'wdth'_108]">
              Hunter
            </h3>
            <p className="mt-1 truncate font-mono text-[9.5px] uppercase tracking-[0.12em] text-mute-ink">{t("agents.role.hunter")}</p>
          </div>
          <span className="inline-flex h-6 flex-none items-center rounded-full bg-paper/10 px-2.5 font-mono text-[10px] uppercase tracking-[0.12em] text-paper/80">
            {traced === undefined ? t("hunterOrigin.looking") : found ? t("hunterOrigin.foundSite") : t("hunterOrigin.notUsed")}
          </span>
        </header>

        <div className="flex items-center gap-2 px-4 pt-3">
          <div className="flex h-8 min-w-0 flex-1 items-center gap-2 rounded-full bg-paper/[0.07] px-3">
            <svg viewBox="0 0 24 24" className="h-3.5 w-3.5 flex-none text-mute-ink" fill="none" stroke="currentColor" strokeWidth={1.8} aria-hidden="true">
              <circle cx="11" cy="11" r="6.5" />
              <path d="m20 20-4.2-4.2" />
            </svg>
            <span className="truncate font-mono text-[11px] text-paper/80">google.com/search · site:{site || "…"}</span>
          </div>
        </div>

        <div className="relative mx-4 mt-3 aspect-[16/10] overflow-hidden rounded-xl bg-ink">
          {traced === undefined ? (
            <div className="grid h-full place-items-center">
              <p className="kv-serif text-[20px] text-paper/60">{t("hunterOrigin.tracing")}</p>
            </div>
          ) : found ? (
            <ol className="h-full space-y-1 overflow-y-auto break-words p-4 font-mono text-[11.5px] leading-relaxed">
              <li className="text-mute-ink">{t("hunterOrigin.intro")}</li>
              {found.searches.map((e) => (
                <li key={e.id} className="text-paper/90">
                  <span className="mr-2 text-mute-ink">{formatTime(e.ts)}</span>
                  {e.message}
                </li>
              ))}
              {found.hits.map((e) => (
                <li key={e.id} className="text-signal">
                  <span className="mr-2 text-mute-ink">{formatTime(e.ts)}</span>{t("hunterOrigin.suspect", { message: e.message })}
                </li>
              ))}
            </ol>
          ) : (
            <div className="grid h-full place-items-center p-6 text-center">
              <p className="kv-serif text-[20px] text-paper/60">{t("hunterOrigin.notUsedBody")}</p>
            </div>
          )}
          {found && (
            <span className="absolute right-3 top-3 inline-flex items-center gap-1.5 rounded-full bg-signal px-2.5 py-1 font-mono text-[10px] uppercase tracking-[0.1em] text-ink">
              {found.hits.length === 1 ? t("hunterOrigin.pagesOne") : t("hunterOrigin.pagesMany", { count: found.hits.length })}
            </span>
          )}
        </div>

        <div className="grid grid-cols-3 gap-x-4 gap-y-3 px-4 pt-4">
          {stats.map(([k, v, hot]) => (
            <div key={k} className="min-w-0">
              <p className="truncate font-mono text-[9px] uppercase tracking-[0.14em] text-mute-ink">{t(k)}</p>
              <p
                className={`mt-1 font-display text-[22px] leading-none [font-variation-settings:'wght'_760,'wdth'_96] ${
                  hot && Number(v) > 0 ? "text-signal" : "text-paper"
                }`}
              >
                {v}
              </p>
            </div>
          ))}
        </div>

        <footer className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-paper/10 px-4 py-2.5 font-mono text-[10px] uppercase tracking-[0.1em] text-mute-ink">
          {found ? (
            <>
              <span className="normal-case tracking-normal">{found.huntLabel}</span>
              <span className="ml-auto tabular-nums">{formatDateTimeIn(found.started, lang)}</span>
            </>
          ) : (
            <span>{t("hunterOrigin.footer")}</span>
          )}
        </footer>
      </div>

      <div className="kv-card !p-4">
        <p className="kv-label mb-2">{t("hunterOrigin.cameFrom")}</p>
        {found ? (
          <p className="text-[13px] break-words">
            {found.hits.length === 1
              ? t("hunterOrigin.flaggedOne", { site, date: formatDateTimeIn(found.started, lang) })
              : t("hunterOrigin.flaggedMany", { count: found.hits.length, site, date: formatDateTimeIn(found.started, lang) })}{" "}
            <Link href={`/scan/${encodeURIComponent(found.huntId)}`} className="kv-link">
              {t("hunterOrigin.openHunt")}
            </Link>
          </p>
        ) : (
          <p className="text-[13px] text-mute">{traced === undefined ? t("hunterOrigin.checking") : t("hunterOrigin.none")}</p>
        )}
      </div>
    </article>
  );
}

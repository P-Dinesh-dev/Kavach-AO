"use client";

import { useEffect, useRef, useState } from "react";
import { evidenceUrl } from "@/lib/api";
import { withVncTicket } from "@/lib/auth";
import type { AgentStats, AgentTileState } from "@/lib/derive";
import { formatTime } from "@/lib/format";
import { statusName, useT, type MessageKey, type TFunction } from "@/lib/i18n";
import type { Event } from "@/lib/types";
import { Pulse } from "@/components/ui";

// What each agent does, shown under its name on the screen (the agent's code name stays in Latin).
const ROLE: Record<string, MessageKey> = {
  hunter: "agents.role.hunter",
  chameleon: "agents.role.chameleon",
  librarian: "agents.role.librarian",
  locksmith: "agents.role.locksmith",
  translator: "agents.role.translator",
  victim_sim: "agents.role.victimSim",
  sweeper: "agents.role.sweeper",
  twin_hunter: "agents.role.twinHunter",
  pathfinder: "agents.role.pathfinder",
};

// Only Chameleon (and the Victim Simulator) drive a real browser. The others work through
// search results, public records and plain web requests, so their screen shows the work log.
const NO_BROWSER: Record<string, MessageKey> = {
  hunter: "agents.noBrowser.hunter",
  librarian: "agents.noBrowser.librarian",
  locksmith: "agents.noBrowser.locksmith",
  translator: "agents.noBrowser.translator",
  pathfinder: "agents.noBrowser.pathfinder",
};

const PROFILE: Record<string, MessageKey> = {
  googlebot: "profile.googlebot",
  mobile_google: "profile.mobileGoogle",
  desktop: "profile.desktop",
};

const FINISHED = new Set(["done", "failed", "skipped"]);

function logText(t: TFunction, e: Event): string {
  if (e.type === "tool_call") {
    const tool = typeof e.data.tool === "string" ? e.data.tool : "tool";
    return `→ ${tool}: ${e.message}`;
  }
  if (e.type === "finding") {
    const sev = typeof e.data.severity === "number" ? ` [${e.data.severity}]` : "";
    return t("agents.logFinding", { sev, message: e.message });
  }
  return e.message;
}

// Colours on the dark screen: signal = serious, gold = low, ok = clean, cool = tool calls.
function logClass(e: Event): string {
  if (e.type === "finding") {
    const sev = typeof e.data.severity === "number" ? e.data.severity : 0;
    return sev >= 60 ? "text-signal" : sev > 0 ? "text-gold" : "text-ok";
  }
  if (e.type === "error") return "text-signal";
  if (e.type === "tool_call") return "text-cool";
  return "text-paper/90";
}

/** mm:ss between two timestamps (or up to now while running). */
function elapsed(from: string | null, to: string | null, running: boolean, now: number): string {
  if (!from) return "--:--";
  const a = new Date(from).getTime();
  const b = running ? now : to ? new Date(to).getTime() : a;
  const s = Math.max(0, Math.round((b - a) / 1000));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

function compact(n: number): string {
  return n >= 1000 ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k` : String(n);
}

/** Ticks once a second while `on`, for the running clock. */
function useNow(on: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!on) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [on]);
  return now;
}

function StateChip({ state }: { state: string | null }) {
  const t = useT();
  const s = state ?? "waiting";
  const tone =
    s === "running"
      ? "bg-signal text-ink"
      : s === "done"
        ? "bg-ok/90 text-paper"
        : s === "failed"
          ? "bg-signal/20 text-signal"
          : "bg-paper/10 text-paper/70";
  return (
    <span className={`inline-flex h-6 flex-none items-center gap-1.5 rounded-full px-2.5 font-mono text-[10px] uppercase tracking-[0.12em] ${tone}`}>
      {s === "running" && <i className="h-1.5 w-1.5 animate-pulse rounded-full bg-ink" />}
      {state ? statusName(t, state) : t("agents.waiting")}
    </span>
  );
}

function Meter({ label, value, hot = false }: { label: string; value: string | number; hot?: boolean }) {
  return (
    <div className="min-w-0">
      <p className="truncate font-mono text-[9px] uppercase tracking-[0.14em] text-mute-ink">{label}</p>
      <p
        className={`mt-1 font-display text-[22px] leading-none [font-variation-settings:'wght'_760,'wdth'_96] ${
          hot ? "text-signal" : "text-paper"
        }`}
      >
        {value}
      </p>
    </div>
  );
}

export default function AgentTile({
  tile,
  stats,
  report,
}: {
  tile: AgentTileState;
  stats: AgentStats;
  /** Translator only: the report text as it streams in, shown as the screen. */
  report?: string;
}) {
  const t = useT();
  const running = tile.state === "running";
  const done = FINISHED.has(tile.state ?? "");
  const now = useNow(running);
  const logRef = useRef<HTMLOListElement>(null);
  const showLive = tile.desktopUrl && !(done && tile.screenshotPath);
  const lastStep = tile.steps.at(-1);
  // One visitor view at a time. While the agent runs, the screen follows its newest screenshot; once it
  // has finished, it replays its views in turn (Googlebot -> desktop -> phone) so the switch stays visible.
  const views = stats.shots;
  const cycling = !running && views.length >= 2;
  const [viewIdx, setViewIdx] = useState(0);
  useEffect(() => {
    if (!cycling) return;
    const id = setInterval(() => setViewIdx((i) => (i + 1) % views.length), 2800);
    return () => clearInterval(id);
  }, [cycling, views.length]);
  const current = cycling
    ? views[viewIdx % views.length]
    : views.find((v) => v.path === tile.screenshotPath) ?? views.at(-1);
  const shownProfile = current?.profile ?? stats.profile;
  const peak = Math.max(1, ...stats.activity);

  const docRef = useRef<HTMLDivElement>(null);
  // Keep the newest log line (or report line) in view while the agent works.
  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [tile.log.length]);
  useEffect(() => {
    const el = docRef.current;
    if (el && running) el.scrollTop = el.scrollHeight;
  }, [report, running]);

  const roleKey = ROLE[tile.name];
  const profileName = (p: string) => (PROFILE[p] ? t(PROFILE[p]) : p);
  const agentLabel = tile.name.replace("_", " ");
  const findingsCount = stats.findings;

  return (
    <article className="flex min-w-0 flex-col gap-3">
      {/* ---- the screen ---- */}
      <div
        className={`kv-tile flex min-w-0 flex-col ring-1 transition-shadow ${
          running ? "shadow-[0_0_0_1px_rgba(255,79,26,.5),0_30px_80px_-30px_rgba(255,79,26,.55)] ring-signal/40" : "ring-paper/5"
        }`}
      >
        {/* title bar */}
        <header className="flex min-w-0 items-center gap-3 border-b border-paper/10 px-4 py-3">
          <span className="flex flex-none gap-1.5" aria-hidden="true">
            <i className="h-2.5 w-2.5 rounded-full bg-paper/15" />
            <i className="h-2.5 w-2.5 rounded-full bg-paper/15" />
            <i className={`h-2.5 w-2.5 rounded-full ${running ? "bg-signal shadow-[0_0_8px_#ff4f1a]" : "bg-paper/15"}`} />
          </span>
          <div className="min-w-0 flex-1">
            <h3 className="flex items-center gap-2 font-display text-[18px] capitalize leading-none text-paper [font-variation-settings:'wght'_760,'wdth'_108]">
              <span className="truncate">{agentLabel}</span>
              {running && <Pulse />}
            </h3>
            <p className="mt-1 truncate font-mono text-[9.5px] uppercase tracking-[0.12em] text-mute-ink">
              {roleKey ? t(roleKey) : t("agents.role.default")}
            </p>
          </div>
          <span className="hidden flex-none font-mono text-[13px] tabular-nums text-paper/80 sm:block">
            {elapsed(stats.firstTs, stats.lastTs, running, now)}
          </span>
          <StateChip state={tile.state} />
        </header>

        {/* address bar: what the agent is looking at */}
        <div className="flex min-w-0 items-center gap-2 px-4 pt-3">
          <div className="flex h-8 min-w-0 flex-1 items-center gap-2 rounded-full bg-paper/[0.07] px-3">
            <svg viewBox="0 0 24 24" className="h-3.5 w-3.5 flex-none text-mute-ink" fill="none" stroke="currentColor" strokeWidth={1.8} aria-hidden="true">
              <rect x="5" y="11" width="14" height="9" rx="2" />
              <path d="M8 11V8a4 4 0 0 1 8 0v3" />
            </svg>
            <span className="truncate font-mono text-[11px] text-paper/80">
              {stats.url ??
                (report
                  ? `${tile.name}://report.html`
                  : showLive || tile.screenshotPath
                    ? t("agents.browserReady")
                    : `${tile.name}://${t("agents.workLog")}`)}
            </span>
          </div>
          {shownProfile && (
            <span key={shownProfile} className="kv-chip kv-chip-signal max-w-[45%] flex-none truncate animate-[kv-fade_.4s_ease-out]">
              {profileName(shownProfile)}
            </span>
          )}
        </div>

        {/* viewport */}
        <div className="relative mx-4 mt-3 aspect-[16/10] overflow-hidden rounded-xl bg-ink">
          {report ? (
            // Translator: the report itself is the screen, streaming in like a document being typed.
            <div ref={docRef} className="h-full overflow-y-auto bg-paper px-6 py-5 text-ink">
              <p className="kv-label mb-3">{t("agents.reportFor")}</p>
              <div className="whitespace-pre-wrap break-words text-[13px] leading-relaxed">
                {report}
                {running && <span className="kv-blink ml-0.5 text-signal">▌</span>}
              </div>
            </div>
          ) : showLive && tile.desktopUrl ? (
            // View-only noVNC desktop. The sandbox keeps the remote page away from this origin.
            <iframe
              src={withVncTicket(tile.desktopUrl)}
              title={t("agents.liveDesktop", { name: tile.name })}
              className="h-full w-full"
              sandbox="allow-scripts allow-same-origin"
            />
          ) : views.length >= 2 && current ? (
            // One view at a time, cross-fading when Chameleon switches visitor (live) or in a replay loop.
            <div className="relative h-full w-full bg-paper">
              {views.map((v) => (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  key={v.profile}
                  src={evidenceUrl(v.path)}
                  alt={t("agents.viewAlt", { name: tile.name, view: profileName(v.profile) })}
                  className={`absolute inset-0 h-full w-full object-top transition-opacity duration-700 ${
                    v.profile === "mobile_google" ? "object-contain bg-ink" : "object-cover"
                  } ${v.profile === current.profile ? "opacity-100" : "opacity-0"}`}
                />
              ))}
              <div className="absolute left-3 top-3 flex max-w-[calc(100%-1.5rem)] items-center gap-1.5 rounded-full bg-ink/80 px-2.5 py-1 backdrop-blur">
                {views.map((v) => (
                  <i
                    key={v.profile}
                    title={profileName(v.profile)}
                    className={`h-1.5 flex-none rounded-full transition-all duration-500 ${
                      v.profile === current.profile ? "w-5 bg-signal" : "w-1.5 bg-paper/40"
                    }`}
                  />
                ))}
                <span className="ml-1 truncate font-mono text-[9.5px] uppercase tracking-[0.1em] text-paper">
                  {profileName(current.profile)}
                </span>
              </div>
            </div>
          ) : tile.screenshotPath ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={evidenceUrl(tile.screenshotPath)}
              alt={t("agents.latestShot", { name: tile.name })}
              className="h-full w-full object-cover object-top"
            />
          ) : tile.log.length > 0 ? (
            <ol
              ref={logRef}
              className={`h-full space-y-1 overflow-y-auto break-words p-4 font-mono text-[11.5px] leading-relaxed ${findingsCount > 0 ? "pt-11" : ""}`}
            >
              <li className="text-mute-ink">{NO_BROWSER[tile.name] ? t(NO_BROWSER[tile.name]) : t("agents.noBrowser.default")}</li>
              {tile.log.map((e) => (
                <li key={e.id} className={logClass(e)}>
                  <span className="mr-2 text-mute-ink">{formatTime(e.ts)}</span>
                  {logText(t, e)}
                </li>
              ))}
              {running && <li className="animate-pulse text-signal">▌</li>}
            </ol>
          ) : (
            <div className="grid h-full place-items-center p-6 text-center">
              <p className="kv-serif text-[20px] text-paper/60">{tile.noteKey ? t(tile.noteKey) : running ? t("agents.starting") : t("agents.waitingToStart")}</p>
            </div>
          )}

          {/* overlays */}
          {findingsCount > 0 && (
            <span className="absolute right-3 top-3 inline-flex max-w-[70%] items-center gap-1.5 truncate rounded-full bg-signal px-2.5 py-1 font-mono text-[10px] uppercase tracking-[0.1em] text-ink shadow-[0_6px_18px_-6px_rgba(255,79,26,.8)]">
              {findingsCount === 1
                ? t("agents.findingBadgeOne", { sev: stats.topSeverity })
                : t("agents.findingBadgeMany", { count: findingsCount, sev: stats.topSeverity })}
            </span>
          )}
          {lastStep && (showLive || tile.screenshotPath) && (
            <p className="absolute inset-x-3 bottom-3 flex items-center gap-2 truncate rounded-full bg-ink/75 px-3 py-1.5 text-[12px] text-paper backdrop-blur">
              {running ? <Pulse /> : <span className="text-ok">✓</span>}
              <span className="truncate">{lastStep.message}</span>
            </p>
          )}
        </div>

        {/* meters */}
        <div className="grid grid-cols-3 gap-x-4 gap-y-3 px-4 pt-4 sm:grid-cols-6">
          <Meter label={t("agents.meter.steps")} value={stats.steps} />
          <Meter label={t("agents.meter.toolCalls")} value={stats.toolCalls} />
          <Meter label={t("agents.meter.aiCalls")} value={stats.llmCalls} />
          <Meter label={t("agents.meter.tokens")} value={compact(stats.tokens)} />
          <Meter label={stats.pages > 0 ? t("agents.meter.pages") : t("agents.meter.shots")} value={stats.pages > 0 ? stats.pages : stats.screenshots} />
          <Meter label={t("agents.meter.findings")} value={stats.findings} hot={stats.topSeverity >= 60} />
        </div>

        {/* activity over the scan's timeline */}
        <div className="px-4 pt-4">
          <div className="flex h-9 items-end gap-[3px]" role="img" aria-label={t("agents.activityAria", { count: stats.events })}>
            {stats.activity.map((v, i) => (
              <i
                key={i}
                className={`block flex-1 rounded-t-[3px] ${v > 0 ? (running && i >= stats.activity.length - 3 ? "bg-signal" : "bg-paper/45") : "bg-paper/10"}`}
                style={{ height: `${v > 0 ? Math.max(12, (v / peak) * 100) : 8}%` }}
              />
            ))}
          </div>
        </div>

        {/* footer ticker */}
        <footer className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-paper/10 px-4 py-2.5 font-mono text-[10px] uppercase tracking-[0.1em] text-mute-ink">
          <span>{t("agents.events", { count: stats.events })}</span>
          {stats.lastTool && <span className="normal-case tracking-normal text-cool">→ {stats.lastTool}</span>}
          {stats.lastModel && <span className="normal-case tracking-normal">{t("agents.model", { model: stats.lastModel })}</span>}
          {stats.piiMasked > 0 && <span className="text-gold">{t("agents.masked", { count: stats.piiMasked })}</span>}
          {stats.firstTs && (
            <span className="ml-auto tabular-nums">
              {formatTime(stats.firstTs)}
              {stats.lastTs && stats.lastTs !== stats.firstTs ? ` → ${formatTime(stats.lastTs)}` : ""}
            </span>
          )}
        </footer>
      </div>

      {/* ---- what it did, under the screen ---- */}
      <div className="grid gap-3 md:grid-cols-[1fr_1fr]">
        <div className="kv-card min-w-0 !p-4">
          <p className="kv-label mb-3">{t("agents.section.steps")}</p>
          <ul className="flex flex-col gap-2.5 text-[13px] text-ink">
            {tile.steps.length === 0 && <li className="text-mute">{tile.noteKey ? t(tile.noteKey) : t("agents.noSteps")}</li>}
            {tile.steps.map((s, i) => {
              // Steps that happened are ticked. While the agent is still working, its newest step is pending.
              const pending = !done && i === tile.steps.length - 1;
              return (
                <li key={s.id} className={`kv-check !items-start ${pending ? "is-pend" : ""}`}>
                  <i className="mt-0.5">{pending ? null : "✓"}</i>
                  <span className="min-w-0 break-words">
                    <span className="mr-1.5 font-mono text-[10px] text-mute">{formatTime(s.ts)}</span>
                    {s.message}
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
        <div className="kv-card min-w-0 !p-4">
          <p className="kv-label mb-3">{t("agents.section.findings")}</p>
          {stats.lastFinding ? (
            <>
              <p className="flex flex-wrap items-baseline gap-2">
                <span className={`kv-mid !text-[32px] ${stats.topSeverity >= 60 ? "text-signal" : ""}`}>{stats.topSeverity}</span>
                <span className="kv-label">{t("agents.topSeverity", { count: stats.findings })}</span>
              </p>
              <p className="kv-label mt-3">{t("agents.latest")}</p>
              <p className="mt-1 break-words text-[13px] leading-snug">{stats.lastFinding}</p>
            </>
          ) : (
            <p className="text-[13px] text-mute">{done ? t("agents.nothingFound") : t("agents.noneYet")}</p>
          )}
        </div>
      </div>
    </article>
  );
}

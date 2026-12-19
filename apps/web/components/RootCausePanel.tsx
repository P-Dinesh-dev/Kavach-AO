import type { ReactNode } from "react";
import { formatDateTime } from "@/lib/format";
import type { RootCauseSite } from "@/lib/types";
import { Ring } from "@/components/ui";

const FLAG_LABELS: Record<string, string> = {
  hidden_by_cloaking: "Hidden by cloaking",
  attacker_search_console: "Attacker owns Google verification",
  unowned_asset: "Forgotten asset",
  long_dwell: "Live 30+ days",
  partly_cleaned: "Partly cleaned",
  cleaned_index_stale: "Already cleaned",
  reinfected: "Re-infected",
  unmaintained_stack: "Unsupported software",
};

function Block({
  label,
  children,
  className = "",
}: {
  label: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`kv-card space-y-3 ${className}`}>
      <p className="kv-label">{label}</p>
      {children}
    </section>
  );
}

/**
 * One site's root cause: how it was most likely broken into, how the spam is served,
 * where to look, why it stayed hacked, and the fix in order. Presentation only.
 * compact=true shows the headline, flags, top two entries and the key sections (no checklist, no mechanism).
 */
export default function RootCausePanel({ rc, compact = false }: { rc: RootCauseSite; compact?: boolean }) {
  const entries = compact ? rc.entry.slice(0, 2) : rc.entry;
  const kit = rc.spam_kit;
  const prefixes = kit.path_prefixes ?? [];
  const destinations = kit.destinations ?? [];
  const hasKit = Boolean(kit.title_template) || prefixes.length > 0 || destinations.length > 0;

  return (
    <div className="space-y-3.5">
      <header className="kv-card-ink space-y-4">
        <p className="kv-label">Root cause · Pathfinder</p>
        <div className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
          <div className="min-w-0 space-y-3">
            <p className="kv-sentence break-words text-paper">
              {rc.compromise_label ?? rc.compromise_type ?? "Not classified yet"}
            </p>
            {rc.flags.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {rc.flags.map((f) => (
                  <span key={f} className="kv-chip kv-chip-signal">
                    {FLAG_LABELS[f] ?? f.replace(/_/g, " ")}
                  </span>
                ))}
              </div>
            )}
          </div>
          {rc.days_hidden != null && (
            <div className="shrink-0 text-paper md:text-right">
              <p className="kv-mid">{rc.days_hidden}</p>
              <p className="kv-label mt-2">days hidden</p>
              {rc.first_seen && <p className="mt-1 text-[11px] text-mute-ink">{formatDateTime(rc.first_seen)}</p>}
            </div>
          )}
        </div>
      </header>

      {rc.narrative && <p className="text-[13px] leading-relaxed text-ink">{rc.narrative}</p>}

      <Block label="Most likely way in">
        {entries.length === 0 ? (
          <p className="text-[13px] text-mute">No likely way in recorded yet.</p>
        ) : (
          <ul className="flex flex-col gap-2">
            {entries.map((e, i) => (
              <li key={`${e.vector}-${i}`} className={`kv-row ${i === 0 ? "is-sel" : ""}`}>
                <Ring value={Math.round(e.score * 100)} />
                <span className="flex min-w-0 flex-col gap-1.5">
                  <b className="block break-words">{e.vector}</b>
                  <small>{`${e.confidence} confidence`}</small>
                  <span className="block text-[13px] leading-relaxed">{e.detail}</span>
                  {e.evidence.length > 0 && (
                    <ul className="mt-0.5 space-y-0.5">
                      {e.evidence.map((line, j) => (
                        <li key={j} className="break-all font-mono text-[11px] leading-snug">
                          {line}
                        </li>
                      ))}
                    </ul>
                  )}
                </span>
                <span />
              </li>
            ))}
          </ul>
        )}
        <p className="text-[11.5px] text-mute">
          {"Most likely, from public evidence only. The site's own server logs confirm the exact way in."}
        </p>
      </Block>

      {!compact && rc.mechanism.length > 0 && (
        <Block label="How the spam is served">
          <ul className="space-y-2">
            {rc.mechanism.map((m, i) => (
              <li key={i} className="flex gap-2.5 text-[13px] leading-relaxed">
                <span className="kv-dot mt-[7px]" />
                <span className="min-w-0 break-words">{m}</span>
              </li>
            ))}
          </ul>
        </Block>
      )}

      <Block label="Where to look">
        {rc.malware_location.length === 0 ? (
          <p className="text-[13px] text-mute">Nothing recorded yet.</p>
        ) : (
          <ul className="space-y-2">
            {rc.malware_location.map((m, i) => (
              <li key={i} className="kv-check">
                <i>✓</i>
                <span className="min-w-0 break-all text-[13px]">{m}</span>
              </li>
            ))}
          </ul>
        )}
      </Block>

      <Block label="Why it stayed hacked" className="border-signal/50">
        {rc.why_unfixed.length === 0 ? (
          <p className="text-[13px] text-mute">Nothing recorded yet.</p>
        ) : (
          <ol className="space-y-3">
            {rc.why_unfixed.map((w, i) => (
              <li key={i} className="flex gap-4">
                <span className="w-12 shrink-0 font-display text-[36px] leading-none tabular-nums text-mute/40 [font-variation-settings:'wght'_800,'wdth'_96]">
                  {String(i + 1).padStart(2, "0")}
                </span>
                <p className="min-w-0 break-words pt-1 text-[14px] leading-relaxed">{w}</p>
              </li>
            ))}
          </ol>
        )}
      </Block>

      {!compact && rc.checklist.length > 0 && (
        <Block label="Fix it, in order">
          <ol className="space-y-2">
            {rc.checklist.map((c, i) => (
              <li key={i} className="flex gap-3 text-[13px] leading-relaxed">
                <span className="kv-label mt-0.5 w-6 shrink-0 text-ink">{String(i + 1).padStart(2, "0")}</span>
                <span className="min-w-0 break-words">{c}</span>
              </li>
            ))}
          </ol>
        </Block>
      )}

      {rc.hacked_hosts.length > 0 && (
        <Block label="Hacked hosts">
          <div className="flex flex-wrap gap-1.5">
            {rc.hacked_hosts.map((h, i) => (
              <span key={`${h.host}-${i}`} className="kv-chip" title={h.reason}>
                {`${h.host} · ${h.role}`}
              </span>
            ))}
          </div>
        </Block>
      )}

      {hasKit && (
        <Block label="Spam kit">
          <div className="space-y-3">
            {kit.title_template && (
              <div className="space-y-1.5">
                <p className="kv-label">Page title</p>
                <span className="kv-chip break-all">{kit.title_template}</span>
              </div>
            )}
            {prefixes.length > 0 && (
              <div className="space-y-1.5">
                <p className="kv-label">Path prefixes</p>
                <div className="flex flex-wrap gap-1.5">
                  {prefixes.map((p) => (
                    <span key={p} className="kv-chip break-all font-mono">
                      {p}
                    </span>
                  ))}
                </div>
              </div>
            )}
            {destinations.length > 0 && (
              <div className="space-y-1.5">
                <p className="kv-label">Destinations</p>
                <div className="flex flex-wrap gap-1.5">
                  {destinations.map((d) => (
                    <span key={d} className="kv-chip kv-chip-signal break-all">
                      {d}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>
        </Block>
      )}
    </div>
  );
}

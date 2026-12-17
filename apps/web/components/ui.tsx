import Link from "next/link";
import type { CSSProperties, ReactNode } from "react";
import CountUp from "./CountUp";

/**
 * Shared building blocks for the Kavach design system, modelled on the VIVAKTI Studio dashboard
 * (compact app density, bento cards, one ink hero card per screen, signal accents).
 * Classes live in app/globals.css (kv-*). Prefer these components over ad-hoc markup.
 */

/** Screen header: small mono eyebrow, a 28px display title, optional serif voice line and actions. */
export function PageHead({
  eyebrow,
  title,
  lede,
  accent,
  actions,
}: {
  eyebrow: string;
  title: ReactNode;
  lede?: ReactNode;
  accent?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="kv-rise flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
      <div className="min-w-0 max-w-3xl space-y-2.5">
        <p className="kv-label">{eyebrow}</p>
        <h1 className="kv-h1 break-words">{title}</h1>
        {accent && <p className="kv-serif text-[19px] leading-tight text-slate-700">{accent}</p>}
        {lede && <p className="max-w-2xl text-[13px] leading-relaxed text-mute">{lede}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

/** A titled block of the screen. */
export function Section({
  title,
  label,
  aside,
  children,
  className = "",
}: {
  title?: ReactNode;
  label?: string;
  aside?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`kv-rise space-y-3 ${className}`}>
      {(title || label || aside) && (
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="space-y-1">
            {label && <p className="kv-label">{label}</p>}
            {title && <h2 className="kv-h2">{title}</h2>}
          </div>
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}

/**
 * A figure card. tone="light" is the reference KPI card (mono label, 30px figure);
 * tone="ink" is the hero card (giant figure, optional sparkline via `children`);
 * tone="signal" colours the figure signal (bad news).
 */
export function Stat({
  label,
  value,
  note,
  tone = "light",
  children,
  className = "",
}: {
  label: string;
  value: ReactNode;
  note?: ReactNode;
  tone?: "light" | "ink" | "signal";
  children?: ReactNode;
  className?: string;
}) {
  if (tone === "ink") {
    return (
      <article className={`kv-card-ink flex min-h-[150px] flex-col ${className}`}>
        <p className="kv-label relative z-[1]">{label}</p>
        <p className="kv-big relative z-[1] mt-4 text-paper">{typeof value === "number" ? <CountUp value={value} /> : value}</p>
        {note && <p className="relative z-[1] mt-3 text-[13px] text-paper-3">{note}</p>}
        {children}
      </article>
    );
  }
  return (
    <article className={`kv-card flex min-h-[104px] flex-col justify-between gap-3 ${className}`}>
      <p className="kv-label">{label}</p>
      <div>
        <p className={`kv-kpi ${tone === "signal" ? "text-signal" : ""}`}>
          {typeof value === "number" ? <CountUp value={value} /> : value}
        </p>
        {note && <p className="mt-1.5 text-[11.5px] text-mute">{note}</p>}
      </div>
    </article>
  );
}

/** Smooth line through the points (Catmull-Rom as cubic beziers), as in the reference sparkline. */
function smoothPath(pts: [number, number][]): string {
  if (pts.length === 0) return "";
  let d = `M${pts[0][0].toFixed(1)} ${pts[0][1].toFixed(1)}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i - 1] ?? pts[i];
    const p1 = pts[i];
    const p2 = pts[i + 1];
    const p3 = pts[i + 2] ?? p2;
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
    const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
    d += ` C${c1[0].toFixed(1)} ${c1[1].toFixed(1)} ${c2[0].toFixed(1)} ${c2[1].toFixed(1)} ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
  }
  return d;
}

/** Glowing signal sparkline pinned to the bottom of an ink card (place inside <Stat tone="ink">). */
export function Spark({ values, height = 110 }: { values: number[]; height?: number }) {
  if (values.length < 2) return null;
  const W = 560;
  const max = Math.max(...values);
  const min = Math.min(...values);
  const span = max - min || 1;
  const pts = values.map((v, i): [number, number] => [(i * W) / (values.length - 1), 98 - ((v - min) / span) * 80]);
  const line = smoothPath(pts);
  return (
    <svg
      className="pointer-events-none absolute inset-x-0 bottom-0 w-full"
      style={{ height }}
      viewBox="0 0 560 110"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <path className="kv-fade-late" d={`${line} L560 110 L0 110 Z`} fill="rgba(255,79,26,0.16)" />
      <path
        className="kv-draw"
        pathLength={1}
        d={line}
        fill="none"
        stroke="#ff4f1a"
        strokeWidth={2.5}
        strokeLinejoin="round"
        vectorEffect="non-scaling-stroke"
        style={{ filter: "drop-shadow(0 0 6px rgba(255,79,26,0.6))" }}
      />
    </svg>
  );
}

/** Circular score (0-100) with a signal arc, like the reference "match" ring. */
export function Ring({ value, size = 56, label }: { value: number; size?: number; label?: ReactNode }) {
  const r = 22;
  const c = 2 * Math.PI * r;
  const v = Math.max(0, Math.min(100, value));
  return (
    <span className="relative inline-grid flex-none place-items-center" style={{ width: size, height: size }}>
      <svg viewBox="0 0 56 56" className="absolute inset-0 h-full w-full -rotate-90 overflow-visible" aria-hidden="true">
        <circle cx="28" cy="28" r={r} fill="none" stroke="rgba(5,5,6,0.12)" strokeWidth={3.5} />
        <circle
          cx="28"
          cy="28"
          r={r}
          fill="none"
          stroke="#ff4f1a"
          strokeWidth={3.5}
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - v / 100)}
          className="kv-ring-in"
          style={{ "--c": `${c}px` } as CSSProperties}
        />
      </svg>
      <span className="relative font-display text-[14px] [font-variation-settings:'wght'_750,'wdth'_100]">
        {label ?? v}
      </span>
    </span>
  );
}

/** Up to two letters for an avatar from a host or name ("www.telangana.gov.in" -> "TG"). */
export function initials(text: string): string {
  const host = text.replace(/^https?:\/\//, "").replace(/^www\d*\./, "").split(/[/?#]/)[0];
  const parts = host.split(/[.\s_-]+/).filter(Boolean);
  if (parts.length === 0) return "?";
  const first = parts[0];
  if (parts.length > 1 && first.length <= 3) return (first[0] + parts[1][0]).toUpperCase();
  return first.slice(0, 2).toUpperCase();
}

/** A queue-style row: avatar | title + mono meta | figure. `selected` turns it ink. */
export function Row({
  avatar,
  title,
  meta,
  figure,
  sub,
  href,
  selected = false,
  className = "",
}: {
  avatar?: ReactNode;
  title: ReactNode;
  meta?: ReactNode;
  figure?: ReactNode;
  /** Small mono line under the figure (like the reference "2 min"). */
  sub?: ReactNode;
  href?: string;
  selected?: boolean;
  className?: string;
}) {
  const body = (
    <>
      {avatar !== undefined ? <span className="kv-av">{avatar}</span> : <span />}
      <span className="flex min-w-0 flex-col gap-1">
        <b className="truncate">{title}</b>
        {meta && <small>{meta}</small>}
      </span>
      <span className="kv-fig">
        {figure}
        {sub && <small className="mt-1 text-right !text-[8.5px]">{sub}</small>}
      </span>
    </>
  );
  const cls = `kv-row ${selected ? "is-sel" : ""} ${className}`;
  return href ? (
    <Link href={href} className={cls}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  );
}

/** Week-style bars (reference "This week"): one bar per value, the `hot` index in signal. */
export function Bars({ values, labels, hot }: { values: number[]; labels: string[]; hot?: number }) {
  const max = Math.max(1, ...values);
  return (
    <div className="flex h-[92px] items-stretch gap-2">
      {values.map((v, i) => (
        <div key={labels[i] ?? i} className="flex flex-1 flex-col items-center justify-end gap-1.5">
          <i
            className={`kv-grow-y block w-full rounded-t-[6px] rounded-b-[3px] ${i === hot ? "bg-signal" : "bg-ink/15"}`}
            style={{ height: `${Math.max(4, (v / max) * 80)}%`, animationDelay: `${150 + i * 50}ms` }}
            title={`${labels[i]}: ${v}`}
          />
          <span className="font-mono text-[9px] uppercase tracking-[0.08em] text-mute">{labels[i]}</span>
        </div>
      ))}
    </div>
  );
}

/** Thin distribution bars (reference rating bars): label | 4px bar. */
export function Dist({ rows }: { rows: { label: string; value: number; tone?: "ink" | "signal" | "gold" | "ok" }[] }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  const fill = { ink: "bg-ink", signal: "bg-signal", gold: "bg-gold", ok: "bg-ok" } as const;
  return (
    <div className="flex flex-col gap-[7px]">
      {rows.map((r) => (
        <div key={r.label} className="grid grid-cols-[64px_1fr_28px] items-center gap-2">
          <span className="truncate font-mono text-[10px] uppercase tracking-[0.08em] text-mute">{r.label}</span>
          <i className="relative block h-1 overflow-hidden rounded-sm bg-ink/10">
            <b className={`kv-grow-x absolute inset-y-0 left-0 ${fill[r.tone ?? "ink"]}`} style={{ width: `${(r.value / max) * 100}%` }} />
          </i>
          <span className="text-right font-mono text-[10px] text-mute">{r.value}</span>
        </div>
      ))}
    </div>
  );
}

/** Reference availability switch (display only). */
export function Switch({ on }: { on: boolean }) {
  return (
    <span className={`relative inline-block h-[30px] w-[52px] flex-none rounded-full ${on ? "bg-signal" : "bg-ink/15"}`} aria-hidden="true">
      <i
        className={`absolute top-[3px] h-6 w-6 rounded-full bg-paper shadow-[0_2px_6px_-2px_rgba(5,5,6,.5)] transition-all duration-300 ${
          on ? "left-[25px]" : "left-[3px]"
        }`}
      />
    </span>
  );
}

/** Glowing signal dot that pulses (live / online). */
export function Pulse() {
  return (
    <span className="relative inline-block h-2.5 w-2.5 flex-none" aria-hidden="true">
      <i className="absolute inset-0 animate-ping rounded-full bg-signal opacity-60" />
      <i className="absolute inset-0 rounded-full bg-signal shadow-[0_0_10px_#ff4f1a]" />
    </span>
  );
}

/** Overlapping initials (reference "waiting" stack). */
export function AvatarStack({ items }: { items: string[] }) {
  const tones = ["bg-ink text-paper", "bg-ink-3 text-paper", "bg-signal text-ink"];
  return (
    <span className="flex pb-0.5 pl-2.5" aria-hidden="true">
      {items.slice(0, 3).map((t, i) => (
        <i
          key={`${t}-${i}`}
          className={`-ml-2.5 grid h-[34px] w-[34px] place-items-center rounded-full font-display text-[10px] not-italic shadow-[0_0_0_2px_#f5f4f1] [font-variation-settings:'wght'_800,'wdth'_100] ${tones[i]}`}
        >
          {t}
        </i>
      ))}
    </span>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="kv-card grid place-items-center border-dashed py-10 text-center">
      <p className="kv-serif text-[19px] text-slate-600">{children}</p>
    </div>
  );
}

/** Notice for warnings (amber) or info. */
export function Notice({ children, tone = "warn" }: { children: ReactNode; tone?: "warn" | "info" }) {
  const cls = tone === "warn" ? "border-gold/60 bg-amber-50 text-amber-900" : "border-line bg-card text-slate-700";
  return <div className={`rounded-xl border px-4 py-3 text-[13px] ${cls}`}>{children}</div>;
}

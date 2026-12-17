import type { ReactNode } from "react";

/**
 * Shared page building blocks for the Kavach design system (see app/globals.css).
 * Every page starts with <PageHead>, groups content in <Section>, and shows numbers with <Stat>.
 */

export function PageHead({
  eyebrow,
  title,
  lede,
  accent,
  actions,
}: {
  eyebrow: string;
  title: ReactNode;
  /** One plain sentence under the title. */
  lede?: ReactNode;
  /** Optional italic serif aside, the "voice" line. */
  accent?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="kv-rise flex flex-col gap-5 md:flex-row md:items-end md:justify-between">
      <div className="max-w-3xl space-y-3">
        <p className="kv-label flex items-center gap-2">
          <span className="kv-dot" />
          {eyebrow}
        </p>
        <h1 className={`kv-h1 ${typeof title === "string" && title.length > 48 ? "!text-[clamp(26px,2.8vw,38px)] !leading-[1.05]" : ""}`}>
          {title}
        </h1>
        {accent && <p className="kv-serif text-[22px] leading-tight text-slate-700 md:text-[26px]">{accent}</p>}
        {lede && <p className="max-w-2xl text-[15px] leading-relaxed text-mute">{lede}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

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
    <section className={`kv-rise space-y-4 ${className}`}>
      {(title || label || aside) && (
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="space-y-1.5">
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

export function Stat({
  label,
  value,
  note,
  tone = "light",
}: {
  label: string;
  value: ReactNode;
  note?: ReactNode;
  /** "ink" for the one headline number on a page; "signal" to flag a bad number. */
  tone?: "light" | "ink" | "signal";
}) {
  const box = tone === "ink" ? "kv-card-ink" : "kv-card";
  const num = tone === "signal" ? "text-signal" : "";
  return (
    <div className={`${box} flex min-h-[120px] flex-col justify-between gap-4`}>
      <p className="kv-label">{label}</p>
      <div>
        <p className={`kv-big ${num}`}>{value}</p>
        {note && <p className={`mt-2 text-[12.5px] ${tone === "ink" ? "text-mute-ink" : "text-mute"}`}>{note}</p>}
      </div>
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="kv-card grid place-items-center border-dashed py-12 text-center">
      <p className="kv-serif text-[22px] text-slate-600">{children}</p>
    </div>
  );
}

/** Amber notice for warnings (API offline, partial data). */
export function Notice({ children, tone = "warn" }: { children: ReactNode; tone?: "warn" | "info" }) {
  const cls =
    tone === "warn"
      ? "border-gold/60 bg-amber-50 text-amber-900"
      : "border-line bg-card text-slate-700";
  return <div className={`rounded-xl border px-4 py-3 text-sm ${cls}`}>{children}</div>;
}

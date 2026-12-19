"use client";

import type { CSSProperties, ReactNode } from "react";
import { useT } from "@/lib/i18n";

/**
 * The agent crew: little stick figures that keep working all the time, after the five Kavach agents.
 * Hunter (magnifier) and Chameleon (running) chase a "777" spam bug across the strip; Locksmith turns
 * a key, Librarian flips a book, Translator types. Pure SVG + CSS keyframes (globals.css, .kv-crew);
 * prefers-reduced-motion freezes it. Strokes use currentColor, so set the colour on the parent.
 */

const INK = "currentColor";
const SIGNAL = "#ff4f1a";

/** Hip at (0,0) after the caller's translate; figure stands ~34px tall. */
function Body({ head = INK, arms, legs }: { head?: string; arms?: ReactNode; legs?: ReactNode }) {
  return (
    <g stroke={INK} strokeWidth={1.8} strokeLinecap="round" fill="none">
      <circle cx="0" cy="-27" r="4.2" fill={head} stroke={head === INK ? INK : head} />
      <line x1="0" y1="-22.5" x2="0" y2="-10" />
      <g transform="translate(0 -19)">{arms}</g>
      <g transform="translate(0 -10)">{legs}</g>
    </g>
  );
}

function Limb({ cls, len = 10, angle = 0, children }: { cls?: string; len?: number; angle?: number; children?: ReactNode }) {
  return (
    <g className={cls} style={angle ? ({ rotate: `${angle}deg` } as CSSProperties) : undefined}>
      <line x1="0" y1="0" x2="0" y2={len} />
      {children}
    </g>
  );
}

function Walker({ run = false, head, prop }: { run?: boolean; head?: string; prop?: ReactNode }) {
  return (
    <g className={`kv-bob ${run ? "kv-run" : ""}`}>
      <Body
        head={head}
        arms={
          <>
            <Limb cls="kv-arm-a" len={10} />
            <Limb cls="kv-arm-b" len={10}>
              {prop}
            </Limb>
          </>
        }
        legs={
          <>
            <Limb cls="kv-leg-a" len={11} />
            <Limb cls="kv-leg-b" len={11} />
          </>
        }
      />
    </g>
  );
}

function Bug() {
  return (
    <g className="kv-bob kv-run">
      <g stroke={SIGNAL} strokeWidth={1.4} strokeLinecap="round">
        <Limb cls="kv-leg-a" len={5} />
        <g transform="translate(4 0)">
          <Limb cls="kv-leg-b" len={5} />
        </g>
        <g transform="translate(-4 0)">
          <Limb cls="kv-leg-b" len={5} />
        </g>
      </g>
      <ellipse cx="0" cy="-3" rx="8" ry="6" fill={SIGNAL} />
      <text x="0" y="-1" textAnchor="middle" fontSize="6.5" fontWeight="800" fill="#050506" fontFamily="var(--font-mono)">
        777
      </text>
    </g>
  );
}

export default function AgentCrew({
  width = 300,
  className = "",
  title,
}: {
  width?: number;
  className?: string;
  /** Accessible name; defaults to the translated crew title. */
  title?: string;
}) {
  const t = useT();
  const label = title ?? t("agents.crew.title");
  const H = 46;
  const ground = 42;
  const walk = (s: number, delay: number) =>
    ({ "--walk": `${s}s`, "--crew-w": `${width + 40}px`, animationDelay: `${delay}s` }) as CSSProperties;
  return (
    <svg
      viewBox={`0 0 ${width} ${H}`}
      width={width}
      height={H}
      className={`kv-crew overflow-visible ${className}`}
      role="img"
      aria-label={label}
    >
      <title>{label}</title>
      <line x1="0" y1={ground + 0.5} x2={width} y2={ground + 0.5} stroke="currentColor" strokeOpacity={0.18} strokeDasharray="2 4" />

      {/* Locksmith: turns a big key in a padlock */}
      <g transform={`translate(${width * 0.12} ${ground - 11})`}>
        <Body
          arms={
            <>
              <Limb len={10} angle={-60} />
              <Limb len={10} angle={-70} />
            </>
          }
          legs={
            <>
              <Limb len={11} angle={12} />
              <Limb len={11} angle={-12} />
            </>
          }
        />
        <g transform="translate(17 -17)">
          <rect x="-5" y="-1" width="10" height="9" rx="2" fill="currentColor" />
          <path d="M-3 -1 v-3 a3 3 0 0 1 6 0 v3" fill="none" stroke="currentColor" strokeWidth={1.6} />
          <g className="kv-turn">
            <circle cx="-8" cy="3" r="2.2" fill="none" stroke={SIGNAL} strokeWidth={1.4} />
            <line x1="-5.8" y1="3" x2="-1" y2="3" stroke={SIGNAL} strokeWidth={1.4} />
          </g>
        </g>
      </g>

      {/* Librarian: flips a book */}
      <g transform={`translate(${width * 0.5} ${ground - 11})`}>
        <g className="kv-peek">
          <Body
            arms={
              <>
                <Limb len={9} angle={-50} />
                <Limb len={9} angle={50} />
              </>
            }
            legs={
              <>
                <Limb len={11} angle={10} />
                <Limb len={11} angle={-10} />
              </>
            }
          />
          <g transform="translate(0 -14)">
            <rect x="-7" y="-4" width="7" height="8" fill="currentColor" opacity={0.85} />
            <rect className="kv-flip" x="0" y="-4" width="7" height="8" fill={SIGNAL} />
          </g>
        </g>
      </g>

      {/* Translator: types at a laptop, cursor blinking */}
      <g transform={`translate(${width * 0.86} ${ground - 11})`}>
        <Body
          arms={
            <>
              <Limb cls="kv-type-a" len={9} angle={-35} />
              <Limb cls="kv-type-b" len={9} angle={-45} />
            </>
          }
          legs={
            <>
              <Limb len={11} angle={10} />
              <Limb len={11} angle={-10} />
            </>
          }
        />
        <g transform="translate(14 -9)">
          <rect x="-6" y="-9" width="13" height="9" rx="1.5" fill="currentColor" />
          <rect x="-4" y="-7" width="2" height="4" fill={SIGNAL} className="kv-blink" />
          <line x1="-8" y1="0.5" x2="9" y2="0.5" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" />
        </g>
        <text x="-4" y="-34" fontSize="6" fontFamily="var(--font-mono)" fill="currentColor" opacity={0.7} className="kv-float">
          EN→తె
        </text>
      </g>

      {/* the chase: a spam bug, Hunter with a magnifier, Chameleon running */}
      <g style={walk(16, -2)} className="kv-walk">
        <g transform={`translate(0 ${ground - 1})`}>
          <Bug />
        </g>
      </g>
      <g style={walk(16, -0.9)} className="kv-walk">
        <g transform={`translate(0 ${ground - 11})`}>
          <Walker
            run
            prop={
              <g transform="translate(0 10)">
                <line x1="0" y1="0" x2="4" y2="-3" />
                <circle cx="7" cy="-5.5" r="3.4" fill="none" stroke={SIGNAL} strokeWidth={1.6} />
              </g>
            }
          />
        </g>
      </g>
      <g style={walk(16, 0)} className="kv-walk">
        <g transform={`translate(0 ${ground - 11})`}>
          <Walker run head={SIGNAL} />
        </g>
      </g>
    </svg>
  );
}

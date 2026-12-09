import type { TimeseriesPoint } from "@/lib/types";

// Plain SVG, no chart library. One stacked bar per day: green at the bottom, then amber, red,
// and unknown on top.
const SERIES = [
  { key: "green", label: "Green (clean)", fill: "#16a34a" },
  { key: "amber", label: "Amber (suspicious)", fill: "#f59e0b" },
  { key: "red", label: "Red (compromised)", fill: "#dc2626" },
  { key: "unknown", label: "Unknown", fill: "#94a3b8" },
] as const;

const W = 900;
const H = 240;
const PAD = { top: 12, right: 12, bottom: 28, left: 44 };

export default function StackedBars({ data }: { data: TimeseriesPoint[] }) {
  if (data.length === 0) {
    return <p className="text-sm text-slate-400">No data for this period yet.</p>;
  }

  const totals = data.map((d) => SERIES.reduce((sum, s) => sum + (Number(d[s.key]) || 0), 0));
  const max = Math.max(1, ...totals);
  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const slot = plotW / data.length;
  const barW = Math.max(1, slot * 0.8);

  const yOf = (v: number) => PAD.top + plotH - (v / max) * plotH;

  return (
    <figure className="space-y-2">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label="Daily count of checked pages by status">
        {/* y-axis: 0, half, max */}
        {[0, max / 2, max].map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={W - PAD.right} y1={yOf(t)} y2={yOf(t)} stroke="#e2e8f0" />
            <text x={PAD.left - 6} y={yOf(t) + 4} textAnchor="end" fontSize="11" fill="#64748b">
              {Math.round(t)}
            </text>
          </g>
        ))}

        {data.map((d, i) => {
          const x = PAD.left + i * slot + (slot - barW) / 2;
          let acc = 0;
          return (
            <g key={d.date}>
              {SERIES.map((s) => {
                const v = Number(d[s.key]) || 0;
                if (v <= 0) return null;
                const top = yOf(acc + v);
                const h = yOf(acc) - top;
                acc += v;
                return (
                  <rect key={s.key} x={x} y={top} width={barW} height={Math.max(0, h)} fill={s.fill}>
                    <title>{`${d.date} ${s.label}: ${v}`}</title>
                  </rect>
                );
              })}
            </g>
          );
        })}

        {/* x-axis: first, middle, last date */}
        {[0, Math.floor((data.length - 1) / 2), data.length - 1]
          .filter((v, i, arr) => arr.indexOf(v) === i)
          .map((i) => (
            <text key={i} x={PAD.left + i * slot + slot / 2} y={H - 8} textAnchor="middle" fontSize="11" fill="#64748b">
              {data[i].date}
            </text>
          ))}
      </svg>

      <figcaption className="flex flex-wrap gap-4 text-xs text-slate-600">
        {SERIES.map((s) => (
          <span key={s.key} className="inline-flex items-center gap-1">
            <span className="inline-block h-3 w-3 rounded-sm" style={{ background: s.fill }} />
            {s.label}
          </span>
        ))}
      </figcaption>
    </figure>
  );
}

import type { TimeseriesPoint } from "@/lib/types";
import { Empty } from "@/components/ui";
import { useT, type MessageKey } from "@/lib/i18n";

// Plain SVG, no chart library. One stacked bar per day: clean (ok green) at the bottom, then suspicious
// (gold), compromised (signal), and unknown (mute) on top. SVG needs literal colours, so the hex
// values below match the tokens in globals.css. Labels are translated keys.
const SERIES = [
  { key: "green", labelKey: "charts.green", fill: "#2f8f5b", swatch: "bg-ok" },
  { key: "amber", labelKey: "charts.amber", fill: "#ffb443", swatch: "bg-gold" },
  { key: "red", labelKey: "charts.red", fill: "#ff4f1a", swatch: "bg-signal" },
  { key: "unknown", labelKey: "charts.unknown", fill: "#6b6962", swatch: "bg-mute" },
] as const satisfies readonly { key: string; labelKey: MessageKey; fill: string; swatch: string }[];

const W = 900;
const H = 240;
const PAD = { top: 12, right: 12, bottom: 28, left: 44 };

export default function StackedBars({ data }: { data: TimeseriesPoint[] }) {
  const t = useT();
  if (data.length === 0) {
    return <Empty>{t("charts.empty")}</Empty>;
  }

  const totals = data.map((d) => SERIES.reduce((sum, s) => sum + (Number(d[s.key]) || 0), 0));
  const max = Math.max(1, ...totals);
  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const slot = plotW / data.length;
  const barW = Math.max(1, slot * 0.8);

  const yOf = (v: number) => PAD.top + plotH - (v / max) * plotH;

  return (
    <figure className="space-y-4">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={t("charts.aria")}>
        {/* y-axis: 0, half, max */}
        {[0, max / 2, max].map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={W - PAD.right} y1={yOf(t)} y2={yOf(t)} stroke="rgba(5,5,6,0.12)" />
            <text x={PAD.left - 6} y={yOf(t) + 4} textAnchor="end" fontSize="11" fill="#6b6962">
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
                    <title>{t("charts.tooltip", { date: d.date, label: t(s.labelKey), count: v })}</title>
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
            <text key={i} x={PAD.left + i * slot + slot / 2} y={H - 8} textAnchor="middle" fontSize="11" fill="#6b6962">
              {data[i].date}
            </text>
          ))}
      </svg>

      <figcaption className="flex flex-wrap gap-2 border-t border-line pt-3">
        {SERIES.map((s) => (
          <span key={s.key} className="kv-chip">
            <span className={`inline-block h-2 w-2 rounded-full ${s.swatch}`} />
            {t(s.labelKey)}
          </span>
        ))}
      </figcaption>
    </figure>
  );
}

import { evidenceUrl } from "@/lib/api";
import type { Finding } from "@/lib/types";
import { SeverityBadge } from "./Badges";

export default function FindingsList({ findings }: { findings: Finding[] }) {
  const sorted = [...findings].sort((a, b) => b.severity - a.severity);
  return (
    <div className="flex flex-col gap-2">
      <h2 className="text-lg font-semibold">Findings</h2>
      {sorted.length === 0 && <p className="text-sm text-slate-400">No findings yet.</p>}
      {sorted.length > 0 && (
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="border-b border-slate-200 text-left text-xs text-slate-500">
              <th className="py-1 pr-2">Severity</th>
              <th className="py-1 pr-2">Kind</th>
              <th className="py-1 pr-2">Agent</th>
              <th className="py-1 pr-2">Summary</th>
              <th className="py-1">Evidence</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((f, i) => (
              <tr key={`${f.agent}-${f.kind}-${i}`} className="border-b border-slate-100 align-top">
                <td className="py-1 pr-2">
                  <SeverityBadge severity={f.severity} />
                </td>
                <td className="py-1 pr-2 font-mono text-xs">{f.kind}</td>
                <td className="py-1 pr-2">{f.agent}</td>
                <td className="py-1 pr-2">
                  {f.summary}
                  {f.url && <div className="break-all text-xs text-slate-500">{f.url}</div>}
                </td>
                <td className="py-1 text-xs">
                  {f.evidence
                    .filter((p) => /\.(png|jpe?g|webp)$/i.test(p))
                    .map((p) => (
                      <a
                        key={p}
                        href={evidenceUrl(p)}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="block text-blue-700 underline"
                      >
                        screenshot
                      </a>
                    ))}
                  {f.evidence.filter((p) => !/\.(png|jpe?g|webp)$/i.test(p)).length > 0 && (
                    <span className="text-slate-500">
                      {f.evidence.filter((p) => !/\.(png|jpe?g|webp)$/i.test(p)).length} other
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

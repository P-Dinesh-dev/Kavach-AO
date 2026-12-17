import { evidenceUrl } from "@/lib/api";
import type { Finding } from "@/lib/types";
import { SeverityBadge } from "./Badges";

export default function FindingsList({ findings }: { findings: Finding[] }) {
  const sorted = [...findings].sort((a, b) => b.severity - a.severity);
  return (
    <div className="flex flex-col gap-3">
      <h2 className="kv-label">Findings</h2>
      {sorted.length === 0 && <p className="text-sm text-mute">No findings yet.</p>}
      {sorted.length > 0 && (
        <div className="kv-card overflow-x-auto p-2">
          <table className="kv-table">
            <thead>
              <tr>
                <th>Severity</th>
                <th>Kind</th>
                <th>Agent</th>
                <th>Summary</th>
                <th>Evidence</th>
              </tr>
            </thead>
            <tbody>
              {sorted.map((f, i) => (
                <tr key={`${f.agent}-${f.kind}-${i}`}>
                  <td>
                    <SeverityBadge severity={f.severity} />
                  </td>
                  <td className="font-mono text-xs">{f.kind}</td>
                  <td>{f.agent}</td>
                  <td>
                    {f.summary}
                    {f.url && <div className="mt-1 break-all font-mono text-xs text-mute">{f.url}</div>}
                  </td>
                  <td className="text-xs">
                    {f.evidence
                      .filter((p) => /\.(png|jpe?g|webp)$/i.test(p))
                      .map((p) => (
                        <a
                          key={p}
                          href={evidenceUrl(p)}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="kv-link block"
                        >
                          screenshot
                        </a>
                      ))}
                    {f.evidence.filter((p) => !/\.(png|jpe?g|webp)$/i.test(p)).length > 0 && (
                      <span className="text-mute">
                        {f.evidence.filter((p) => !/\.(png|jpe?g|webp)$/i.test(p)).length} other
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

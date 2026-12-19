"use client";

import { evidenceUrl } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { initials } from "@/components/ui";
import type { Finding } from "@/lib/types";

const IMAGE = /\.(png|jpe?g|webp)$/i;

export default function FindingsList({ findings }: { findings: Finding[] }) {
  const t = useT();
  const sorted = [...findings].sort((a, b) => b.severity - a.severity);
  return (
    <section className="kv-card flex min-w-0 flex-col gap-3">
      <div className="flex items-center justify-between gap-3">
        <h2 className="kv-label">{t("findings.title")}</h2>
        {sorted.length > 0 && <p className="kv-label">{t("findings.inAll", { count: sorted.length })}</p>}
      </div>
      {sorted.length === 0 && <p className="text-[13px] text-mute">{t("findings.empty")}</p>}
      {sorted.length > 0 && (
        <ul className="flex max-h-[560px] flex-col gap-2 overflow-y-auto pr-1">
          {sorted.map((f, i) => {
            const images = f.evidence.filter((p) => IMAGE.test(p));
            const others = f.evidence.length - images.length;
            return (
              <li key={`${f.agent}-${f.kind}-${i}`} className="flex min-w-0 flex-col gap-1.5">
                <div className={`kv-row ${i === 0 ? "is-sel" : ""}`}>
                  <span className="kv-av">{initials(f.agent)}</span>
                  <span className="flex min-w-0 flex-col gap-1">
                    <b className="break-words">{f.summary}</b>
                    <small className="whitespace-normal break-all">
                      {f.kind} · {f.agent}
                    </small>
                  </span>
                  <span className="kv-fig">
                    <span className={f.severity >= 60 ? "text-signal" : ""}>{f.severity}</span>
                    <small className="mt-1 text-right !text-[8.5px]">{t("findings.evidenceCount", { count: f.evidence.length })}</small>
                  </span>
                </div>
                {(f.url || images.length > 0 || others > 0) && (
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-3 text-[12px]">
                    {f.url && <span className="min-w-0 break-all font-mono text-[11px] text-mute">{f.url}</span>}
                    {images.map((p) => (
                      <a key={p} href={evidenceUrl(p)} target="_blank" rel="noopener noreferrer" className="kv-link">
                        {t("findings.screenshot")}
                      </a>
                    ))}
                    {others > 0 && <span className="text-mute">{t("findings.others", { count: others })}</span>}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

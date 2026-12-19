"use client";

import { useT } from "@/lib/i18n";

export default function ReportPanel({ text }: { text: string }) {
  const t = useT();
  return (
    <section className="kv-card flex min-w-0 flex-col gap-3">
      <h2 className="kv-label">{t("report.title")}</h2>
      <div className="kv-inset min-h-24 whitespace-pre-wrap break-words p-4 text-[13px] leading-relaxed text-ink">
        {text || <span className="text-mute">{t("report.empty")}</span>}
      </div>
    </section>
  );
}

"use client";

import Link from "next/link";
import { initials } from "@/components/ui";
import { formatDateTimeIn, levelName, statusName, useLang, useT } from "@/lib/i18n";
import type { Scan } from "@/lib/types";
import { LevelBadge } from "./Badges";

export default function ScanTable({ scans }: { scans: Scan[] }) {
  const t = useT();
  const [lang] = useLang();
  if (scans.length === 0) return <p className="kv-serif p-6 text-[20px] text-mute">{t("home.noScans")}</p>;
  return (
    <div className="min-w-0">
      <ul className="flex flex-col gap-2">
        {scans.map((s, i) => (
          <li key={s.id} className="kv-inset flex min-w-0 flex-col gap-3 p-3">
            <div className={`kv-row ${i === 0 ? "is-sel" : ""}`}>
              <span className="kv-av">{initials(s.domain || s.target)}</span>
              <span className="flex min-w-0 flex-col gap-1">
                <b className="break-all">{s.target || s.domain}</b>
                <small className="whitespace-normal">
                  {s.kind === "scan" || s.kind === "hunt" ? t(`common.kind.${s.kind}`) : s.kind} · {statusName(t, s.status)} ·{" "}
                  {formatDateTimeIn(s.started, lang)}
                </small>
              </span>
              <span className="kv-fig">
                {s.risk_score ?? "-"}
                <small className="mt-1 text-right !text-[8.5px]">{s.level ? levelName(t, s.level) : t("common.noVerdict")}</small>
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <LevelBadge level={s.level} />
              <Link href={`/scan/${encodeURIComponent(s.id)}`} className="kv-btn kv-btn-ghost kv-btn-sm">
                {t("scanTable.theatre")}
              </Link>
              <Link href={`/scan/${encodeURIComponent(s.id)}/verdict`} className="kv-btn kv-btn-ghost kv-btn-sm">
                {t("scanTable.verdict")}
              </Link>
              <Link href={`/replay/${encodeURIComponent(s.id)}`} className="kv-btn kv-btn-ghost kv-btn-sm">
                {t("scanTable.replay")}
              </Link>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

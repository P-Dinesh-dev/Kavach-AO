"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { errorMessage, listScans } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { PageHead } from "@/components/ui";

// Opens the Agent theatre for the scan that is running now, or the most recent one.
export default function TheatrePage() {
  const t = useT();
  const router = useRouter();
  const [failure, setFailure] = useState<string | null>(null);
  const [empty, setEmpty] = useState(false);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const scans = await listScans();
        if (!alive) return;
        const latest = (s: { started: string | null }) => (s.started ? Date.parse(s.started) : 0);
        // Root-cause traces run the Pathfinder alone: the theatre opens the latest run with the full crew.
        const crew = scans.filter((s) => s.kind !== "rootcause");
        const sorted = [...(crew.length ? crew : scans)].sort((a, b) => latest(b) - latest(a));
        const pick = sorted.find((s) => s.status === "running") ?? sorted[0];
        if (pick) {
          router.replace(`/scan/${encodeURIComponent(pick.id)}`);
        } else {
          setEmpty(true);
        }
      } catch (err) {
        if (alive) setFailure(errorMessage(err));
      }
    })();
    return () => {
      alive = false;
    };
  }, [router]);

  const message = failure ?? (empty ? t("home.noScans") : t("theatre.finding"));

  return (
    <div className="space-y-6">
      <PageHead eyebrow={t("theatre.eyebrow")} title={t("theatre.title")} lede={message} />

      {!empty && (
        <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2 xl:grid-cols-3" aria-hidden="true">
          {[0, 1, 2].map((i) => (
            <div key={i} className="kv-card flex flex-col gap-3">
              <div className="kv-tile aspect-video w-full animate-pulse" />
              <div className="kv-inset h-4 w-1/2 animate-pulse" />
            </div>
          ))}
        </div>
      )}

      {empty && (
        <div>
          <Link href="/scan" className="kv-btn kv-btn-signal">
            {t("theatre.start")}
          </Link>
        </div>
      )}
    </div>
  );
}

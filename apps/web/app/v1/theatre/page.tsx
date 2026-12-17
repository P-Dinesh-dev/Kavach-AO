"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { errorMessage, listScans } from "@/lib/api";
import { PageHead } from "@/components/v1/ui";

// Opens the Agent theatre for the scan that is running now, or the most recent one.
export default function TheatrePage() {
  const router = useRouter();
  const [message, setMessage] = useState("Finding the latest scan…");
  const [empty, setEmpty] = useState(false);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const scans = await listScans();
        if (!alive) return;
        const latest = (s: { started: string | null }) => (s.started ? Date.parse(s.started) : 0);
        const sorted = [...scans].sort((a, b) => latest(b) - latest(a));
        const pick = sorted.find((s) => s.status === "running") ?? sorted[0];
        if (pick) {
          router.replace(`/scan/${encodeURIComponent(pick.id)}`);
        } else {
          setEmpty(true);
          setMessage("No scans yet.");
        }
      } catch (err) {
        if (alive) setMessage(errorMessage(err));
      }
    })();
    return () => {
      alive = false;
    };
  }, [router]);

  return (
    <div className="space-y-8">
      <PageHead eyebrow="Agent theatre" title="Agent theatre" lede={message} />

      {!empty && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3" aria-hidden="true">
          {[0, 1, 2].map((i) => (
            <div key={i} className="kv-card flex flex-col gap-3">
              <div className="kv-inset aspect-video w-full animate-pulse" />
              <div className="kv-inset h-4 w-1/2 animate-pulse" />
            </div>
          ))}
        </div>
      )}

      {empty && (
        <div>
          <Link href="/scan" className="kv-btn kv-btn-signal">
            Start a scan
          </Link>
        </div>
      )}
    </div>
  );
}

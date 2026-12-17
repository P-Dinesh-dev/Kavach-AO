"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { errorMessage, listScans } from "@/lib/api";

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
    <div className="space-y-3">
      <h1 className="text-2xl font-semibold">Agent theatre</h1>
      <p className="text-sm text-slate-600">{message}</p>
      {empty && (
        <Link href="/scan" className="text-sm underline">
          Start a scan
        </Link>
      )}
    </div>
  );
}

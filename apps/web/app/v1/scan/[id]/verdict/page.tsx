"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import FindingsList from "@/components/v1/FindingsList";
import ScanCostCard from "@/components/v1/ScanCostCard";
import { LevelBadge } from "@/components/v1/Badges";
import ThreeTruths from "@/components/v1/ThreeTruths";
import type { EvidenceItem } from "@/components/v1/EvidenceTray";
import { errorMessage, getEvents, getScan, reportUrl, stixUrl } from "@/lib/api";
import { screenshotsOf } from "@/lib/derive";
import type { ScanDetail } from "@/lib/types";

export default function VerdictPage() {
  const { id } = useParams<{ id: string }>();
  const [scan, setScan] = useState<ScanDetail | null>(null);
  const [shots, setShots] = useState<EvidenceItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const [detail, events] = await Promise.all([getScan(id), getEvents(id)]);
        if (!alive) return;
        setScan(detail);
        setShots(screenshotsOf(events));
        setError(null);
      } catch (err) {
        if (alive) setError(errorMessage(err));
      }
    })();
    return () => {
      alive = false;
    };
  }, [id]);

  if (error) {
    return (
      <div className="space-y-2">
        <h1 className="text-2xl font-semibold">Verdict</h1>
        <p className="text-sm text-amber-800">Could not load this scan: {error}</p>
        <Link href={`/scan/${encodeURIComponent(id)}`} className="text-sm text-blue-700 underline">
          Back to the theatre
        </Link>
      </div>
    );
  }
  if (!scan) return <p className="text-sm text-slate-500">Loading verdict...</p>;

  const verdict = scan.verdict;
  const level = verdict?.level ?? scan.level;
  const risk = verdict?.risk_score ?? scan.risk_score;
  const headline = verdict?.headline ?? scan.headline ?? "No verdict yet";
  const findings = scan.findings.length > 0 ? scan.findings : (verdict?.findings ?? []);

  return (
    <div className="space-y-8">
      <section className="space-y-2">
        <h1 className="text-2xl font-semibold">Verdict: {scan.target || scan.domain}</h1>
        <div className="flex flex-wrap items-center gap-3">
          <LevelBadge level={level} />
          <span className="text-sm">Risk score {risk ?? "-"}/100</span>
        </div>
        <p className="text-base">{headline}</p>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Three truths</h2>
        <p className="text-sm text-slate-600">The same page as each kind of visitor sees it.</p>
        <ThreeTruths shots={shots} />
      </section>

      <section>
        <FindingsList findings={findings} />
      </section>

      <section>
        <ScanCostCard scanId={id} />
      </section>

      <section className="flex flex-wrap gap-4 text-sm">
        <a href={reportUrl(id, "pdf")} className="text-blue-700 underline" target="_blank" rel="noopener noreferrer">
          PDF report
        </a>
        <a href={reportUrl(id, "html")} className="text-blue-700 underline" target="_blank" rel="noopener noreferrer">
          HTML report
        </a>
        <a href={stixUrl(id)} className="text-blue-700 underline" target="_blank" rel="noopener noreferrer">
          STIX JSON
        </a>
        <Link href={`/scan/${encodeURIComponent(id)}`} className="text-blue-700 underline">
          Agent theatre
        </Link>
      </section>
    </div>
  );
}

"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import FindingsList from "@/components/v1/FindingsList";
import ScanCostCard from "@/components/v1/ScanCostCard";
import { LevelBadge } from "@/components/v1/Badges";
import ThreeTruths from "@/components/v1/ThreeTruths";
import type { EvidenceItem } from "@/components/v1/EvidenceTray";
import { Notice, PageHead, Section } from "@/components/v1/ui";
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
        setScan(flatten(detail));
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
      <div className="space-y-8">
        <PageHead eyebrow="Scan verdict" title="Verdict" />
        <Notice>Could not load this scan: {error}</Notice>
        <Link href={`/scan/${encodeURIComponent(id)}`} className="kv-btn kv-btn-ghost kv-btn-sm">
          Back to the theatre
        </Link>
      </div>
    );
  }
  if (!scan) return <p className="text-sm text-mute">Loading verdict...</p>;

  const verdict = scan.verdict;
  const level = verdict?.level ?? scan.level;
  const risk = verdict?.risk_score ?? scan.risk_score;
  const headline = verdict?.headline ?? scan.headline ?? "No verdict yet";
  const findings = scan.findings.length > 0 ? scan.findings : (verdict?.findings ?? []);

  return (
    <div className="space-y-8">
      <PageHead eyebrow="Scan verdict" title={scan.target || scan.domain || "Verdict"} />

      <section className="kv-card-ink space-y-6">
        <div className="flex flex-wrap items-center gap-3">
          <LevelBadge level={level} />
        </div>
        <div className="grid gap-6 md:grid-cols-[1fr_auto] md:items-end">
          <p className="kv-display max-w-3xl text-[clamp(24px,2.6vw,38px)] text-paper">{headline}</p>
          <div>
            <p className="kv-label">Risk score</p>
            <p className="kv-big text-[72px] text-signal md:text-[96px]">
              {risk ?? "-"}
              <span className="text-[22px] text-mute-ink">/100</span>
            </p>
          </div>
        </div>
      </section>

      <Section label="Visitors" title="Three truths">
        <p className="text-sm text-mute">The same page as each kind of visitor sees it.</p>
        <div className="kv-card">
          <ThreeTruths shots={shots} />
        </div>
      </Section>

      <Section>
        <FindingsList findings={findings} />
      </Section>

      <Section label="Cost">
        <ScanCostCard scanId={id} />
      </Section>

      <Section label="Actions" title="Reports and links">
        <div className="flex flex-wrap gap-2">
          <a href={reportUrl(id, "pdf")} className="kv-btn" target="_blank" rel="noopener noreferrer">
            PDF report
          </a>
          <a href={reportUrl(id, "html")} className="kv-btn kv-btn-ghost" target="_blank" rel="noopener noreferrer">
            HTML report
          </a>
          <a href={stixUrl(id)} className="kv-btn kv-btn-ghost" target="_blank" rel="noopener noreferrer">
            STIX JSON
          </a>
          <Link href={`/scan/${encodeURIComponent(id)}`} className="kv-btn kv-btn-ghost">
            Agent theatre
          </Link>
        </div>
      </Section>
    </div>
  );
}

// GET /api/scans/{id} returns { scan, findings, verdict }; older shapes put the scan fields at the top.
function flatten(d: ScanDetail): ScanDetail {
  const wrapped = (d as unknown as { scan?: ScanDetail }).scan;
  return wrapped ? { ...wrapped, findings: d.findings ?? [], verdict: d.verdict ?? null } : d;
}

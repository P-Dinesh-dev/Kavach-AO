"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import ScanCostCard from "@/components/ScanCostCard";
import { LevelBadge } from "@/components/Badges";
import type { EvidenceItem } from "@/components/EvidenceTray";
import { Notice, PageHead, Ring, Row, Section, initials } from "@/components/ui";
import { errorMessage, evidenceUrl, getEvents, getScan, reportUrl, stixUrl } from "@/lib/api";
import { screenshotsOf } from "@/lib/derive";
import { PROFILE_LABELS } from "@/lib/format";
import type { Finding, Profile, ScanDetail } from "@/lib/types";

const TRUTH_PROFILES: Profile[] = ["googlebot", "mobile_google", "desktop"];

// The bare host of a scan target ("https://x.gov.in/a" -> "x.gov.in"), used to highlight it in the headline.
function hostOnly(raw: string): string {
  return raw.replace(/^https?:\/\//, "").split(/[/?#]/)[0];
}

// Wraps each occurrence of `phrase` in the headline with the signal highlight.
function highlight(text: string, phrase: string): ReactNode {
  if (!phrase) return text;
  const escaped = phrase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return text.split(new RegExp(`(${escaped})`, "i")).map((part, i) =>
    i % 2 === 1 ? (
      <mark key={i} className="kv-mark">
        {part}
      </mark>
    ) : (
      part
    ),
  );
}

/** The three visitor views as dark media tiles, each with a kv-label caption. */
function ThreeTruthTiles({ shots }: { shots: EvidenceItem[] }) {
  return (
    <div className="grid grid-cols-1 gap-3.5 md:grid-cols-3">
      {TRUTH_PROFILES.map((p) => {
        const shot = [...shots].reverse().find((s) => s.profile === p);
        return (
          <figure key={p} className="flex flex-col gap-2">
            <div className="kv-tile p-2.5">
              {shot ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={evidenceUrl(shot.path)}
                  alt={`${PROFILE_LABELS[p]} view`}
                  className="aspect-video w-full rounded-[12px] border border-line-ink object-cover object-top"
                />
              ) : (
                <div className="flex aspect-video items-center justify-center rounded-[12px] border border-line-ink p-3 text-center text-xs text-mute-ink">
                  No screenshot for this profile
                </div>
              )}
            </div>
            <figcaption className="kv-label">{PROFILE_LABELS[p]}</figcaption>
          </figure>
        );
      })}
    </div>
  );
}

/** One finding as a queue row, with its summary, URL and evidence links underneath. */
function FindingRow({ f }: { f: Finding }) {
  const shots = f.evidence.filter((p) => /\.(png|jpe?g|webp)$/i.test(p));
  const other = f.evidence.length - shots.length;
  return (
    <li className="flex flex-col gap-2">
      <Row avatar={initials(f.agent)} title={f.kind} meta={f.agent} figure={f.severity} />
      <div className="space-y-1 px-3 pb-1 text-[13px] text-ink">
        <p>{f.summary}</p>
        {f.url && <p className="break-all font-mono text-xs text-mute">{f.url}</p>}
        {shots.map((p) => (
          <a key={p} href={evidenceUrl(p)} target="_blank" rel="noopener noreferrer" className="kv-link block text-xs">
            screenshot
          </a>
        ))}
        {other > 0 && <span className="block text-xs text-mute">{other} other</span>}
      </div>
    </li>
  );
}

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
      <div className="space-y-6">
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
  const sortedFindings = [...findings].sort((a, b) => b.severity - a.severity);
  const host = hostOnly(scan.domain || scan.target || "");

  return (
    <div className="space-y-6">
      <PageHead
        eyebrow="Scan verdict"
        title={scan.target || scan.domain || "Verdict"}
        actions={
          <>
            <a href={reportUrl(id, "pdf")} className="kv-btn kv-btn-signal" target="_blank" rel="noopener noreferrer">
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
          </>
        }
      />

      <section className="kv-card-ink grid gap-6 md:grid-cols-[1fr_auto] md:items-center">
        <div className="min-w-0 space-y-5">
          <div className="flex flex-wrap items-center gap-3">
            <LevelBadge level={level} />
          </div>
          <p className="kv-sentence max-w-3xl text-paper">{highlight(headline, host)}</p>
        </div>
        <div className="flex flex-col items-center gap-2">
          <Ring
            value={risk ?? 0}
            size={136}
            label={
              <span className="flex flex-col items-center leading-none">
                <span className="kv-kpi text-[34px] text-paper">{risk ?? "-"}</span>
                <span className="mt-1 font-mono text-[11px] text-mute-ink">/100</span>
              </span>
            }
          />
          <p className="kv-label">Risk score</p>
        </div>
      </section>

      <Section label="Visitors" title="Three truths">
        <p className="text-[13px] text-mute">The same page as each kind of visitor sees it.</p>
        <div className="kv-card">
          <ThreeTruthTiles shots={shots} />
        </div>
      </Section>

      <Section label="Findings">
        {sortedFindings.length === 0 ? (
          <p className="text-[13px] text-mute">No findings yet.</p>
        ) : (
          <div className="kv-card p-2.5">
            <ul className="flex flex-col gap-2">
              {sortedFindings.map((f, i) => (
                <FindingRow key={`${f.agent}-${f.kind}-${i}`} f={f} />
              ))}
            </ul>
          </div>
        )}
      </Section>

      <Section label="Cost">
        <ScanCostCard scanId={id} />
      </Section>
    </div>
  );
}

// GET /api/scans/{id} returns { scan, findings, verdict }; older shapes put the scan fields at the top.
function flatten(d: ScanDetail): ScanDetail {
  const wrapped = (d as unknown as { scan?: ScanDetail }).scan;
  return wrapped ? { ...wrapped, findings: d.findings ?? [], verdict: d.verdict ?? null } : d;
}

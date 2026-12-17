"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { LevelBadge } from "@/components/Badges";
import { Notice, PageHead, Row, Spark, Stat, initials } from "@/components/ui";
import { errorMessage, evidenceUrl, getScan, getWatchlist, listScans, reportUrl } from "@/lib/api";
import { buildEvidence, siteKey, type SiteEvidence, type SpamUrl, type UrlStatus } from "@/lib/evidence";
import type { ScanDetail } from "@/lib/types";

const STATUS_STYLE: Record<UrlStatus, { label: string; cls: string }> = {
  confirmed: { label: "Confirmed live", cls: "bg-signal text-ink" },
  indexed_live: { label: "Indexed, live", cls: "bg-signal-soft text-signal" },
  indexed: { label: "Indexed, gone", cls: "bg-ink/5 text-mute" },
  suspect: { label: "Suspect (not checked live yet)", cls: "bg-gold/30 text-ink" },
};

function shotLabel(path: string): string {
  if (path.includes("googlebot")) return "What Google sees";
  if (path.includes("mobile_google")) return "Phone from Google";
  if (path.includes("desktop")) return "Normal visitor";
  return "Screenshot";
}

function CopyButton({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      className="kv-btn kv-btn-ghost kv-btn-sm shrink-0"
      onClick={() => {
        void navigator.clipboard?.writeText(text).then(() => {
          setDone(true);
          setTimeout(() => setDone(false), 1200);
        });
      }}
    >
      {done ? "copied" : "copy"}
    </button>
  );
}

function UrlRow({ u, hiding }: { u: SpamUrl; hiding: boolean }) {
  const s = STATUS_STYLE[u.status];
  return (
    <li className="flex flex-col gap-1 border-t border-line py-2 first:border-t-0">
      <div className="flex items-start gap-2">
        <span className={`kv-chip shrink-0 ${s.cls}`}>{s.label}</span>
        {/* Plain text on purpose: on a phone, many of these redirect to betting sites. */}
        <code className="min-w-0 flex-1 break-all font-mono text-xs text-ink">{u.url}</code>
        <CopyButton text={u.url} />
      </div>
      <div className="pl-1 text-[11.5px] text-mute">
        {u.title ? <span className="italic">&ldquo;{u.title}&rdquo; · </span> : null}
        {u.what} ·{" "}
        <Link href={`/scan/${u.scanId}/verdict`} className="kv-link">
          source scan
        </Link>
        {hiding && u.status === "indexed_live" && !u.views && (
          <span> · served to Google; opening it in your browser may show 404</span>
        )}
      </div>
      {u.views && (
        <div className="flex flex-wrap gap-1 pl-1">
          {u.views.map((v) => (
            <span
              key={v}
              className={`kv-chip ${/spam page|sent to/.test(v) ? "bg-signal-soft text-signal" : "bg-ink/5 text-mute"}`}
            >
              {v}
            </span>
          ))}
        </div>
      )}
    </li>
  );
}

// Plain-language explanation for sites that hide their spam from ordinary visitors.
function HidingNote() {
  return (
    <div className="space-y-1 rounded-xl border border-signal/40 bg-signal-soft p-4 text-[13px] text-ink">
      <p className="font-semibold">Why these links show &ldquo;404 Not Found&rdquo; when you open them</p>
      <p>
        The hacker planted fake betting pages under this site&rsquo;s name. The site shows them only to Google, so Google
        lists them in search results under this trusted name. A person who taps one of those results on a phone is sent
        to a betting or gambling app. Anyone who opens the link directly, like you or the site&rsquo;s own staff, gets a
        harmless-looking 404, so the hack stays hidden.
      </p>
    </div>
  );
}

/** The selected site in full: header, explanation, actions, every screenshot and the whole URL list. */
function SiteDetail({ site }: { site: SiteEvidence }) {
  const counts = site.urls.reduce<Record<string, number>>((acc, u) => {
    acc[u.status] = (acc[u.status] ?? 0) + 1;
    return acc;
  }, {});

  return (
    <section className="kv-card space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="kv-h2 break-all">{site.host}</h3>
        {site.confirmed ? (
          <span className="kv-chip bg-signal text-ink">
            Confirmed hacked{site.risk != null ? ` · ${site.risk}` : ""}
          </span>
        ) : site.latestScanId ? (
          <>
            <LevelBadge level={site.level === "suspect" ? null : site.level} />
            {site.risk != null && <span className="kv-chip">Risk {site.risk}</span>}
          </>
        ) : (
          <span className="kv-chip bg-gold/30 text-ink">Suspect · not scanned yet</span>
        )}
        {site.lab && <span className="kv-chip">lab test site</span>}
        <CopyButton text={site.host} />
      </div>
      {site.headline && <p className="text-[13px] text-ink">{site.headline}</p>}
      {site.hidesFromVisitors && <HidingNote />}
      <p className="text-xs text-mute">
        {site.urls.length} URL{site.urls.length === 1 ? "" : "s"}:{" "}
        {(Object.keys(STATUS_STYLE) as UrlStatus[])
          .filter((k) => counts[k])
          .map((k) => `${counts[k]} ${STATUS_STYLE[k].label.toLowerCase()}`)
          .join(", ") || "none"}
        {site.scanIds.length > 0 && ` · ${site.scanIds.length} scan${site.scanIds.length === 1 ? "" : "s"}`}
      </p>
      {site.subdomains.length > 1 && (
        <p className="text-xs text-mute">
          Spread over {site.subdomains.length} sites of {site.host}:{" "}
          {site.subdomains.map((d) => `${d.host} (${d.urls})`).join(", ")}
        </p>
      )}

      {site.latestScanId && (
        <div className="flex flex-wrap gap-2">
          <Link href={`/scan/${site.latestScanId}/verdict`} className="kv-btn kv-btn-sm">
            Verdict
          </Link>
          <Link href={`/scan/${site.latestScanId}`} className="kv-btn kv-btn-ghost kv-btn-sm">
            Theatre
          </Link>
          <a
            href={reportUrl(site.latestScanId, "html")}
            target="_blank"
            rel="noopener noreferrer"
            className="kv-btn kv-btn-ghost kv-btn-sm"
          >
            HTML report (EN + Telugu)
          </a>
          <a href={reportUrl(site.latestScanId, "zip")} className="kv-btn kv-btn-ghost kv-btn-sm">
            Evidence pack (.zip, with draft CERT-In email)
          </a>
        </div>
      )}

      {site.screenshots.length > 0 && (
        <div className="space-y-2">
          <p className="kv-label">Screenshots ({site.screenshots.length})</p>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {site.screenshots.map((p) => (
              <a
                key={p}
                href={evidenceUrl(p)}
                target="_blank"
                rel="noopener noreferrer"
                className="kv-tile block p-2.5"
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={evidenceUrl(p)}
                  alt={shotLabel(p)}
                  className="aspect-video w-full rounded-[12px] border border-line-ink object-cover object-top"
                />
                <span className="kv-label mt-2 block text-mute-ink">{shotLabel(p)}</span>
              </a>
            ))}
          </div>
        </div>
      )}

      {site.urls.length > 0 && (
        <div className="space-y-2">
          <p className="kv-label">Spam URLs ({site.urls.length})</p>
          <div className="kv-inset max-h-[420px] overflow-y-auto p-3">
            <ul>
              {site.urls.map((u) => (
                <UrlRow key={u.url} u={u} hiding={site.hidesFromVisitors} />
              ))}
            </ul>
          </div>
        </div>
      )}
    </section>
  );
}

/** One queue entry: avatar, host, meta counts, figure = risk (or URL count), sub = level / confirmed. */
function QueueRow({ site, selected, onSelect }: { site: SiteEvidence; selected: boolean; onSelect: () => void }) {
  return (
    <li>
      <button type="button" onClick={onSelect} aria-pressed={selected} className="block w-full text-left">
        <Row
          avatar={initials(site.host)}
          title={site.host}
          meta={`${site.urls.length} URLs · ${site.scanIds.length} scans`}
          figure={site.risk ?? site.urls.length}
          sub={site.confirmed ? `${site.level} · confirmed` : site.level}
          selected={selected}
        />
      </button>
    </li>
  );
}

function QueueGroup({
  label,
  sites,
  note,
  selectedHost,
  onSelect,
}: {
  label: string;
  sites: SiteEvidence[];
  note?: string;
  selectedHost: string | null;
  onSelect: (host: string) => void;
}) {
  return (
    <section className="space-y-2.5">
      <div className="flex items-center justify-between">
        <p className="kv-label">{label}</p>
        <p className="kv-label">{sites.length}</p>
      </div>
      {note && <p className="text-xs text-mute">{note}</p>}
      <ul className="flex flex-col gap-2">
        {sites.map((s) => (
          <QueueRow key={s.host} site={s} selected={s.host === selectedHost} onSelect={() => onSelect(s.host)} />
        ))}
      </ul>
    </section>
  );
}

export default function EvidencePage() {
  const [scans, setScans] = useState<ScanDetail[]>([]);
  const [watch, setWatch] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [missing, setMissing] = useState(0);
  const [reload, setReload] = useState(0);
  const [selectedHost, setSelectedHost] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        // Every scan (the API caps at 500), so no old evidence drops off the page.
        const [list, wl] = await Promise.all([listScans(MAX_SCANS), getWatchlist()]);
        const details = await mapLimit(list, 6, (s) => getScanWithRetry(s.id));
        if (!alive) return;
        const ok = details.filter((d): d is ScanDetail => d !== null);
        setScans(ok.map(flatten));
        setMissing(list.length - ok.length);
        setWatch(new Set(wl.map((w) => siteKey(w.domain))));
        setError(null);
      } catch (err) {
        if (alive) setError(errorMessage(err));
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [reload]);

  const sites = useMemo(() => buildEvidence(scans, watch), [scans, watch]);
  const real = sites.filter((s) => !s.lab);
  const confirmed = real.filter((s) => s.confirmed);
  const suspects = real.filter((s) => !s.confirmed);
  const lab = sites.filter((s) => s.lab);
  const totalUrls = real.reduce((n, s) => n + s.urls.length, 0);
  // Spark: spam URL count per confirmed site, largest first.
  const confirmedCounts = confirmed.map((s) => s.urls.length).sort((a, b) => b - a);

  // The first confirmed site is selected by default; a user's pick stays while the list reloads.
  const defaultSite = confirmed[0] ?? real[0] ?? sites[0] ?? null;
  const selected = sites.find((s) => s.host === selectedHost) ?? defaultSite;

  return (
    <div className="space-y-6">
      <PageHead
        eyebrow="Evidence"
        title="Everything Kavach found"
        lede="Everything Kavach has found so far: every site, every spam URL, screenshots and evidence packs."
      />
      <Notice>
        URLs are shown as text, not links: on a phone, many of them redirect to betting sites. Nothing here has been
        reported to CERT-In; the draft email is inside each evidence pack.
      </Notice>

      {error && <Notice>API offline or unreachable: {error}</Notice>}
      {loading && <p className="text-sm text-mute">Loading all scans…</p>}
      {!loading && missing > 0 && (
        <Notice>
          {missing} scan{missing === 1 ? "" : "s"} could not be loaded, so the numbers below are incomplete.{" "}
          <button
            type="button"
            className="kv-link font-semibold"
            onClick={() => {
              setLoading(true);
              setReload((n) => n + 1);
            }}
          >
            Try again
          </button>
        </Notice>
      )}

      {!loading && (
        <div className="grid grid-cols-2 gap-3.5 md:grid-cols-3">
          <Stat
            tone="ink"
            className="col-span-2 md:row-span-3 md:min-h-[340px]"
            label="Spam URLs found"
            value={totalUrls}
            note={`${confirmed.length} confirmed site${confirmed.length === 1 ? "" : "s"} · largest first · real sites, not lab tests`}
          >
            <Spark values={confirmedCounts} height={150} />
          </Stat>
          <Stat label="Confirmed hacked sites" value={confirmed.length} />
          <Stat label="Suspect sites (not scanned yet)" value={suspects.filter((s) => !s.latestScanId).length} />
          <Stat label="Scans run" value={scans.length} />
        </div>
      )}

      {!loading && (
        <div className="grid gap-3.5 lg:grid-cols-[minmax(300px,380px)_1fr] lg:items-start">
          <aside className="kv-card space-y-6 lg:sticky lg:top-6 lg:max-h-[calc(100vh-3rem)] lg:overflow-y-auto">
            <div className="flex items-center justify-between">
              <p className="kv-label">Queue</p>
              <p className="kv-label">{sites.length} sites</p>
            </div>
            {sites.length === 0 && <p className="text-[13px] text-mute">No sites found yet.</p>}

            {confirmed.length > 0 && (
              <QueueGroup
                label="Confirmed hacked sites"
                sites={confirmed}
                selectedHost={selected?.host ?? null}
                onSelect={setSelectedHost}
              />
            )}

            {suspects.length > 0 && (
              <QueueGroup
                label="Other sites"
                note="“Suspect” sites were flagged by Hunter from Google results only. A full scan (Scan page) checks them live before anything is called hacked."
                sites={suspects}
                selectedHost={selected?.host ?? null}
                onSelect={setSelectedHost}
              />
            )}

            {lab.length > 0 && (
              <QueueGroup
                label="Lab tests"
                sites={lab}
                selectedHost={selected?.host ?? null}
                onSelect={setSelectedHost}
              />
            )}
          </aside>

          <div className="min-w-0">{selected ? <SiteDetail site={selected} /> : null}</div>
        </div>
      )}
    </div>
  );
}

const MAX_SCANS = 500;

// A scan that fails to load (API still starting, a dropped request) is retried, never silently skipped.
async function getScanWithRetry(id: string, tries = 3): Promise<ScanDetail | null> {
  for (let i = 0; i < tries; i++) {
    try {
      return await getScan(id);
    } catch {
      await new Promise((r) => setTimeout(r, 800 * (i + 1)));
    }
  }
  return null;
}

// Runs fn over items with at most `limit` requests in flight, keeping the input order.
async function mapLimit<T, R>(items: T[], limit: number, fn: (item: T) => Promise<R>): Promise<R[]> {
  const out: R[] = new Array(items.length);
  let next = 0;
  async function worker() {
    while (next < items.length) {
      const i = next++;
      out[i] = await fn(items[i]);
    }
  }
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, worker));
  return out;
}

// GET /api/scans/{id} returns { scan, findings }; older shapes put the scan fields at the top.
function flatten(d: ScanDetail): ScanDetail {
  const wrapped = (d as unknown as { scan?: ScanDetail }).scan;
  return wrapped ? { ...wrapped, findings: d.findings ?? [], verdict: d.verdict ?? null } : d;
}

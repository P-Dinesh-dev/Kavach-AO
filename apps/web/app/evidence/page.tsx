"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { errorMessage, evidenceUrl, getScan, getWatchlist, listScans, reportUrl } from "@/lib/api";
import { buildEvidence, siteKey, type SiteEvidence, type SpamUrl, type UrlStatus } from "@/lib/evidence";
import type { ScanDetail } from "@/lib/types";

const STATUS_STYLE: Record<UrlStatus, { label: string; cls: string }> = {
  confirmed: { label: "Confirmed live", cls: "bg-red-100 text-red-800" },
  indexed_live: { label: "Indexed, live", cls: "bg-orange-100 text-orange-800" },
  indexed: { label: "Indexed, gone", cls: "bg-slate-100 text-slate-600" },
  suspect: { label: "Suspect (not checked live yet)", cls: "bg-amber-100 text-amber-800" },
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
      className="shrink-0 rounded border border-slate-300 px-1.5 text-[11px] text-slate-600 hover:bg-slate-100"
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
    <li className="flex flex-col gap-0.5 border-t border-slate-100 py-1.5 first:border-t-0">
      <div className="flex items-start gap-2">
        <span className={`shrink-0 rounded px-1.5 text-[11px] font-medium ${s.cls}`}>{s.label}</span>
        {/* Plain text on purpose: on a phone, many of these redirect to betting sites. */}
        <code className="min-w-0 flex-1 break-all text-xs text-slate-800">{u.url}</code>
        <CopyButton text={u.url} />
      </div>
      <div className="pl-1 text-[11px] text-slate-500">
        {u.title ? <span className="italic">&ldquo;{u.title}&rdquo; · </span> : null}
        {u.what} ·{" "}
        <Link href={`/scan/${u.scanId}/verdict`} className="underline">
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
              className={`rounded px-1.5 text-[11px] ${
                /spam page|sent to/.test(v) ? "bg-red-50 text-red-800" : "bg-slate-100 text-slate-600"
              }`}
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
    <div className="space-y-1 rounded border border-red-200 bg-red-50 p-3 text-sm text-red-900">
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

function SiteCard({ site }: { site: SiteEvidence }) {
  const counts = site.urls.reduce<Record<string, number>>((acc, u) => {
    acc[u.status] = (acc[u.status] ?? 0) + 1;
    return acc;
  }, {});
  const badge = site.confirmed
    ? "bg-red-600 text-white"
    : site.level === "amber"
      ? "bg-amber-500 text-white"
      : site.level === "green"
        ? "bg-emerald-600 text-white"
        : "bg-amber-100 text-amber-800";
  const badgeText = site.confirmed
    ? `CONFIRMED HACKED${site.risk != null ? ` · ${site.risk}` : ""}`
    : site.latestScanId
      ? `${String(site.level).toUpperCase()}${site.risk != null ? ` · ${site.risk}` : ""}`
      : "SUSPECT · not scanned yet";

  return (
    <section className="space-y-3 rounded border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-mono text-base font-semibold">{site.host}</h3>
        <span className={`rounded px-2 py-0.5 text-xs font-semibold ${badge}`}>{badgeText}</span>
        {site.lab && <span className="rounded bg-slate-200 px-2 py-0.5 text-xs">lab test site</span>}
        <CopyButton text={site.host} />
      </div>
      {site.headline && <p className="text-sm text-slate-700">{site.headline}</p>}
      {site.hidesFromVisitors && <HidingNote />}
      <p className="text-xs text-slate-500">
        {site.urls.length} URL{site.urls.length === 1 ? "" : "s"}:{" "}
        {(Object.keys(STATUS_STYLE) as UrlStatus[])
          .filter((k) => counts[k])
          .map((k) => `${counts[k]} ${STATUS_STYLE[k].label.toLowerCase()}`)
          .join(", ") || "none"}
        {site.scanIds.length > 0 && ` · ${site.scanIds.length} scan${site.scanIds.length === 1 ? "" : "s"}`}
      </p>
      {site.subdomains.length > 1 && (
        <p className="text-xs text-slate-600">
          Spread over {site.subdomains.length} sites of {site.host}:{" "}
          {site.subdomains.map((d) => `${d.host} (${d.urls})`).join(", ")}
        </p>
      )}

      {site.latestScanId && (
        <div className="flex flex-wrap gap-3 text-sm">
          <Link href={`/scan/${site.latestScanId}/verdict`} className="text-blue-700 underline">
            Verdict
          </Link>
          <Link href={`/scan/${site.latestScanId}`} className="text-blue-700 underline">
            Theatre
          </Link>
          <a href={reportUrl(site.latestScanId, "html")} target="_blank" rel="noopener noreferrer" className="text-blue-700 underline">
            HTML report (EN + Telugu)
          </a>
          <a href={reportUrl(site.latestScanId, "zip")} className="text-blue-700 underline">
            Evidence pack (.zip, with draft CERT-In email)
          </a>
        </div>
      )}

      {site.screenshots.length > 0 && (
        <div className="grid grid-cols-2 gap-2 md:grid-cols-3">
          {site.screenshots.slice(0, 6).map((p) => (
            <a key={p} href={evidenceUrl(p)} target="_blank" rel="noopener noreferrer" className="block">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={evidenceUrl(p)} alt={shotLabel(p)} className="aspect-video w-full rounded border border-slate-200 object-cover object-top" />
              <span className="text-[11px] text-slate-500">{shotLabel(p)}</span>
            </a>
          ))}
        </div>
      )}

      {site.urls.length > 0 && (
        <details open={site.confirmed && !site.lab}>
          <summary className="cursor-pointer text-sm font-medium">Spam URLs ({site.urls.length})</summary>
          <ul className="mt-2">
            {site.urls.map((u) => (
              <UrlRow key={u.url} u={u} hiding={site.hidesFromVisitors} />
            ))}
          </ul>
        </details>
      )}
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

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold">Evidence</h1>
        <p className="text-sm text-slate-600">
          Everything Kavach has found so far: every site, every spam URL, screenshots and evidence packs.
        </p>
        <p className="rounded border border-amber-300 bg-amber-50 p-2 text-xs text-amber-900">
          URLs are shown as text, not links: on a phone, many of them redirect to betting sites. Nothing here has been
          reported to CERT-In; the draft email is inside each evidence pack.
        </p>
      </div>

      {error && <p className="text-sm text-amber-800">API offline or unreachable: {error}</p>}
      {loading && <p className="text-sm text-slate-500">Loading all scans…</p>}
      {!loading && missing > 0 && (
        <p className="rounded border border-amber-300 bg-amber-50 p-2 text-sm text-amber-900">
          {missing} scan{missing === 1 ? "" : "s"} could not be loaded, so the numbers below are incomplete.{" "}
          <button type="button" className="underline" onClick={() => {
              setLoading(true);
              setReload((n) => n + 1);
            }}>
            Try again
          </button>
        </p>
      )}

      {!loading && (
        <dl className="grid grid-cols-2 gap-2 text-sm md:grid-cols-4">
          <Stat label="Confirmed hacked sites" value={confirmed.length} />
          <Stat label="Suspect sites (not scanned yet)" value={suspects.filter((s) => !s.latestScanId).length} />
          <Stat label="Spam URLs found" value={totalUrls} />
          <Stat label="Scans run" value={scans.length} />
        </dl>
      )}

      {confirmed.length > 0 && (
        <div className="space-y-3">
          <h2 className="text-lg font-semibold">Confirmed hacked sites</h2>
          {confirmed.map((s) => (
            <SiteCard key={s.host} site={s} />
          ))}
        </div>
      )}

      {suspects.length > 0 && (
        <div className="space-y-3">
          <h2 className="text-lg font-semibold">Other sites</h2>
          <p className="text-xs text-slate-500">
            &ldquo;Suspect&rdquo; sites were flagged by Hunter from Google results only. A full scan (Scan page) checks
            them live before anything is called hacked.
          </p>
          {suspects.map((s) => (
            <SiteCard key={s.host} site={s} />
          ))}
        </div>
      )}

      {lab.length > 0 && (
        <details>
          <summary className="cursor-pointer text-lg font-semibold">Lab tests ({lab.length})</summary>
          <div className="mt-3 space-y-3">
            {lab.map((s) => (
              <SiteCard key={s.host} site={s} />
            ))}
          </div>
        </details>
      )}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded border border-slate-200 bg-white p-2">
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className="text-xl font-semibold">{value}</dd>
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

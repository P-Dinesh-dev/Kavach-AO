"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { LevelBadge } from "@/components/Badges";
import { Notice, PageHead, Row, Spark, Stat, initials } from "@/components/ui";
import { errorMessage, evidenceUrl, getScan, getWatchlist, listScans, reportUrl } from "@/lib/api";
import { buildEvidence, siteKey, type SiteEvidence, type SpamUrl, type UrlStatus, type ViewInfo, type ViewProfile, type WhatCode } from "@/lib/evidence";
import { levelName, useT, type MessageKey, type TFunction } from "@/lib/i18n";
import type { ScanDetail } from "@/lib/types";

// Translation keys for the codes the evidence library returns (the library keeps the English text for UI 1).
const WHAT_KEYS: Record<WhatCode, MessageKey> = {
  sitemap: "evidenceExtra.what.sitemap",
  hunterSearch: "evidenceExtra.what.hunterSearch",
  flagged: "evidenceExtra.what.flagged",
  cloaking: "evidenceExtra.what.cloaking",
  redirect_hijack: "evidenceExtra.what.redirectHijack",
  injected_spam: "evidenceExtra.what.injectedSpam",
  gambling: "evidenceExtra.what.gambling",
  indexedLive: "evidenceExtra.what.indexedLive",
  indexedGone: "evidenceExtra.what.indexedGone",
};

const VIEW_PROFILE_KEYS: Record<ViewProfile, MessageKey> = {
  desktop: "evidenceExtra.view.desktop",
  googlebot: "evidenceExtra.view.googlebot",
  mobile_google: "evidenceExtra.view.mobileGoogle",
};

/** The description of a URL: its reason code, the search or terms it came with, and the reason the finding gave. */
function whatText(t: TFunction, u: SpamUrl): string {
  let text: string;
  if (u.whatCode === "hunterSearch") {
    text = t("evidenceExtra.what.hunterSearchQuery", { query: u.whatQuery ?? t("evidenceExtra.what.huntWord") });
  } else if (u.whatCode === "gambling" && u.whatTerms.length > 0) {
    text = t("evidenceExtra.what.gamblingTerms", { text: t(WHAT_KEYS.gambling), terms: u.whatTerms.join(", ") });
  } else {
    text = t(WHAT_KEYS[u.whatCode]);
  }
  return u.whatReason !== null ? t("evidenceExtra.what.withReason", { text, reason: u.whatReason }) : text;
}

/** One visitor view as a chip line, e.g. "Googlebot: spam page". */
function viewText(t: TFunction, v: ViewInfo): string {
  const state =
    v.state === "sentTo"
      ? t("evidenceExtra.view.sentTo", { host: v.host ?? "" })
      : v.state === "noAnswer"
        ? t("evidenceExtra.view.noAnswer")
        : v.state === "error"
          ? t("evidenceExtra.view.error", { status: v.status ?? "" })
          : v.state === "spam"
            ? t("evidenceExtra.view.spam")
            : t("evidenceExtra.view.normal");
  return t("evidenceExtra.viewLine", { label: t(VIEW_PROFILE_KEYS[v.profile]), text: state });
}

const STATUS_KEYS: Record<UrlStatus, { label: MessageKey; cls: string }> = {
  confirmed: { label: "evidencePage.status.confirmed", cls: "bg-signal text-ink" },
  indexed_live: { label: "evidencePage.status.indexedLive", cls: "bg-signal-soft text-signal" },
  indexed: { label: "evidencePage.status.indexedGone", cls: "bg-ink/5 text-mute" },
  suspect: { label: "evidencePage.status.suspect", cls: "bg-gold/30 text-ink" },
};

function shotLabel(t: TFunction, path: string): string {
  if (path.includes("googlebot")) return t("evidencePage.shot.google");
  if (path.includes("mobile_google")) return t("profile.mobileGoogle");
  if (path.includes("desktop")) return t("evidencePage.shot.normal");
  return t("evidencePage.shot.default");
}

/** A site's level in words. "suspect" is a page state, not a verdict colour. */
function levelWord(t: TFunction, level: string): string {
  return level === "suspect" ? t("evidencePage.suspectWord") : levelName(t, level);
}

function CopyButton({ text }: { text: string }) {
  const t = useT();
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
      {done ? t("evidencePage.copied") : t("evidencePage.copy")}
    </button>
  );
}

function UrlRow({ u, hiding }: { u: SpamUrl; hiding: boolean }) {
  const t = useT();
  const s = STATUS_KEYS[u.status];
  return (
    <li className="flex min-w-0 flex-col gap-1 border-t border-line py-2 first:border-t-0">
      <div className="flex items-start gap-2">
        <span className={`kv-chip shrink-0 ${s.cls}`}>{t(s.label)}</span>
        {/* Plain text on purpose: on a phone, many of these redirect to betting sites. */}
        <code className="min-w-0 flex-1 break-all font-mono text-xs text-ink">{u.url}</code>
        <CopyButton text={u.url} />
      </div>
      <div className="break-words pl-1 text-[11.5px] text-mute">
        {u.title ? <span className="italic">&ldquo;{u.title}&rdquo; · </span> : null}
        {whatText(t, u)} ·{" "}
        <Link href={`/scan/${u.scanId}/verdict`} className="kv-link">
          {t("evidencePage.sourceScan")}
        </Link>
        {hiding && u.status === "indexed_live" && !u.viewInfo && <span> · {t("evidencePage.servedToGoogle")}</span>}
      </div>
      {u.viewInfo && (
        <div className="flex flex-wrap gap-1 pl-1">
          {u.viewInfo.map((v) => (
            <span
              key={`${v.profile}-${v.state}`}
              className={`kv-chip max-w-full break-words ${v.state === "sentTo" || v.state === "spam" ? "bg-signal-soft text-signal" : "bg-ink/5 text-mute"}`}
            >
              {viewText(t, v)}
            </span>
          ))}
        </div>
      )}
    </li>
  );
}

// Plain-language explanation for sites that hide their spam from ordinary visitors.
function HidingNote() {
  const t = useT();
  return (
    <div className="space-y-1 rounded-xl border border-signal/40 bg-signal-soft p-4 text-[13px] text-ink">
      <p className="font-semibold">{t("evidencePage.hiding.title")}</p>
      <p>{t("evidencePage.hiding.body")}</p>
    </div>
  );
}

/** The selected site in full: header, explanation, actions, every screenshot and the whole URL list. */
function SiteDetail({ site }: { site: SiteEvidence }) {
  const t = useT();
  const counts = site.urls.reduce<Record<string, number>>((acc, u) => {
    acc[u.status] = (acc[u.status] ?? 0) + 1;
    return acc;
  }, {});
  const statusSummary = (Object.keys(STATUS_KEYS) as UrlStatus[])
    .filter((k) => counts[k])
    .map((k) => `${counts[k]} ${t(STATUS_KEYS[k].label).toLowerCase()}`)
    .join(", ");

  return (
    <section className="kv-card min-w-0 space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="kv-h2 break-all">{site.host}</h3>
        {site.confirmed ? (
          <span className="kv-chip bg-signal text-ink">
            {t("evidencePage.confirmedHacked")}
            {site.risk != null ? ` · ${site.risk}` : ""}
          </span>
        ) : site.latestScanId ? (
          <>
            <LevelBadge level={site.level === "suspect" ? null : site.level} />
            {site.risk != null && <span className="kv-chip">{t("evidencePage.risk", { risk: site.risk })}</span>}
          </>
        ) : (
          <span className="kv-chip bg-gold/30 text-ink">{t("evidencePage.suspectNotScanned")}</span>
        )}
        {site.lab && <span className="kv-chip">{t("evidencePage.labSite")}</span>}
        <CopyButton text={site.host} />
      </div>
      {site.headline && <p className="break-words text-[13px] text-ink">{site.headline}</p>}
      {site.hidesFromVisitors && <HidingNote />}
      <p className="break-words text-xs text-mute">
        {site.urls.length === 1 ? t("evidencePage.urlsOne") : t("evidencePage.urlsMany", { count: site.urls.length })}{" "}
        {statusSummary || t("evidencePage.none")}
        {site.scanIds.length > 0 &&
          ` · ${site.scanIds.length === 1 ? t("evidencePage.scanOne") : t("evidencePage.scanMany", { count: site.scanIds.length })}`}
      </p>
      {site.subdomains.length > 1 && (
        <p className="break-words text-xs text-mute">
          {t("evidencePage.spread", { count: site.subdomains.length, host: site.host })}{" "}
          {site.subdomains.map((d) => `${d.host} (${d.urls})`).join(", ")}
        </p>
      )}

      {site.latestScanId && (
        <div className="flex flex-wrap gap-2">
          <Link href={`/scan/${site.latestScanId}/verdict`} className="kv-btn kv-btn-sm">
            {t("evidencePage.verdict")}
          </Link>
          <Link href={`/scan/${site.latestScanId}`} className="kv-btn kv-btn-ghost kv-btn-sm">
            {t("evidencePage.theatre")}
          </Link>
          <a
            href={reportUrl(site.latestScanId, "html")}
            target="_blank"
            rel="noopener noreferrer"
            className="kv-btn kv-btn-ghost kv-btn-sm"
          >
            {t("evidencePage.htmlReport")}
          </a>
          <a href={reportUrl(site.latestScanId, "zip")} className="kv-btn kv-btn-ghost kv-btn-sm">
            {t("evidencePage.pack")}
          </a>
        </div>
      )}

      {site.screenshots.length > 0 && (
        <div className="space-y-2">
          <p className="kv-label">{t("evidencePage.shots", { count: site.screenshots.length })}</p>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {site.screenshots.map((p) => (
              <a key={p} href={evidenceUrl(p)} target="_blank" rel="noopener noreferrer" className="kv-tile block p-2.5">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={evidenceUrl(p)}
                  alt={shotLabel(t, p)}
                  className="aspect-video w-full rounded-[12px] border border-line-ink object-cover object-top"
                />
                <span className="kv-label mt-2 block text-mute-ink">{shotLabel(t, p)}</span>
              </a>
            ))}
          </div>
        </div>
      )}

      {site.urls.length > 0 && (
        <div className="space-y-2">
          <p className="kv-label">{t("evidencePage.spamUrls", { count: site.urls.length })}</p>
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
  const t = useT();
  const word = levelWord(t, site.level);
  return (
    <li className="min-w-0">
      <button type="button" onClick={onSelect} aria-pressed={selected} className="block w-full text-left">
        <Row
          avatar={initials(site.host)}
          title={site.host}
          meta={t("evidencePage.rowMeta", { urls: site.urls.length, scans: site.scanIds.length })}
          figure={site.risk ?? site.urls.length}
          sub={site.confirmed ? `${word} · ${t("evidencePage.confirmed")}` : word}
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
    <section className="min-w-0 space-y-2.5">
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
  const t = useT();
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
    <div className="min-w-0 space-y-6">
      <PageHead eyebrow={t("evidencePage.eyebrow")} title={t("evidencePage.title")} lede={t("evidencePage.lede")} />
      <Notice>{t("evidencePage.urlNotice")}</Notice>

      {error && <Notice>{t("common.apiOffline", { error })}</Notice>}
      {loading && <p className="text-sm text-mute">{t("evidencePage.loading")}</p>}
      {!loading && missing > 0 && (
        <Notice>
          {missing === 1 ? t("evidencePage.missingOne") : t("evidencePage.missingMany", { count: missing })}{" "}
          <button
            type="button"
            className="kv-link font-semibold"
            onClick={() => {
              setLoading(true);
              setReload((n) => n + 1);
            }}
          >
            {t("evidencePage.retry")}
          </button>
        </Notice>
      )}

      {!loading && (
        <div className="grid grid-cols-2 gap-3.5 md:grid-cols-3">
          <Stat
            tone="ink"
            className="col-span-2 md:row-span-3 md:min-h-[340px]"
            label={t("evidencePage.statUrls")}
            value={totalUrls}
            note={
              confirmed.length === 1
                ? t("evidencePage.statNoteOne")
                : t("evidencePage.statNoteMany", { count: confirmed.length })
            }
          >
            <Spark values={confirmedCounts} height={150} />
          </Stat>
          <Stat label={t("evidencePage.statConfirmed")} value={confirmed.length} />
          <Stat label={t("evidencePage.statSuspect")} value={suspects.filter((s) => !s.latestScanId).length} />
          <Stat label={t("evidencePage.statScans")} value={scans.length} />
        </div>
      )}

      {!loading && (
        <div className="grid gap-3.5 lg:grid-cols-[minmax(300px,380px)_1fr] lg:items-start">
          <aside className="kv-card min-w-0 space-y-6 lg:sticky lg:top-6 lg:max-h-[calc(100vh-3rem)] lg:overflow-y-auto">
            <div className="flex items-center justify-between">
              <p className="kv-label">{t("evidencePage.queue")}</p>
              <p className="kv-label">{t("evidencePage.sites", { count: sites.length })}</p>
            </div>
            {sites.length === 0 && <p className="text-[13px] text-mute">{t("evidencePage.noSites")}</p>}

            {confirmed.length > 0 && (
              <QueueGroup
                label={t("evidencePage.groupConfirmed")}
                sites={confirmed}
                selectedHost={selected?.host ?? null}
                onSelect={setSelectedHost}
              />
            )}

            {suspects.length > 0 && (
              <QueueGroup
                label={t("evidencePage.groupOther")}
                note={t("evidencePage.groupOtherNote")}
                sites={suspects}
                selectedHost={selected?.host ?? null}
                onSelect={setSelectedHost}
              />
            )}

            {lab.length > 0 && (
              <QueueGroup
                label={t("evidencePage.groupLab")}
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

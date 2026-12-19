"use client";

import { useT } from "@/lib/i18n";
import { Ring } from "@/components/ui";
import type { Finding } from "@/lib/types";

/** One hunk of the sentence diff: op is equal | insert | delete | replace. */
export interface DiffHunk {
  op: string;
  a: string;
  b: string;
}

/** Sentence diff of the visible text of two visitor views (backend: tools/textdiff.py). */
export interface ViewDiff {
  a: string;
  b: string;
  similarity: number;
  added: string[];
  removed: string[];
  hunks: DiffHunk[];
  spam_terms_added: string[];
}

const LONG_CHANGES = 6;
const SHOWN_LINES = 20;

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

function parseHunks(value: unknown): DiffHunk[] | null {
  if (!Array.isArray(value)) return null;
  const hunks: DiffHunk[] = [];
  for (const item of value) {
    if (typeof item !== "object" || item === null) return null;
    const h = item as Record<string, unknown>;
    if (typeof h.op !== "string" || typeof h.a !== "string" || typeof h.b !== "string") return null;
    hunks.push({ op: h.op, a: h.a, b: h.b });
  }
  return hunks;
}

/** Reads one diff from finding.data.diffs. Anything malformed is dropped rather than shown. */
function parseDiff(raw: unknown): ViewDiff | null {
  if (typeof raw !== "object" || raw === null) return null;
  const r = raw as Record<string, unknown>;
  const hunks = parseHunks(r.hunks);
  if (
    typeof r.a !== "string" ||
    typeof r.b !== "string" ||
    typeof r.similarity !== "number" ||
    !isStringArray(r.added) ||
    !isStringArray(r.removed) ||
    !isStringArray(r.spam_terms_added) ||
    hunks === null
  ) {
    return null;
  }
  return {
    a: r.a,
    b: r.b,
    similarity: r.similarity,
    added: r.added,
    removed: r.removed,
    hunks,
    spam_terms_added: r.spam_terms_added,
  };
}

/** The diffs attached to the chameleon findings, without repeats (every finding carries the same pair). */
export function collectViewDiffs(findings: Finding[]): ViewDiff[] {
  const seen = new Set<string>();
  const out: ViewDiff[] = [];
  for (const f of findings) {
    if (f.agent !== "chameleon") continue;
    const list: unknown[] = Array.isArray(f.data.diffs) ? f.data.diffs : [];
    for (const raw of list) {
      const diff = parseDiff(raw);
      if (!diff) continue;
      const key = `${diff.a}|${diff.b}|${diff.similarity}|${diff.added.join("\n")}|${diff.removed.join("\n")}`;
      if (seen.has(key)) continue;
      seen.add(key);
      out.push(diff);
    }
  }
  return out;
}

function Lines({ items, tone }: { items: string[]; tone: "added" | "removed" }) {
  const t = useT();
  if (items.length === 0) {
    return <p className="text-[12px] text-mute">{tone === "added" ? t("diff.nothingAdded") : t("diff.nothingRemoved")}</p>;
  }
  const shown = items.slice(0, SHOWN_LINES);
  return (
    <ul className="flex flex-col gap-1.5">
      {shown.map((line, i) => (
        <li key={`${tone}-${i}`} className="text-[13px] leading-relaxed text-ink">
          {tone === "added" ? (
            <mark className="kv-mark">{line}</mark>
          ) : (
            <span className="text-mute line-through">{line}</span>
          )}
        </li>
      ))}
      {items.length > shown.length && (
        <li className="text-[12px] text-mute">{t("diff.moreNotShown", { count: items.length - shown.length })}</li>
      )}
    </ul>
  );
}

function DiffCard({ diff }: { diff: ViewDiff }) {
  const t = useT();
  const percent = Math.round(Math.max(0, Math.min(1, diff.similarity)) * 100);
  const changes = diff.added.length + diff.removed.length;
  const long = changes > LONG_CHANGES || diff.hunks.length > LONG_CHANGES;
  return (
    <section className="kv-card flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-4">
        <Ring
          value={percent}
          size={64}
          label={<span className="kv-kpi text-[15px] text-ink">{percent}%</span>}
        />
        <div className="min-w-0 flex-1 space-y-1">
          <p className="kv-label break-words">{t("diff.versus", { a: diff.a, b: diff.b })}</p>
          <p className="text-[13px] text-mute">
            {changes === 0
              ? t("diff.same", { a: diff.a, b: diff.b })
              : t("diff.changed", { added: diff.added.length, removed: diff.removed.length, a: diff.a, b: diff.b })}
          </p>
        </div>
      </div>

      <div className="flex flex-wrap gap-2">
        {diff.spam_terms_added.length > 0 ? (
          diff.spam_terms_added.map((term) => (
            <span key={term} className="kv-chip kv-chip-signal">
              {term}
            </span>
          ))
        ) : (
          <span className="text-[12px] text-mute">{t("diff.noSpam")}</span>
        )}
      </div>

      <details className="group" open={!long}>
        <summary className="kv-link cursor-pointer text-[13px]">
          {long ? t("diff.showChanged", { count: changes }) : t("diff.changedSentences")}
        </summary>
        <div className="mt-3 grid gap-4 md:grid-cols-2">
          <div className="space-y-2">
            <p className="kv-label break-words">{t("diff.onlyIn", { view: diff.b })}</p>
            <Lines items={diff.added} tone="added" />
          </div>
          <div className="space-y-2">
            <p className="kv-label break-words">{t("diff.onlyIn", { view: diff.a })}</p>
            <Lines items={diff.removed} tone="removed" />
          </div>
        </div>
      </details>
    </section>
  );
}

/** For each visitor view that differs from the desktop view: how alike the text is, and what only it shows. */
export default function DiffView({ diffs }: { diffs: ViewDiff[] }) {
  return (
    <div className="grid gap-3.5">
      {diffs.map((diff) => (
        <DiffCard key={`${diff.a}-${diff.b}`} diff={diff} />
      ))}
    </div>
  );
}

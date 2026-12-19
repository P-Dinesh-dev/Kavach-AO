"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Notice, PageHead, Section } from "@/components/ui";
import {
  ApiError,
  createUser,
  describeApiError,
  disableUser,
  getAudit,
  getMe,
  getStats,
  getUsers,
  type AccountUser,
  type AuditEntry,
  type Me,
} from "@/lib/api";
import { formatDateTimeIn, useLang, useT, type TFunction } from "@/lib/i18n";
import { roleLabel, toRole, type Role } from "@/lib/session";

const AUDIT_REFRESH_MS = 10_000;
const DEMO_MAX_REQUESTS = 400; // the default budget is 300 requests a minute per user, so the demo always hits it
const USERNAME_RE = /^[a-z0-9_.-]{3,32}$/;

type Tone = "ok" | "gold" | "signal" | "mute";

const TONE_CLASS: Record<Tone, string> = {
  ok: "bg-ok/15 text-ok-ink",
  gold: "bg-gold/40 text-ink",
  signal: "bg-signal text-ink",
  mute: "bg-ink/10 text-mute",
};

/** 2xx ok, 4xx gold, and the refusals that matter most (403 forbidden, 429 rate limited, 5xx) in signal. */
function statusTone(status: number | null): Tone {
  if (status === null) return "mute";
  if (status === 403 || status === 429 || status >= 500) return "signal";
  if (status >= 400) return "gold";
  if (status >= 200 && status < 300) return "ok";
  return "mute";
}

function isForbidden(err: unknown): boolean {
  return err instanceof ApiError && err.status === 403;
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/** Checks a new account before the request, with the same rules the API enforces. */
function newUserProblem(username: string, password: string, t: TFunction): string | null {
  if (!USERNAME_RE.test(username)) return t("errors.usernameInvalid");
  if (password.length < 10) return t("errors.passwordShort");
  if (new TextEncoder().encode(password).length > 72) return t("errors.passwordLong");
  return null;
}

function createErrorText(err: unknown, t: TFunction): string {
  if (err instanceof ApiError && err.status === 409) return t("errors.userExists");
  if (err instanceof ApiError && err.status === 422) return t("errors.invalidInput");
  return describeApiError(err, t);
}

function RoleChip({ role, t }: { role: Role; t: TFunction }) {
  return <span className={`kv-chip ${role === "admin" ? "kv-chip-ink" : ""}`}>{roleLabel(t, role)}</span>;
}

/** Shown to any signed-in user without the admin role, and when the API refuses an admin call. */
function DeniedPanel({ me }: { me: Me | null }) {
  const t = useT();
  const [asking, setAsking] = useState(false);
  const [answer, setAnswer] = useState<string | null>(null);

  // Calls the admin API on purpose, so the refusal (and a "forbidden" audit row) can be seen.
  async function askApi() {
    setAsking(true);
    setAnswer(null);
    try {
      await getAudit(1);
      setAnswer(t("admin.denied.accepted"));
    } catch (err) {
      setAnswer(describeApiError(err, t));
    } finally {
      setAsking(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHead eyebrow={t("admin.eyebrow")} title={t("admin.denied.title")} lede={t("admin.denied.lede")} />
      <section className="kv-card space-y-4">
        <div className="flex flex-wrap items-center gap-2 text-[13px] text-mute">
          <span className="kv-label">{t("admin.denied.yourRole")}</span>
          {me && <RoleChip role={me.role} t={t} />}
        </div>
        {answer && (
          <p role="status" className="text-[13px] text-ink">
            {answer}
          </p>
        )}
        <div className="flex flex-wrap gap-3">
          <button type="button" onClick={askApi} disabled={asking} className="kv-btn kv-btn-ghost">
            {t("admin.denied.tryApi")}
          </button>
          <Link href="/" className="kv-btn kv-btn-signal">
            {t("admin.denied.back")}
          </Link>
        </div>
      </section>
    </div>
  );
}

export default function AdminPage() {
  const t = useT();
  const [lang] = useLang();

  const [me, setMe] = useState<Me | null>(null);
  const [meChecked, setMeChecked] = useState(false);
  const [meError, setMeError] = useState<unknown>(null);

  const [users, setUsers] = useState<AccountUser[] | null>(null);
  const [usersError, setUsersError] = useState<unknown>(null);
  const [audit, setAudit] = useState<AuditEntry[] | null>(null);
  const [auditError, setAuditError] = useState<unknown>(null);
  const [auditUpdated, setAuditUpdated] = useState<string | null>(null);
  const [actionFilter, setActionFilter] = useState("");

  const [newUsername, setNewUsername] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<Role>("analyst");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [createNote, setCreateNote] = useState<string | null>(null);

  const [confirming, setConfirming] = useState<string | null>(null);
  const [disabling, setDisabling] = useState<string | null>(null);
  const [disableError, setDisableError] = useState<string | null>(null);
  const [disableNote, setDisableNote] = useState<string | null>(null);

  const [demoRunning, setDemoRunning] = useState(false);
  const [demoCount, setDemoCount] = useState(0);
  const [demoResult, setDemoResult] = useState<
    { kind: "hit"; count: number; wait: number } | { kind: "nohit"; count: number } | { kind: "failed"; error: unknown } | null
  >(null);

  // Who am I, and which role? The page decides what to show from this, and the API checks every call again.
  useEffect(() => {
    let alive = true;
    getMe()
      .then(
        (who) => {
          if (alive) setMe(who);
        },
        (err: unknown) => {
          if (alive) setMeError(err);
        },
      )
      .finally(() => {
        if (alive) setMeChecked(true);
      });
    return () => {
      alive = false;
    };
  }, []);

  const loadUsers = useCallback(async () => {
    try {
      setUsers(await getUsers());
      setUsersError(null);
    } catch (err) {
      setUsersError(err);
    }
  }, []);

  const loadAudit = useCallback(async () => {
    try {
      setAudit(await getAudit(200));
      setAuditError(null);
      setAuditUpdated(new Date().toISOString());
    } catch (err) {
      setAuditError(err);
    }
  }, []);

  const isAdmin = me?.role === "admin";

  // Only an admin loads the admin data; then the audit log refreshes every 10 seconds.
  useEffect(() => {
    if (!isAdmin) return;
    let alive = true;
    (async () => {
      const [usersResult, auditResult] = await Promise.allSettled([getUsers(), getAudit(200)]);
      if (!alive) return;
      if (usersResult.status === "fulfilled") {
        setUsers(usersResult.value);
        setUsersError(null);
      } else {
        setUsersError(usersResult.reason);
      }
      if (auditResult.status === "fulfilled") {
        setAudit(auditResult.value);
        setAuditError(null);
        setAuditUpdated(new Date().toISOString());
      } else {
        setAuditError(auditResult.reason);
      }
    })();
    const id = setInterval(() => {
      void loadAudit();
    }, AUDIT_REFRESH_MS);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [isAdmin, loadAudit]);

  const actions = useMemo(() => {
    const set = new Set<string>();
    for (const entry of audit ?? []) set.add(entry.action);
    if (actionFilter) set.add(actionFilter);
    return [...set].sort();
  }, [audit, actionFilter]);

  const shownEntries = useMemo(
    () => (audit ?? []).filter((entry) => !actionFilter || entry.action === actionFilter),
    [audit, actionFilter],
  );

  function onRefresh() {
    void loadUsers();
    void loadAudit();
  }

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    const name = newUsername.trim();
    const problem = newUserProblem(name, newPassword, t);
    if (problem) {
      setCreateNote(null);
      setCreateError(problem);
      return;
    }
    setCreating(true);
    setCreateError(null);
    setCreateNote(null);
    try {
      const created = await createUser({ username: name, password: newPassword, role: newRole });
      setCreateNote(
        t("admin.add.created", { username: created.username, role: roleLabel(t, toRole(created.role)) }),
      );
      setNewUsername("");
      setNewPassword("");
      await loadUsers();
    } catch (err) {
      setCreateError(createErrorText(err, t));
    } finally {
      setCreating(false);
    }
  }

  async function onDisable(username: string) {
    setDisabling(username);
    setDisableError(null);
    setDisableNote(null);
    try {
      await disableUser(username);
      setConfirming(null);
      setDisableNote(t("admin.users.disabled", { username }));
      await loadUsers();
    } catch (err) {
      const self = err instanceof ApiError && err.status === 400;
      setDisableError(self ? t("errors.cannotDisableSelf") : describeApiError(err, t));
    } finally {
      setDisabling(null);
    }
  }

  async function runDemo() {
    setDemoRunning(true);
    setDemoResult(null);
    setDemoCount(0);
    let count = 0;
    let result: NonNullable<typeof demoResult> | null = null;
    while (count < DEMO_MAX_REQUESTS) {
      try {
        await getStats();
        count += 1;
        setDemoCount(count);
      } catch (err) {
        result =
          err instanceof ApiError && err.status === 429
            ? { kind: "hit", count, wait: err.retryAfter ?? 60 }
            : { kind: "failed", error: err };
        break;
      }
    }
    result ??= { kind: "nohit", count };
    setDemoResult(result);
    if (result.kind === "hit") {
      // The window reopens after Retry-After; the audit log then shows the rate_limited row.
      await sleep(result.wait * 1000);
      await loadAudit();
    }
    setDemoRunning(false);
  }

  function onDisableClick(username: string) {
    setDisableNote(null);
    setDisableError(null);
    setConfirming(username);
  }

  if (!meChecked) {
    return <p className="text-sm text-mute">{t("admin.loading")}</p>;
  }

  if (meError !== null) {
    return (
      <div className="space-y-6">
        <PageHead eyebrow={t("admin.eyebrow")} title={t("admin.title")} />
        <Notice>{describeApiError(meError, t)}</Notice>
      </div>
    );
  }

  const denied = (me !== null && me.role !== "admin") || isForbidden(usersError) || isForbidden(auditError);
  if (denied) return <DeniedPanel me={me} />;

  return (
    <div className="min-w-0 space-y-6">
      <PageHead
        eyebrow={t("admin.eyebrow")}
        title={t("admin.title")}
        lede={t("admin.lede")}
        actions={
          <>
            {me && <span className="text-[12px] text-mute">{t("admin.signedInAs", { username: me.username })}</span>}
            {me && <RoleChip role={me.role} t={t} />}
            <button type="button" onClick={onRefresh} className="kv-btn kv-btn-ghost">
              {t("admin.refresh")}
            </button>
          </>
        }
      />

      <Section label={t("admin.users.label")} title={t("admin.users.title")}>
        {disableNote && <Notice tone="info">{disableNote}</Notice>}
        {disableError && <Notice>{disableError}</Notice>}
        {usersError !== null && !isForbidden(usersError) && <Notice>{describeApiError(usersError, t)}</Notice>}
        <div className="kv-card min-w-0 overflow-x-auto p-2">
          <table className="kv-table min-w-[560px]">
            <caption className="sr-only">{t("admin.users.title")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("admin.users.colUser")}</th>
                <th scope="col">{t("admin.users.colRole")}</th>
                <th scope="col">{t("admin.users.colDisabled")}</th>
                <th scope="col">{t("admin.users.colCreated")}</th>
                <th scope="col">{t("admin.users.colActions")}</th>
              </tr>
            </thead>
            <tbody>
              {(users ?? []).map((u) => {
                const self = me?.username === u.username;
                return (
                  <tr key={u.username}>
                    <td className="font-mono text-[12px] break-all">{u.username}</td>
                    <td>
                      <RoleChip role={u.role} t={t} />
                    </td>
                    <td className={u.disabled ? "font-medium text-signal" : "text-mute"}>
                      {u.disabled ? t("admin.users.yes") : t("admin.users.no")}
                    </td>
                    <td className="whitespace-nowrap text-[12px] text-mute">{formatDateTimeIn(u.created_at, lang)}</td>
                    <td>
                      {u.disabled ? (
                        <span className="text-mute">-</span>
                      ) : self ? (
                        <span className="text-[12px] text-mute">{t("admin.users.you")}</span>
                      ) : confirming === u.username ? (
                        <div className="flex flex-wrap gap-2">
                          <button
                            type="button"
                            onClick={() => onDisable(u.username)}
                            disabled={disabling !== null}
                            className="kv-btn kv-btn-signal kv-btn-sm"
                          >
                            {disabling === u.username ? t("admin.users.disabling") : t("admin.users.confirmDisable")}
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirming(null)}
                            disabled={disabling !== null}
                            className="kv-btn kv-btn-ghost kv-btn-sm"
                          >
                            {t("admin.users.cancel")}
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          onClick={() => onDisableClick(u.username)}
                          disabled={disabling !== null}
                          className="kv-btn kv-btn-ghost kv-btn-sm"
                        >
                          {t("admin.users.disable")}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
              {users !== null && users.length === 0 && (
                <tr>
                  <td colSpan={5} className="text-center text-mute">
                    {t("admin.users.empty")}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Section>

      <Section label={t("admin.add.label")} title={t("admin.add.title")}>
        <form onSubmit={onCreate} noValidate className="kv-card grid min-w-0 gap-3 md:grid-cols-[1fr_1fr_150px] md:items-end">
          <label className="block min-w-0 space-y-1.5">
            <span className="kv-label block">{t("admin.add.username")}</span>
            <input
              type="text"
              name="new-username"
              autoComplete="off"
              autoCapitalize="none"
              spellCheck={false}
              value={newUsername}
              onChange={(e) => setNewUsername(e.target.value)}
              aria-describedby="kv-admin-username-hint"
              className="kv-input"
            />
            <span id="kv-admin-username-hint" className="block text-[11.5px] text-mute">
              {t("admin.add.usernameHint")}
            </span>
          </label>
          <label className="block min-w-0 space-y-1.5">
            <span className="kv-label block">{t("admin.add.password")}</span>
            <input
              type="password"
              name="new-password"
              autoComplete="new-password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              aria-describedby="kv-admin-password-hint"
              className="kv-input"
            />
            <span id="kv-admin-password-hint" className="block text-[11.5px] text-mute">
              {t("admin.add.passwordHint")}
            </span>
          </label>
          <label className="block min-w-0 space-y-1.5">
            <span className="kv-label block">{t("admin.add.role")}</span>
            <select value={newRole} onChange={(e) => setNewRole(toRole(e.target.value))} className="kv-input">
              <option value="analyst">{roleLabel(t, "analyst")}</option>
              <option value="admin">{roleLabel(t, "admin")}</option>
            </select>
          </label>
          <div className="min-w-0 space-y-3 md:col-span-3">
            <button type="submit" disabled={creating} className="kv-btn kv-btn-signal">
              {creating ? t("admin.add.submitting") : t("admin.add.submit")}
            </button>
            {createError && (
              <p role="alert" className="text-sm text-signal">
                {createError}
              </p>
            )}
            {createNote && (
              <p role="status" className="text-sm text-ink">
                {createNote}
              </p>
            )}
          </div>
        </form>
      </Section>

      <Section label={t("admin.demo.title")}>
        <div className="kv-card min-w-0 space-y-3">
          <p className="text-[13px] leading-relaxed text-mute">{t("adminExtra.demo.lede")}</p>
          <button type="button" onClick={runDemo} disabled={demoRunning} className="kv-btn kv-btn-signal">
            {t("admin.demo.run")}
          </button>
          {demoRunning && (
            <p role="status" className="font-mono text-[12px] text-ink">
              {t("admin.demo.running", { count: demoCount })}
            </p>
          )}
          {demoResult?.kind === "hit" && (
            <Notice>
              <p className="font-medium">{t("admin.demo.hit", { count: demoResult.count })}</p>
              <p>{t("admin.demo.waiting", { seconds: demoResult.wait })}</p>
            </Notice>
          )}
          {demoResult?.kind === "nohit" && <Notice tone="info">{t("admin.demo.noHit", { count: demoResult.count })}</Notice>}
          {demoResult?.kind === "failed" && (
            <Notice>{t("admin.demo.failed", { error: describeApiError(demoResult.error, t) })}</Notice>
          )}
        </div>
      </Section>

      <Section
        label={t("admin.audit.label")}
        title={t("admin.audit.title")}
        aside={<p className="kv-label">{t("admin.audit.autoRefresh")}</p>}
      >
        <div className="flex min-w-0 flex-wrap items-end gap-3">
          <label className="block min-w-[200px] max-w-full flex-1 space-y-1.5">
            <span className="kv-label block">{t("admin.audit.filter")}</span>
            <select value={actionFilter} onChange={(e) => setActionFilter(e.target.value)} className="kv-input font-mono">
              <option value="">{t("admin.audit.allActions")}</option>
              {actions.map((action) => (
                <option key={action} value={action}>
                  {action}
                </option>
              ))}
            </select>
          </label>
          {auditUpdated && (
            <p className="kv-label pb-2 text-mute">{t("admin.updated", { time: formatDateTimeIn(auditUpdated, lang) })}</p>
          )}
        </div>

        {auditError !== null && !isForbidden(auditError) && <Notice>{describeApiError(auditError, t)}</Notice>}

        <div className="kv-card min-w-0 overflow-x-auto p-2">
          <table className="kv-table min-w-[720px]">
            <caption className="sr-only">{t("admin.audit.title")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("admin.audit.colTime")}</th>
                <th scope="col">{t("admin.audit.colUser")}</th>
                <th scope="col">{t("admin.audit.colRole")}</th>
                <th scope="col">{t("admin.audit.colAction")}</th>
                <th scope="col">{t("admin.audit.colTarget")}</th>
                <th scope="col">{t("admin.audit.colIp")}</th>
                <th scope="col">{t("admin.audit.colStatus")}</th>
              </tr>
            </thead>
            <tbody>
              {shownEntries.map((entry) => (
                <tr key={String(entry.id)}>
                  <td className="whitespace-nowrap text-[12px] text-mute">{formatDateTimeIn(entry.ts, lang)}</td>
                  <td className="font-mono text-[12px] break-all">{entry.username ?? "-"}</td>
                  <td className="text-[12px]">
                    {entry.role === "admin" || entry.role === "analyst" ? roleLabel(t, entry.role) : (entry.role ?? "-")}
                  </td>
                  <td className="font-mono text-[12px] break-all">{entry.action}</td>
                  <td className="max-w-[220px] font-mono text-[11.5px] break-all text-mute">{entry.target ?? "-"}</td>
                  <td className="font-mono text-[11.5px] text-mute">{entry.ip ?? "-"}</td>
                  <td>
                    <span className={`kv-chip !h-[22px] font-mono ${TONE_CLASS[statusTone(entry.status)]}`}>
                      {entry.status ?? "-"}
                    </span>
                  </td>
                </tr>
              ))}
              {shownEntries.length === 0 && (
                <tr>
                  <td colSpan={7} className="text-center text-mute">
                    {audit === null ? t("admin.loading") : t("admin.audit.empty")}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Section>
    </div>
  );
}

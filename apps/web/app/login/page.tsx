"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { API, ApiError, login } from "@/lib/api";
import { authRequired, isLoggedIn } from "@/lib/auth";
import { useT, type TFunction } from "@/lib/i18n";
import AgentCrew from "@/components/AgentCrew";
import LanguageSwitch from "@/components/LanguageSwitch";
import { Wordmark } from "@/components/Nav";
import UiSwitch from "@/components/UiSwitch";

// "next" comes from the URL: only same-site paths are allowed, so it cannot send the user off-site.
function safeNext(raw: string | null): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/\\")) return "/";
  return raw;
}

function nextFromUrl(): string {
  return safeNext(new URLSearchParams(window.location.search).get("next"));
}

// The shell hides the rail and top bar on /login, but <main> still adds padding and a max width.
// This escapes both so the page is truly full-screen.
const FULL_BLEED = "relative left-1/2 right-1/2 -mx-[50vw] -my-6 w-screen min-h-screen md:-my-10";

/** Turns a failed sign-in into a translated line. 401 wording depends on which form was used. */
function loginErrorText(err: unknown, byKey: boolean, t: TFunction): string {
  if (err instanceof ApiError) {
    if (err.status === 0) return t("login.offline", { api: API || "the API" });
    if (err.status === 401) return t(byKey ? "login.wrongKey" : "login.wrongCredentials");
    if (err.status === 429) {
      return err.retryAfter !== null
        ? t("login.rateLimited", { seconds: err.retryAfter })
        : t("login.rateLimitedNoWait");
    }
    return t("login.failed", { status: err.status });
  }
  return t("errors.failed");
}

const INPUT_CLASS = "kv-input border-line-ink bg-ink-3 text-paper focus:bg-ink-4";

export default function LoginPage() {
  const router = useRouter();
  const t = useT();
  // "password" is the default; "key" is the legacy shared access key.
  const [byKey, setByKey] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [key, setKey] = useState("");
  const [checking, setChecking] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const target = nextFromUrl();
    let alive = true;
    authRequired().then(
      (required) => {
        if (!alive) return;
        // No login needed here, or already signed in: nothing to do on this page.
        if (!required || isLoggedIn()) router.replace(target);
        else setChecking(false);
      },
      () => {
        if (alive) setChecking(false); // API offline: show the form and let sign-in report it
      },
    );
    return () => {
      alive = false;
    };
  }, [router]);

  function switchMode() {
    setByKey((on) => !on);
    setError(null);
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (byKey) {
      if (!key) {
        setError(t("login.keyRequired"));
        return;
      }
    } else if (!username.trim()) {
      setError(t("login.usernameRequired"));
      return;
    } else if (!password) {
      setError(t("login.passwordRequired"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const target = nextFromUrl();
      if (byKey) await login({ key });
      else await login({ username: username.trim(), password });
      setKey("");
      setPassword("");
      router.replace(target);
    } catch (err) {
      setError(loginErrorText(err, byKey, t));
      setBusy(false);
    }
  }

  if (checking)
    return (
      <div className={`${FULL_BLEED} grid place-items-center bg-ink text-paper`}>
        <p className="kv-label text-mute-ink">{t("login.checking")}</p>
      </div>
    );

  return (
    <div className={`${FULL_BLEED} grid place-items-center bg-ink px-5 py-10 text-paper`}>
      <LanguageSwitch className="absolute left-4 top-4" />
      <UiSwitch current="2" className="absolute right-4 top-4" />
      <div className="kv-rise flex w-full max-w-[380px] flex-col items-center gap-7 text-center">
        <div className="flex flex-col items-center gap-3">
          <Wordmark className="text-paper" />
          <p className="kv-label tracking-[0.22em] text-mute-ink">{t("login.tagline")}</p>
        </div>
        <AgentCrew width={360} className="text-paper/85" title={t("login.crewTitle")} />

        <div className="space-y-2">
          <h1 className="kv-h1 text-[34px] text-paper">{t("login.title")}</h1>
          <p className="text-[13px] leading-relaxed text-mute-ink">
            {byKey ? t("login.ledeKey") : t("login.ledeCredentials")}
          </p>
        </div>

        <form onSubmit={onSubmit} noValidate className="w-full space-y-3 text-left">
          {byKey ? (
            <label className="block space-y-2">
              <span className="kv-label block text-mute-ink">{t("login.accessKey")}</span>
              <input
                type="password"
                name="access-key"
                autoComplete="off"
                autoCapitalize="none"
                spellCheck={false}
                value={key}
                onChange={(e) => setKey(e.target.value)}
                className={`${INPUT_CLASS} font-mono`}
              />
            </label>
          ) : (
            <>
              <label className="block space-y-2">
                <span className="kv-label block text-mute-ink">{t("login.username")}</span>
                <input
                  type="text"
                  name="username"
                  autoComplete="username"
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  className={INPUT_CLASS}
                />
              </label>
              <div className="block space-y-2">
                <label htmlFor="kv-login-password" className="kv-label block text-mute-ink">
                  {t("login.password")}
                </label>
                <div className="relative">
                  <input
                    id="kv-login-password"
                    type={showPassword ? "text" : "password"}
                    name="password"
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className={`${INPUT_CLASS} pr-12`}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((on) => !on)}
                    aria-label={t(showPassword ? "login.hidePassword" : "login.showPassword")}
                    aria-pressed={showPassword}
                    aria-controls="kv-login-password"
                    className="absolute right-1.5 top-1/2 grid h-8 w-9 -translate-y-1/2 place-items-center rounded-full text-mute-ink transition-colors hover:text-paper"
                  >
                    <svg viewBox="0 0 24 24" width={18} height={18} fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <path d="M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12z" />
                      <circle cx="12" cy="12" r="3" />
                      {showPassword && <path d="M4 4l16 16" />}
                    </svg>
                  </button>
                </div>
              </div>
            </>
          )}

          <button type="submit" disabled={busy} className="kv-btn kv-btn-signal w-full">
            {busy ? t("login.submitting") : t("login.submit")}
          </button>
          {error && (
            <p role="alert" className="text-center text-sm text-signal">
              {error}
            </p>
          )}
          <p className="text-center">
            <button
              type="button"
              onClick={switchMode}
              className="text-[12px] text-mute-ink underline-offset-4 transition-colors hover:text-paper hover:underline"
            >
              {byKey ? t("login.useCredentials") : t("login.useKey")}
            </button>
          </p>
        </form>

        <div className="kv-card-ink w-full space-y-4 text-left">
          <p className="kv-serif text-[19px] leading-tight text-signal">{t("login.pitch")}</p>
          <dl className="grid grid-cols-3 gap-3 border-t border-line-ink pt-4">
            <div className="space-y-1">
              <dt className="kv-label text-mute-ink">{t("login.pitchCloaking")}</dt>
              <dd className="text-[13px] text-paper">{t("login.pitchCloakingNote")}</dd>
            </div>
            <div className="space-y-1">
              <dt className="kv-label text-mute-ink">{t("login.pitchRedirects")}</dt>
              <dd className="text-[13px] text-paper">{t("login.pitchRedirectsNote")}</dd>
            </div>
            <div className="space-y-1">
              <dt className="kv-label text-mute-ink">{t("login.pitchSpam")}</dt>
              <dd className="text-[13px] text-paper">{t("login.pitchSpamNote")}</dd>
            </div>
          </dl>
        </div>
      </div>
    </div>
  );
}

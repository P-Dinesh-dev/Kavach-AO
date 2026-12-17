"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { Wordmark } from "@/components/Nav";
import UiSwitch from "@/components/UiSwitch";
import AgentCrew from "@/components/AgentCrew";
import { authRequired, isLoggedIn, login, LoginError } from "@/lib/auth";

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

export default function LoginPage() {
  const router = useRouter();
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

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!key) {
      setError("Enter the access key.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const target = nextFromUrl();
      await login(key);
      setKey("");
      router.replace(target);
    } catch (err) {
      setError(err instanceof LoginError ? err.message : "Sign-in failed.");
      setBusy(false);
    }
  }

  if (checking)
    return (
      <div className={`${FULL_BLEED} grid place-items-center bg-ink text-paper`}>
        <p className="kv-label text-mute-ink">Checking sign-in...</p>
      </div>
    );

  return (
    <div className={`${FULL_BLEED} grid place-items-center bg-ink px-5 py-10 text-paper`}>
      <UiSwitch current="2" className="absolute right-4 top-4" />
      <div className="kv-rise flex w-full max-w-[380px] flex-col items-center gap-7 text-center">
        <div className="flex flex-col items-center gap-3">
          <Wordmark className="text-paper" />
          <p className="kv-label tracking-[0.22em] text-mute-ink">Agent dashboard</p>
        </div>
        <AgentCrew width={360} className="text-paper/85" title="The Kavach agents at work" />

        <div className="space-y-2">
          <h1 className="kv-h1 text-[34px] text-paper">Sign in to Kavach</h1>
          <p className="text-[13px] leading-relaxed text-mute-ink">Enter the dashboard access key to continue.</p>
        </div>

        <form onSubmit={onSubmit} className="w-full space-y-3 text-left">
          <label className="block space-y-2">
            <span className="kv-label block text-mute-ink">Access key</span>
            <input
              type="password"
              autoComplete="current-password"
              value={key}
              onChange={(e) => setKey(e.target.value)}
              className="kv-input border-line-ink bg-ink-3 font-mono text-paper focus:bg-ink-4"
            />
          </label>
          <button type="submit" disabled={busy} className="kv-btn kv-btn-signal w-full">
            {busy ? "Signing in..." : "Sign in"}
          </button>
          {error && <p className="text-center text-sm text-signal">{error}</p>}
        </form>

        <div className="kv-card-ink w-full space-y-4 text-left">
          <p className="kv-serif text-[19px] leading-tight text-signal">
            Kavach checks what Google sees, and what your visitors get.
          </p>
          <dl className="grid grid-cols-3 gap-3 border-t border-line-ink pt-4">
            <div className="space-y-1">
              <dt className="kv-label text-mute-ink">Cloaking</dt>
              <dd className="text-[13px] text-paper">Different pages for bots</dd>
            </div>
            <div className="space-y-1">
              <dt className="kv-label text-mute-ink">Redirects</dt>
              <dd className="text-[13px] text-paper">Hops traced end to end</dd>
            </div>
            <div className="space-y-1">
              <dt className="kv-label text-mute-ink">Spam</dt>
              <dd className="text-[13px] text-paper">Planted text found</dd>
            </div>
          </dl>
        </div>
      </div>
    </div>
  );
}

"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { Wordmark } from "@/components/v1/Nav";
import UiSwitch from "@/components/UiSwitch";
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
      <div className={`${FULL_BLEED} grid place-items-center`}>
        <p className="kv-label">Checking sign-in...</p>
      </div>
    );

  return (
    <div className={FULL_BLEED}>
      <UiSwitch current="1" className="absolute right-6 top-6 z-10" />
      <div className="grid min-h-screen gap-4 p-4 md:grid-cols-[1.15fr_1fr] md:p-5">
        <aside className="kv-rise relative flex flex-col justify-between gap-12 overflow-hidden rounded-3xl bg-ink p-7 text-paper md:p-12">
          <Wordmark className="text-paper" />

          <div className="space-y-6">
            <h1 className="kv-h1 max-w-xl">The other side of the search result.</h1>
            <p className="kv-serif max-w-lg text-[24px] leading-tight text-signal md:text-[30px]">
              Kavach checks what Google sees, and what your visitors get.
            </p>
          </div>

          <dl className="grid grid-cols-3 gap-3 border-t border-line-ink pt-5">
            <div className="space-y-1">
              <dt className="kv-label text-mute-ink">Cloaking</dt>
              <dd className="font-display text-[15px] text-paper">Different pages for bots</dd>
            </div>
            <div className="space-y-1">
              <dt className="kv-label text-mute-ink">Redirects</dt>
              <dd className="font-display text-[15px] text-paper">Hops traced end to end</dd>
            </div>
            <div className="space-y-1">
              <dt className="kv-label text-mute-ink">Spam</dt>
              <dd className="font-display text-[15px] text-paper">Planted text found</dd>
            </div>
          </dl>
        </aside>

        <div className="kv-rise flex items-center justify-center md:p-6">
          <div className="kv-card w-full max-w-md space-y-6 p-6 md:p-8">
            <div className="space-y-2">
              <h2 className="kv-h2 text-[28px]">Sign in</h2>
              <p className="text-[15px] leading-relaxed text-mute">Enter the dashboard access key to continue.</p>
            </div>
            <form onSubmit={onSubmit} className="space-y-4">
              <label className="block space-y-2">
                <span className="kv-label block">Access key</span>
                <input
                  type="password"
                  autoComplete="current-password"
                  value={key}
                  onChange={(e) => setKey(e.target.value)}
                  className="kv-input font-mono"
                />
              </label>
              <button type="submit" disabled={busy} className="kv-btn kv-btn-signal w-full">
                {busy ? "Signing in..." : "Sign in"}
              </button>
              {error && <p className="text-sm text-signal">{error}</p>}
            </form>
          </div>
        </div>
      </div>
    </div>
  );
}

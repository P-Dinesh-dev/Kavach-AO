"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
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

  if (checking) return <p className="text-sm text-slate-400">Checking sign-in...</p>;

  return (
    <div className="mx-auto max-w-md space-y-4">
      <div className="flex justify-end">
        <UiSwitch current="1" className="text-slate-700" />
      </div>
      <h1 className="text-2xl font-semibold">Sign in</h1>
      <p className="text-sm text-slate-600">Enter the dashboard access key to continue.</p>
      <form onSubmit={onSubmit} className="space-y-3 rounded border border-slate-200 bg-white p-4">
        <label className="block text-sm">
          <span className="mb-1 block font-medium">Access key</span>
          <input
            type="password"
            autoComplete="current-password"
            value={key}
            onChange={(e) => setKey(e.target.value)}
            className="w-full rounded border border-slate-300 p-2 font-mono text-sm"
          />
        </label>
        <button
          type="submit"
          disabled={busy}
          className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          {busy ? "Signing in..." : "Sign in"}
        </button>
        {error && <p className="text-sm text-red-700">{error}</p>}
      </form>
    </div>
  );
}

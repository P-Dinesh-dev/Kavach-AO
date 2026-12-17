"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { refreshMediaTicket, useAuthSnapshot } from "@/lib/auth";

// Pages that work logged out. Everything else needs a session when the API requires one.
const PUBLIC_PATHS = ["/login", "/check", "/health", "/guide"];
const REFRESH_MS = 5 * 60 * 1000;

function isPublicPath(pathname: string): boolean {
  return PUBLIC_PATHS.some((p) => pathname === p || pathname.startsWith(`${p}/`));
}

/**
 * Guards protected pages and keeps the media ticket fresh. Children are not rendered until the
 * session and ticket are known, so no page builds URLs before the ticket is available.
 */
export default function AuthGate({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const snap = useAuthSnapshot();
  const [ticketReady, setTicketReady] = useState(false);
  const publicPage = isPublicPath(pathname);
  const needsLogin = !publicPage && snap.ready && snap.required && !snap.loggedIn;

  // On load, then every 5 minutes: fetch a new media ticket when fewer than 10 minutes remain.
  useEffect(() => {
    if (!snap.ready || !snap.required || !snap.loggedIn) return;
    let alive = true;
    const run = () => {
      refreshMediaTicket()
        .catch(() => undefined)
        .finally(() => {
          if (alive) setTicketReady(true);
        });
    };
    run();
    const id = setInterval(run, REFRESH_MS);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [snap.ready, snap.required, snap.loggedIn]);

  useEffect(() => {
    if (!needsLogin) return;
    const next = window.location.pathname + window.location.search;
    router.replace(`/login?next=${encodeURIComponent(next)}`);
  }, [needsLogin, router]);

  if (publicPage) return <>{children}</>;
  if (!snap.ready || needsLogin) return null;
  if (snap.required && !ticketReady) return null;
  return <>{children}</>;
}

import { useEffect, useState } from "react";
import { API } from "./config";

// Browser-side session. The API issues a session token (sent as a Bearer header) and a short-lived
// media ticket (sent as ?t= on URLs the browser loads itself: images, reports, WebSocket, noVNC).
// When the API reports auth_required=false (local dev) nothing is stored and nothing is attached.

const SESSION_KEY = "kavach.session";
const MEDIA_KEY = "kavach.media";
const REFRESH_BEFORE_MS = 10 * 60 * 1000;
const FALLBACK_TTL_MS = 60 * 60 * 1000;
export const AUTH_CHANGE_EVENT = "kavach-auth-change";

interface Stored {
  value: string;
  expiresAt: number; // epoch ms
}

// The API may send expiries as ISO strings or as epoch seconds/milliseconds.
function toEpochMs(v: unknown): number {
  let ms = Number.NaN;
  if (typeof v === "number") {
    ms = v < 1e12 ? v * 1000 : v;
  } else if (typeof v === "string" && v.trim() !== "") {
    const n = Number(v);
    ms = Number.isFinite(n) ? (n < 1e12 ? n * 1000 : n) : Date.parse(v);
  }
  return Number.isFinite(ms) && ms > 0 ? ms : Date.now() + FALLBACK_TTL_MS;
}

function hasWindow(): boolean {
  return typeof window !== "undefined";
}

function notify(): void {
  if (hasWindow()) window.dispatchEvent(new Event(AUTH_CHANGE_EVENT));
}

function read(key: string): Stored | null {
  if (!hasWindow()) return null;
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return null;
    const s = JSON.parse(raw) as Partial<Stored>;
    if (typeof s.value === "string" && typeof s.expiresAt === "number" && s.expiresAt > Date.now()) {
      return { value: s.value, expiresAt: s.expiresAt };
    }
    window.localStorage.removeItem(key); // expired
  } catch {
    // Unreadable storage counts as "not signed in".
  }
  return null;
}

function write(key: string, s: Stored): void {
  window.localStorage.setItem(key, JSON.stringify(s));
}

// ---- Session and ticket getters -------------------------------------------

export function getSessionToken(): string | null {
  return read(SESSION_KEY)?.value ?? null;
}

export function getMediaTicket(): string | null {
  return read(MEDIA_KEY)?.value ?? null;
}

export function isLoggedIn(): boolean {
  return getSessionToken() !== null;
}

export function logout(): void {
  if (!hasWindow()) return;
  window.localStorage.removeItem(SESSION_KEY);
  window.localStorage.removeItem(MEDIA_KEY);
  notify();
}

export function redirectToLogin(): void {
  const next = window.location.pathname + window.location.search;
  // A full page load (not a client route change) on purpose: a rejected session must reset all page state.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  window.location.href = `/login?next=${encodeURIComponent(next)}`;
}

// ---- Auth status (cached) --------------------------------------------------

let requiredPromise: Promise<boolean> | null = null;

/** True when the API wants a login. Anything other than an explicit false counts as required. */
export function authRequired(): Promise<boolean> {
  if (requiredPromise === null) {
    requiredPromise = fetch(`${API}/api/auth/status`, { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw new Error(`auth status HTTP ${res.status}`);
        const body = (await res.json()) as { auth_required?: unknown };
        return body.auth_required !== false;
      })
      .catch((err: unknown) => {
        requiredPromise = null; // allow a retry on the next call
        throw err;
      });
  }
  return requiredPromise;
}

// ---- Login and media ticket refresh ----------------------------------------

export class LoginError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function login(key: string): Promise<void> {
  let res: Response;
  try {
    res = await fetch(`${API}/api/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key }),
      cache: "no-store",
    });
  } catch {
    throw new LoginError(0, `API offline (cannot reach ${API || "the API"}).`);
  }
  if (res.status === 401) throw new LoginError(401, "That key is not correct.");
  if (res.status === 429) throw new LoginError(429, "Too many attempts. Wait a few minutes and try again.");
  if (!res.ok) throw new LoginError(res.status, `Sign-in failed (HTTP ${res.status}).`);

  const body = (await res.json()) as {
    token?: unknown;
    expires_at?: unknown;
    media_ticket?: unknown;
    media_expires_at?: unknown;
  };
  if (typeof body.token !== "string") throw new LoginError(res.status, "Unexpected response from the API.");
  write(SESSION_KEY, { value: body.token, expiresAt: toEpochMs(body.expires_at) });
  if (typeof body.media_ticket === "string") {
    write(MEDIA_KEY, { value: body.media_ticket, expiresAt: toEpochMs(body.media_expires_at) });
  } else {
    window.localStorage.removeItem(MEDIA_KEY);
  }
  notify();
}

/** Fetches a new media ticket when none is held or fewer than 10 minutes remain. Never throws. */
export async function refreshMediaTicket(): Promise<void> {
  const session = read(SESSION_KEY);
  if (!session) return;
  const media = read(MEDIA_KEY);
  if (media && media.expiresAt - Date.now() > REFRESH_BEFORE_MS) return;

  let res: Response;
  try {
    res = await fetch(`${API}/api/auth/media-ticket`, {
      cache: "no-store",
      headers: { Authorization: `Bearer ${session.value}` },
    });
  } catch {
    return; // API offline: keep the current ticket until it expires
  }
  if (res.status === 401) {
    logout();
    return;
  }
  if (!res.ok) return;
  try {
    const body = (await res.json()) as { ticket?: unknown; expires_at?: unknown };
    if (typeof body.ticket === "string") {
      write(MEDIA_KEY, { value: body.ticket, expiresAt: toEpochMs(body.expires_at) });
      notify();
    }
  } catch {
    // Malformed body: keep the current ticket.
  }
}

// ---- URL helpers -----------------------------------------------------------

/** Appends t=<media ticket>. Returns the URL unchanged when there is no ticket (local dev). */
export function withTicket(url: string): string {
  const ticket = getMediaTicket();
  if (!ticket) return url;
  const sep = url.includes("?") ? "&" : "?";
  return `${url}${sep}t=${encodeURIComponent(ticket)}`;
}

/**
 * noVNC URLs look like .../vnc.html?...&path=vnc/1/websockify. Only the websocket is protected, so the
 * ticket goes inside the path parameter: path=vnc/1/websockify?t=<ticket>. Idempotent: an existing
 * ticket in the path is replaced. URLs without a path parameter (local dev) are returned unchanged.
 */
export function withVncTicket(url: string): string {
  const ticket = getMediaTicket();
  if (!ticket) return url;
  let u: URL;
  try {
    u = new URL(url);
  } catch {
    return url;
  }
  const path = u.searchParams.get("path");
  if (path === null) return url;
  const bare = path.split("?")[0];
  u.searchParams.set("path", `${bare}?t=${encodeURIComponent(ticket)}`);
  return u.toString();
}

// ---- React state ------------------------------------------------------------

export interface AuthSnapshot {
  ready: boolean; // the auth status has been read
  required: boolean; // the API requires a login (fails closed if the status cannot be read)
  loggedIn: boolean; // a session token is stored
}

export function useAuthSnapshot(): AuthSnapshot {
  const [snap, setSnap] = useState<AuthSnapshot>({ ready: false, required: true, loggedIn: false });

  useEffect(() => {
    let alive = true;
    authRequired().then(
      (required) => {
        if (alive) setSnap({ ready: true, required, loggedIn: isLoggedIn() });
      },
      () => {
        if (alive) setSnap({ ready: true, required: true, loggedIn: isLoggedIn() });
      },
    );
    const onChange = () => {
      if (alive) setSnap((s) => ({ ...s, loggedIn: isLoggedIn() }));
    };
    window.addEventListener(AUTH_CHANGE_EVENT, onChange);
    window.addEventListener("storage", onChange);
    return () => {
      alive = false;
      window.removeEventListener(AUTH_CHANGE_EVENT, onChange);
      window.removeEventListener("storage", onChange);
    };
  }, []);

  return snap;
}

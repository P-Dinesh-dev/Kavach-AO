import { useMemo, useSyncExternalStore } from "react";
import { AUTH_CHANGE_EVENT, getSessionToken, isLoggedIn } from "./auth";
import type { MessageKey, TFunction } from "./i18n";

// Who is signed in, and in which role. The API decides what each role may do; this only drives what the UI
// shows. The token and media ticket live in the keys lib/auth.ts reads ("kavach.session", "kavach.media"), and
// the user (username + role) sits beside them under "kavach.user", in the same {value, expiresAt} shape.

export type Role = "analyst" | "admin";

export interface SessionUser {
  username: string;
  role: Role;
}

/** The fields of a successful POST /api/auth/login that the browser keeps. */
export interface LoginBody {
  token: string;
  expires_at?: unknown;
  media_ticket?: unknown;
  media_expires_at?: unknown;
  username: string;
  role: string;
}

const SESSION_KEY = "kavach.session";
const MEDIA_KEY = "kavach.media";
const USER_KEY = "kavach.user";
const FALLBACK_TTL_MS = 60 * 60 * 1000;

const ROLE_KEYS = {
  analyst: "roles.analyst",
  admin: "roles.admin",
} as const satisfies Record<Role, MessageKey>;

/** Unknown roles from the API get the least privilege in the UI ("analyst"). The API still enforces. */
export function toRole(value: unknown): Role {
  return value === "admin" ? "admin" : "analyst";
}

/** Translated role name. */
export function roleLabel(t: TFunction, role: Role | null | undefined): string {
  if (role === "admin" || role === "analyst") return t(ROLE_KEYS[role]);
  return t("roles.unknown");
}

// Same rule as lib/auth.ts: epoch seconds, epoch milliseconds, or an ISO string. Missing means one hour.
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

function notify(): void {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(AUTH_CHANGE_EVENT));
}

function writeStored(key: string, value: string, expiresAt: number): void {
  window.localStorage.setItem(key, JSON.stringify({ value, expiresAt }));
}

/** Stores the token, the media ticket and the user after a successful login. */
export function saveSession(body: LoginBody): SessionUser {
  const user: SessionUser = { username: body.username, role: toRole(body.role) };
  writeStored(SESSION_KEY, body.token, toEpochMs(body.expires_at));
  if (typeof body.media_ticket === "string") {
    writeStored(MEDIA_KEY, body.media_ticket, toEpochMs(body.media_expires_at));
  } else {
    window.localStorage.removeItem(MEDIA_KEY);
  }
  window.localStorage.setItem(USER_KEY, JSON.stringify(user));
  notify();
  return user;
}

/** Refreshes the stored user (for example from GET /api/auth/me). Does nothing without a session. */
export function rememberUser(user: SessionUser): void {
  if (typeof window === "undefined" || !getSessionToken()) return;
  window.localStorage.setItem(USER_KEY, JSON.stringify({ username: user.username, role: toRole(user.role) }));
  notify();
}

function parseUser(raw: string): SessionUser | null {
  if (!raw) return null;
  try {
    const value = JSON.parse(raw) as { username?: unknown; role?: unknown };
    if (typeof value.username === "string" && value.username !== "") {
      return { username: value.username, role: toRole(value.role) };
    }
  } catch {
    // Unreadable entry: treat as signed out for display.
  }
  return null;
}

/** The signed-in user, or null with no session (also when the session has expired). */
export function getSessionUser(): SessionUser | null {
  if (typeof window === "undefined" || !isLoggedIn()) return null;
  try {
    return parseUser(window.localStorage.getItem(USER_KEY) ?? "");
  } catch {
    return null;
  }
}

function subscribe(onChange: () => void): () => void {
  window.addEventListener(AUTH_CHANGE_EVENT, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(AUTH_CHANGE_EVENT, onChange);
    window.removeEventListener("storage", onChange);
  };
}

// The raw string is the snapshot, so React sees a stable value until the stored user actually changes.
function rawSnapshot(): string {
  if (!isLoggedIn()) return "";
  try {
    return window.localStorage.getItem(USER_KEY) ?? "";
  } catch {
    return "";
  }
}

/** Reacts to sign-in, sign-out and role refreshes in this tab and in other tabs. */
export function useSessionUser(): SessionUser | null {
  const raw = useSyncExternalStore(subscribe, rawSnapshot, () => "");
  return useMemo(() => parseUser(raw), [raw]);
}

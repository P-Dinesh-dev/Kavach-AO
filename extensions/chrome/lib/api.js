// API base URL helpers. Pure, no chrome.* APIs.

export const DEFAULT_API_BASE = 'http://localhost:8001';

/**
 * Validate and normalise the API base the user typed.
 * Empty input falls back to the default. Only the origin is kept, so a path or trailing slash is dropped.
 * Throws Error with a user-facing message when the value is not an http(s) URL.
 */
export function normalizeApiBase(value) {
  const raw = typeof value === 'string' ? value.trim() : '';
  if (!raw) return DEFAULT_API_BASE;

  let url;
  try {
    url = new URL(raw);
  } catch {
    throw new Error('Enter a full URL, for example http://localhost:8001');
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') {
    throw new Error('The API address must start with http:// or https://');
  }
  if (url.username || url.password) {
    throw new Error('Do not put a username or password in the API address');
  }
  return url.origin;
}

/** Join the API origin and an absolute path such as /api/watchlist. */
export function apiUrl(base, path) {
  return `${String(base).replace(/\/+$/, '')}${path}`;
}

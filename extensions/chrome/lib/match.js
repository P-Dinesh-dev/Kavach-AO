// Pure matching logic for the Kavach browser guard.
// No chrome.* APIs in this file, so it runs under Node's test runner too.
// Everything is matched locally against the cached lists; no URL leaves the browser here.

/** Lowercase, trim, drop trailing dots. Non-strings become ''. */
export function normalizeHost(value) {
  if (typeof value !== 'string') return '';
  return value.trim().toLowerCase().replace(/\.+$/, '');
}

/** Like normalizeHost, and also strips a leading "*." wildcard from list entries. */
export function normalizeDomain(value) {
  return normalizeHost(value).replace(/^\*\./, '');
}

/** Hostname for an http(s) URL, lowercased. Returns null for anything else (chrome://, file:, junk). */
export function hostFromUrl(input) {
  let url;
  try {
    url = new URL(String(input));
  } catch {
    return null;
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return null;
  return normalizeHost(url.hostname) || null;
}

/** True when host is exactly domain or a subdomain of it. "a.b.gov.in" matches "b.gov.in"; "evilgov.in" does not match "gov.in". */
export function hostMatches(host, domain) {
  const h = normalizeHost(host);
  const d = normalizeDomain(domain);
  if (!h || !d) return false;
  return h === d || h.endsWith('.' + d);
}

/** Among rows whose `domain` matches host, return the most specific one (longest domain). */
export function mostSpecificMatch(host, rows) {
  let best = null;
  for (const row of Array.isArray(rows) ? rows : []) {
    if (!row || typeof row !== 'object') continue;
    const domain = normalizeDomain(row.domain);
    if (!domain || !hostMatches(host, domain)) continue;
    if (!best || domain.length > best.domain.length) best = { row, domain };
  }
  return best;
}

/**
 * Classify a host against the cached lists.
 *
 * watchlist rows: { domain, still_compromised }
 * lookalike rows: { domain, resembles }
 *
 * Status:
 *  - 'compromised': matches a watchlist row with still_compromised !== false (fail safe: unknown counts as compromised)
 *  - 'safe':        matches a watchlist row explicitly marked still_compromised === false
 *  - 'lookalike':   matches a look-alike row; `resembles` names the real site
 *  - 'unknown':     on neither list
 * Watchlist matches win over look-alike matches.
 */
export function classifyHost(host, { watchlist = [], lookalikes = [] } = {}) {
  const h = normalizeHost(host);
  const none = { status: 'unknown', host: h || null, domain: null, resembles: null };
  if (!h) return none;

  const watch = mostSpecificMatch(h, watchlist);
  if (watch) {
    const cleared = watch.row.still_compromised === false;
    return {
      status: cleared ? 'safe' : 'compromised',
      host: h,
      domain: watch.domain,
      resembles: null,
    };
  }

  const look = mostSpecificMatch(h, lookalikes);
  if (look) {
    return {
      status: 'lookalike',
      host: h,
      domain: look.domain,
      resembles: normalizeDomain(look.row.resembles) || null,
    };
  }

  return none;
}

/** Convenience wrapper: URL string in, classification out. Non-http(s) URLs are 'unknown'. */
export function classifyUrl(url, lists = {}) {
  const host = hostFromUrl(url);
  if (!host) return { status: 'unknown', host: null, domain: null, resembles: null };
  return classifyHost(host, lists);
}

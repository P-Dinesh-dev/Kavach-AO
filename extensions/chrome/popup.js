// Popup: shows the status of the current tab from the cached lists.
// The only network request made from here is the "Check this link" click.

import { classifyUrl, hostFromUrl } from './lib/match.js';
import { DEFAULT_API_BASE, apiUrl } from './lib/api.js';

const $ = (id) => document.getElementById(id);
let currentUrl = '';

init();

async function init() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  currentUrl = tab?.url || '';

  const { watchlist = [], lookalikes = [], refreshedAt = null, lastError = null } =
    await chrome.storage.local.get(['watchlist', 'lookalikes', 'refreshedAt', 'lastError']);

  $('refreshed').textContent = refreshedAt ? new Date(refreshedAt).toLocaleString() : 'never';
  if (lastError) {
    $('error').hidden = false;
    $('error').textContent = `Last refresh failed: ${lastError}`;
  }

  const host = hostFromUrl(currentUrl);
  if (!host) {
    $('host').textContent = '';
    setStatus('unknown', 'This page is not a web address, so Kavach cannot check it.');
    $('check').disabled = true;
    return;
  }

  $('host').textContent = host;
  const result = classifyUrl(currentUrl, { watchlist, lookalikes });
  setStatus(result.status, describe(result));
  $('check').addEventListener('click', checkLink);
}

function describe(r) {
  if (r.status === 'compromised') {
    return `Warning: ${r.domain} is an official site that Kavach still lists as compromised. Treat its content with caution.`;
  }
  if (r.status === 'lookalike') {
    return r.resembles
      ? `Look-alike of ${r.resembles}. This address imitates the real site ${r.resembles}. Check you are on the official address.`
      : 'Look-alike of a known official site. Check you are on the official address.';
  }
  if (r.status === 'safe') {
    return `${r.domain} is an official site that Kavach has cleared.`;
  }
  return "Not on Kavach's lists. Kavach has not checked this site. Use Check this link to ask the Kavach API.";
}

function setStatus(status, text) {
  const el = $('status');
  el.dataset.status = status;
  el.textContent = text;
}

async function checkLink() {
  const button = $('check');
  const out = $('checkResult');
  button.disabled = true;
  out.textContent = 'Checking...';
  try {
    const { apiBase } = await chrome.storage.local.get('apiBase');
    const base = typeof apiBase === 'string' && apiBase ? apiBase : DEFAULT_API_BASE;
    const res = await fetch(apiUrl(base, '/api/check'), {
      method: 'POST',
      credentials: 'omit',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({ url: currentUrl }),
      signal: AbortSignal.timeout(20000),
    });
    if (!res.ok) throw new Error(`API returned HTTP ${res.status}`);
    out.textContent = summarize(await res.json());
  } catch (err) {
    out.textContent = `Check failed: ${err?.message || err}`;
  } finally {
    button.disabled = false;
  }
}

// Plain words for each POST /api/check verdict (see apps/api/README.md).
const VERDICT_TEXT = {
  compromised: 'Hacked: this official site is showing gambling or scam content.',
  dangerous: 'Dangerous: Google Safe Browsing lists this link.',
  lookalike: 'Fake copy: this is not the official site.',
  official: 'Official site: no known problems.',
  no_known_issues: 'No known problems found (not an official site).',
  unknown: 'Could not check this link right now; try again later.',
};

function summarize(data) {
  if (data && data.verdict) {
    const head = VERDICT_TEXT[data.verdict] || data.verdict;
    const real = data.lookalike_of ? ` The real site is ${data.lookalike_of}.` : '';
    const reasons = Array.isArray(data.reasons) && data.reasons.length ? `\n• ${data.reasons.slice(0, 3).join('\n• ')}` : '';
    return `${head}${real}${reasons}`;
  }
  return JSON.stringify(data).slice(0, 300);
}

// Kavach guard service worker (MV3, ES module).
// Downloads two lists from the API every 30 minutes and on install, caches them in
// chrome.storage.local, and classifies tab URLs locally. No browsing data is sent anywhere.

import { classifyUrl } from './lib/match.js';
import { DEFAULT_API_BASE, apiUrl } from './lib/api.js';

const ALARM = 'kavach-refresh';
const PERIOD_MINUTES = 30;
const FETCH_TIMEOUT_MS = 15000;

const BADGES = {
  compromised: { text: '!', color: '#c62828' },
  lookalike: { text: '!', color: '#ef6c00' },
};

// Top-level registration so the worker handles events after it wakes.
chrome.runtime.onInstalled.addListener(() => {
  ensureAlarm();
  refreshLists();
});
chrome.runtime.onStartup.addListener(() => ensureAlarm());
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === ALARM) refreshLists();
});
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === 'local' && changes.apiBase) refreshLists();
});
chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (changeInfo.url || changeInfo.status === 'complete') {
    checkTab(tabId, tab.url);
  }
});
chrome.tabs.onActivated.addListener(async ({ tabId }) => {
  const tab = await chrome.tabs.get(tabId).catch(() => null);
  if (tab) checkTab(tabId, tab.url);
});

ensureAlarm();

async function ensureAlarm() {
  try {
    const existing = await chrome.alarms.get(ALARM);
    if (!existing) await chrome.alarms.create(ALARM, { periodInMinutes: PERIOD_MINUTES });
  } catch (err) {
    console.warn('kavach: could not schedule refresh', err);
  }
}

async function getApiBase() {
  const { apiBase } = await chrome.storage.local.get('apiBase');
  return typeof apiBase === 'string' && apiBase ? apiBase : DEFAULT_API_BASE;
}

async function getJson(url) {
  const res = await fetch(url, {
    method: 'GET',
    credentials: 'omit',
    cache: 'no-store',
    headers: { Accept: 'application/json' },
    signal: AbortSignal.timeout(FETCH_TIMEOUT_MS),
  });
  if (!res.ok) throw new Error(`${new URL(url).pathname} returned HTTP ${res.status}`);
  return res.json();
}

let refreshing = null;

/** Download both lists. On any failure the previous cache is kept. */
function refreshLists() {
  if (refreshing) return refreshing;
  refreshing = (async () => {
    try {
      const base = await getApiBase();
      const [watchlist, lookalikes] = await Promise.all([
        getJson(apiUrl(base, '/api/watchlist')),
        getJson(apiUrl(base, '/api/lookalikes')),
      ]);
      if (!Array.isArray(watchlist) || !Array.isArray(lookalikes)) {
        throw new Error('unexpected list shape from API');
      }
      await chrome.storage.local.set({
        watchlist,
        lookalikes,
        refreshedAt: new Date().toISOString(),
        lastError: null,
      });
    } catch (err) {
      await chrome.storage.local.set({ lastError: String(err?.message || err) });
    }
    await refreshAllBadges();
  })().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

async function classifyFromCache(url) {
  const { watchlist = [], lookalikes = [] } = await chrome.storage.local.get([
    'watchlist',
    'lookalikes',
  ]);
  return classifyUrl(url, { watchlist, lookalikes });
}

async function checkTab(tabId, url) {
  try {
    const result = await classifyFromCache(url || '');
    const badge = BADGES[result.status];
    await chrome.action.setBadgeText({ tabId, text: badge ? badge.text : '' });
    if (badge) {
      await chrome.action.setBadgeBackgroundColor({ tabId, color: badge.color });
    }
  } catch {
    // Tab closed or not badgeable. Nothing to do.
  }
}

async function refreshAllBadges() {
  const tabs = await chrome.tabs.query({});
  await Promise.all(tabs.map((t) => (t.id != null ? checkTab(t.id, t.url) : null)));
}

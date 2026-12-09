// Options: saves the API base URL and requests host permission for it.

import { DEFAULT_API_BASE, normalizeApiBase } from './lib/api.js';

const $ = (id) => document.getElementById(id);

init();

async function init() {
  const { apiBase } = await chrome.storage.local.get('apiBase');
  $('apiBase').value = typeof apiBase === 'string' && apiBase ? apiBase : DEFAULT_API_BASE;
  $('form').addEventListener('submit', save);
}

function say(text, ok = true) {
  $('message').textContent = text;
  $('message').dataset.ok = ok ? 'true' : 'false';
}

async function save(event) {
  event.preventDefault();
  // No await before permissions.request: it must run inside the click gesture.
  let base;
  try {
    base = normalizeApiBase($('apiBase').value);
  } catch (err) {
    say(err.message, false);
    return;
  }
  const granted = await chrome.permissions.request({ origins: [`${base}/*`] });
  if (!granted) {
    say(`Chrome did not grant access to ${base}, so the guard cannot reach the API.`, false);
    return;
  }
  await chrome.storage.local.set({ apiBase: base });
  $('apiBase').value = base;
  say(`Saved. Lists will refresh from ${base}.`);
}

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { DEFAULT_API_BASE, normalizeApiBase, apiUrl } from '../lib/api.js';

test('default API base is localhost:8001', () => {
  assert.equal(DEFAULT_API_BASE, 'http://localhost:8001');
  assert.equal(normalizeApiBase(''), 'http://localhost:8001');
  assert.equal(normalizeApiBase(undefined), 'http://localhost:8001');
});

test('normalizeApiBase keeps only the origin', () => {
  assert.equal(normalizeApiBase('  https://kavach.example.in/some/path/ '), 'https://kavach.example.in');
  assert.equal(normalizeApiBase('http://127.0.0.1:8000/'), 'http://127.0.0.1:8000');
});

test('normalizeApiBase rejects non-http schemes, junk and credentials', () => {
  assert.throws(() => normalizeApiBase('ftp://x.in'), /http/);
  assert.throws(() => normalizeApiBase('localhost:8001'), /http:\/\/ or https:\/\//);
  assert.throws(() => normalizeApiBase('not a url'), /full URL/);
  assert.throws(() => normalizeApiBase('http://user:pw@host.in'), /username or password/);
});

test('apiUrl joins origin and path without double slashes', () => {
  assert.equal(apiUrl('http://localhost:8001/', '/api/watchlist'), 'http://localhost:8001/api/watchlist');
  assert.equal(apiUrl('http://localhost:8001', '/api/lookalikes'), 'http://localhost:8001/api/lookalikes');
});

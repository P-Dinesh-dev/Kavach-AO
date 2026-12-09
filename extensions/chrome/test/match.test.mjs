import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  hostFromUrl,
  hostMatches,
  classifyHost,
  classifyUrl,
} from '../lib/match.js';

const watchlist = [
  { domain: 'b.gov.in', still_compromised: true },
  { domain: 'cleared.gov.in', still_compromised: false },
  { domain: 'gov.in', still_compromised: true },
];
const lookalikes = [
  { domain: 'sbi-secure.in', resembles: 'sbi.co.in' },
  { domain: 'gov-in-portal.com', resembles: 'gov.in' },
];
const lists = { watchlist, lookalikes };

test('hostFromUrl returns lowercase hostname for http(s) only', () => {
  assert.equal(hostFromUrl('https://B.Gov.IN/path?q=1'), 'b.gov.in');
  assert.equal(hostFromUrl('http://localhost:8001/x'), 'localhost');
  assert.equal(hostFromUrl('chrome://settings'), null);
  assert.equal(hostFromUrl('file:///C:/x.html'), null);
  assert.equal(hostFromUrl('not a url'), null);
  assert.equal(hostFromUrl(''), null);
});

test('hostMatches: exact and subdomain only', () => {
  assert.equal(hostMatches('b.gov.in', 'b.gov.in'), true);
  assert.equal(hostMatches('a.b.gov.in', 'b.gov.in'), true);
  assert.equal(hostMatches('a.b.gov.in', 'GOV.IN'), true);
  assert.equal(hostMatches('evilgov.in', 'gov.in'), false);
  assert.equal(hostMatches('gov.in.evil.com', 'gov.in'), false);
  assert.equal(hostMatches('b.gov.in', 'a.gov.in'), false);
  assert.equal(hostMatches('', 'gov.in'), false);
  assert.equal(hostMatches('gov.in', ''), false);
});

test('hostMatches: wildcard entries and trailing dots are normalised', () => {
  assert.equal(hostMatches('x.gov.in.', '*.gov.in'), true);
});

test('compromised official site is flagged, including subdomains', () => {
  const r = classifyHost('a.b.gov.in', lists);
  assert.equal(r.status, 'compromised');
  assert.equal(r.domain, 'b.gov.in');
});

test('most specific watch entry wins', () => {
  // gov.in is compromised, but cleared.gov.in is explicitly cleared and more specific
  assert.equal(classifyHost('x.cleared.gov.in', lists).status, 'safe');
  assert.equal(classifyHost('other.gov.in', lists).status, 'compromised');
});

test('watch row with still_compromised false is safe', () => {
  const r = classifyHost('cleared.gov.in', lists);
  assert.equal(r.status, 'safe');
  assert.equal(r.domain, 'cleared.gov.in');
});

test('unknown still_compromised value fails safe to compromised', () => {
  const r = classifyHost('p.gov.in', { watchlist: [{ domain: 'p.gov.in' }] });
  assert.equal(r.status, 'compromised');
});

test('look-alike names the real site it imitates', () => {
  const r = classifyHost('www.sbi-secure.in', lists);
  assert.equal(r.status, 'lookalike');
  assert.equal(r.domain, 'sbi-secure.in');
  assert.equal(r.resembles, 'sbi.co.in');
});

test('look-alike matching does not match a suffix string inside another label', () => {
  assert.equal(classifyHost('xgov-in-portal.com', lists).status, 'unknown');
  assert.equal(classifyHost('gov-in-portal.com.attacker.net', lists).status, 'unknown');
});

test('watchlist beats look-alike when both match', () => {
  const r = classifyHost('sbi-secure.in', {
    watchlist: [{ domain: 'sbi-secure.in', still_compromised: true }],
    lookalikes,
  });
  assert.equal(r.status, 'compromised');
});

test('unknown host and empty lists', () => {
  assert.equal(classifyHost('example.com', lists).status, 'unknown');
  assert.equal(classifyHost('example.com', {}).status, 'unknown');
  assert.equal(classifyHost('', lists).status, 'unknown');
});

test('malformed rows are ignored instead of throwing', () => {
  const r = classifyHost('b.gov.in', {
    watchlist: [null, 'junk', { domain: 42 }, { domain: 'b.gov.in', still_compromised: true }],
    lookalikes: undefined,
  });
  assert.equal(r.status, 'compromised');
  assert.equal(classifyHost('b.gov.in', { watchlist: null, lookalikes: 'x' }).status, 'unknown');
});

test('classifyUrl ignores non-web URLs and classifies web URLs', () => {
  assert.equal(classifyUrl('chrome://extensions', lists).status, 'unknown');
  assert.equal(classifyUrl('https://a.b.gov.in/login', lists).status, 'compromised');
  assert.equal(classifyUrl('https://sbi-secure.in/login', lists).resembles, 'sbi.co.in');
});

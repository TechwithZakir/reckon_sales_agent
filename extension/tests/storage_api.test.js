import test from 'node:test';
import assert from 'node:assert/strict';
import { getConnection, saveConnection, wipeAll, wipeCredentialsAndQueue, saveQueue, loadQueue } from '../src/storage.js';
import { createClient, normalizeCandidates, normalizeLookup, normalizeLists, normalizeCapture, normalizeWording, TOKEN_RE } from '../src/api.js';

function area() {
  const data = {};
  return {
    data,
    get: async (keys) => {
      const list = Array.isArray(keys) ? keys : [keys];
      return Object.fromEntries(list.filter((k) => k in data).map((k) => [k, data[k]]));
    },
    set: async (o) => Object.assign(data, o),
    remove: async (k) => (Array.isArray(k) ? k : [k]).forEach((x) => delete data[x]),
    clear: async () => Object.keys(data).forEach((k) => delete data[k]),
  };
}

test('token goes to session storage by default and to local only when asked', async () => {
  const areas = { local: area(), session: area() };
  await saveConnection({ origin: 'https://a.example.com', token: 'rsl_x.' + 'y'.repeat(20), remember: false }, areas);
  assert.ok(areas.session.data.token);
  assert.equal(areas.local.data.token, undefined);
  assert.equal((await getConnection(areas)).remember, false);
  await saveConnection({ origin: 'https://a.example.com', token: 'rsl_x.' + 'z'.repeat(20), remember: true }, areas);
  assert.ok(areas.local.data.token);
  assert.equal(areas.session.data.token, undefined);
  assert.equal((await getConnection(areas)).remember, true);
});

test('sign out wipes token, queue and site', async () => {
  const areas = { local: area(), session: area() };
  await saveConnection({ origin: 'https://a.example.com', token: 'rsl_x.' + 'y'.repeat(20), remember: true }, areas);
  await saveQueue([{ key: 'a' }], areas);
  await wipeAll(areas);
  assert.equal(await getConnection(areas), null);
  assert.deepEqual(await loadQueue(areas), []);
  assert.deepEqual(areas.local.data, {});
  assert.deepEqual(areas.session.data, {});
});

test('a rejected token wipes token and queue but keeps the site address', async () => {
  const areas = { local: area(), session: area() };
  await saveConnection({ origin: 'https://a.example.com', token: 'rsl_x.' + 'y'.repeat(20), remember: false }, areas);
  await saveQueue([{ key: 'a' }], areas);
  await wipeCredentialsAndQueue(areas);
  assert.equal(await getConnection(areas), null);
  assert.equal(areas.local.data.site, 'https://a.example.com');
  assert.deepEqual(await loadQueue(areas), []);
});

test('token shape', () => {
  assert.ok(TOKEN_RE.test('rsl_abc123.' + 'a'.repeat(32)));
  assert.ok(!TOKEN_RE.test('abc'));
  assert.ok(!TOKEN_RE.test('rsl_abc.short'));
  assert.ok(!TOKEN_RE.test('rsl_abc.' + 'a'.repeat(32) + ' x'));
});

const reply = (status, body, headers = {}) => async () => ({ status, headers: { get: (h) => headers[h] ?? null }, json: async () => body });

test('client sends bearer token, no cookies, idempotency key, and unwraps {ok, data}', async () => {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, init });
    return { status: 200, headers: { get: () => null }, json: async () => ({ ok: true, data: { result: 'created', business_name: 'Acme' } }) };
  };
  const c = createClient({ origin: 'https://a.example.com', token: 'rsl_t.secretsecretsecret', fetchImpl });
  const r = await c.capture({ business_name: 'Acme' }, 'key-1');
  assert.equal(r.ok, true);
  assert.equal(r.data.business_name, 'Acme');
  const { url, init } = calls[0];
  assert.equal(url, 'https://a.example.com/api/method/reckon_sales_agent.api_v1_leadcapture.capture');
  assert.equal(init.headers['X-Reckon-Token'], 'rsl_t.secretsecretsecret');
  assert.equal(init.headers['Idempotency-Key'], 'key-1');
  assert.equal(init.credentials, 'omit');
  assert.equal(init.redirect, 'error');
  assert.equal(init.method, 'POST');
  assert.equal(JSON.parse(init.body).business_name, 'Acme');
});

test('also accepts the answer wrapped in {message: ...}', async () => {
  const c = createClient({ origin: 'https://a.example.com', token: 't', fetchImpl: reply(200, { message: { ok: true, data: { company: 'Acme Ltd' } } }) });
  assert.equal((await c.me()).data.company, 'Acme Ltd');
});

test('GET params are query-encoded and empty ones skipped', async () => {
  let seen;
  const fetchImpl = async (url) => {
    seen = url;
    return { status: 200, headers: { get: () => null }, json: async () => ({ ok: true, data: {} }) };
  };
  await createClient({ origin: 'https://a.example.com', token: 't', fetchImpl }).lookup({ name: 'A & B', domain: '' });
  assert.ok(seen.endsWith('.lookup?name=A+%26+B'));
});

test('errors carry code, sentence and Retry-After', async () => {
  let c = createClient({ origin: 'https://a.example.com', token: 't', now: () => 0, fetchImpl: reply(429, { ok: false, error: 'Slow down.', code: 'rate_limited', retry_after: 45 }) });
  let r = await c.me();
  assert.equal(r.status, 429);
  assert.equal(r.ok, false);
  assert.equal(r.code, 'rate_limited');
  assert.equal(r.message, 'Slow down.');
  assert.equal(r.retryAfterMs, 45000);
  c = createClient({ origin: 'https://a.example.com', token: 't', now: () => 0, fetchImpl: reply(429, { ok: false, code: 'rate_limited', retry_after: 45 }, { 'Retry-After': '120' }) });
  assert.equal((await c.me()).retryAfterMs, 120000); // the header wins
  c = createClient({ origin: 'https://a.example.com', token: 't', fetchImpl: reply(403, { ok: false, error: 'Off.', code: 'feature_off' }) });
  assert.equal((await c.me()).code, 'feature_off');
});

test('network failure is status 0, bad json is tolerated, 200 with ok:false is not ok', async () => {
  let c = createClient({ origin: 'https://a.example.com', token: 't', fetchImpl: async () => { throw new Error('offline'); } });
  assert.equal((await c.me()).status, 0);
  c = createClient({ origin: 'https://a.example.com', token: 't', fetchImpl: async () => ({ status: 502, headers: { get: () => null }, json: async () => { throw new Error('html'); } }) });
  assert.equal((await c.me()).data, null);
  c = createClient({ origin: 'https://a.example.com', token: 't', fetchImpl: reply(200, { ok: false, error: 'x' }) });
  assert.equal((await c.me()).ok, false);
});

test('response normalisers follow the contract', () => {
  assert.deepEqual(normalizeCandidates({ candidates: [{ place_id: 'p1', name: 'A', address: 'X', category: 'Cafe', saved: null }, { name: 'no id' }, { place_id: 'p2', name: 'B' }, { place_id: 'p3', name: 'C' }, { place_id: 'p4', name: 'D' }] }).map((c) => c.placeId), ['p1', 'p2', 'p3']);
  assert.deepEqual(normalizeCandidates(null), []);
  const l = normalizeLookup({ already_saved: true, suppressed: true, matches: [{ business_name: 'A', status: 'Pending', do_not_contact: true, saved_by: { user: 'r@a.com', name: 'Rahim' }, saved_on: '2026-12-03 09:41:00' }] });
  assert.equal(l.suppressed, true);
  assert.equal(l.duplicates[0].name, 'A');
  assert.equal(l.duplicates[0].doNotContact, true);
  assert.equal(l.duplicates[0].owner, 'Rahim');
  assert.equal(l.duplicates[0].lastActivity, '2026-12-03');
  assert.equal(normalizeLookup({ matches: [{ business_name: 'B', saved_by: null }] }).duplicates[0].owner, '');
  assert.deepEqual(normalizeLookup({}), { suppressed: false, duplicates: [] });
  assert.deepEqual(normalizeLists({ campaigns: [{ id: 'DISC-1', title: 'Spring' }, { title: 'no id' }], tags: ['t', 'u'] }), { lists: [{ value: 'DISC-1', label: 'Spring' }], tags: ['t', 'u'] });
  const cap = normalizeCapture({ result: 'duplicate', business_name: 'A', flagged: true });
  assert.deepEqual([cap.result, cap.name, cap.flagged], ['duplicate', 'A', true]);
  assert.equal(normalizeCapture({}).result, 'created');
});

test('server text is reduced to one short plain line', async () => {
  const long = 'x'.repeat(500);
  const c = createClient({ origin: 'https://a.example.com', token: 't', fetchImpl: reply(400, { ok: false, error: '  <b>hi</b>\n ' + long, code: 'bad_request' }) });
  const r = await c.me();
  assert.ok(r.message.length <= 200);
  assert.ok(!r.message.includes('\n'));
});

test('the consent wording note is read safely and is empty when the call failed', () => {
  assert.deepEqual(normalizeWording({ extension: ' Save only  public details. ', disclaimer: 'Not legal advice.' }), { text: 'Save only public details.', note: 'Not legal advice.' });
  assert.deepEqual(normalizeWording(null), { text: '', note: '' });
  assert.deepEqual(normalizeWording({ extension: { x: 1 } }), { text: '', note: '' });
});

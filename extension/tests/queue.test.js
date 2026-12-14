import test from 'node:test';
import assert from 'node:assert/strict';
import { MAX_ITEMS, MAX_AGE_MS, enqueue, pruneExpired, dueItems, deferAll, sanitize, removeKey, newKey } from '../src/queue.js';
import { classifyStatus, parseRetryAfter, backoffMs, waitAfterFailure } from '../src/retry.js';
import { flushQueue } from '../src/flush.js';

const item = (k) => ({ key: k, payload: { name: k } });

test('queue keeps at most 50, oldest dropped', () => {
  let q = [];
  let dropped = 0;
  for (let i = 0; i < 53; i++) {
    const r = enqueue(q, item('k' + i), 1000 + i);
    q = r.queue;
    dropped += r.dropped;
  }
  assert.equal(q.length, MAX_ITEMS);
  assert.equal(dropped, 3);
  assert.equal(q[0].key, 'k3');
});

test('same idempotency key is never queued twice', () => {
  let q = enqueue([], item('a'), 1).queue;
  q = enqueue(q, item('a'), 2).queue;
  assert.equal(q.length, 1);
});

test('items older than 24 hours are dropped', () => {
  const q = enqueue([], item('old'), 0).queue;
  const r = pruneExpired(q, MAX_AGE_MS + 1);
  assert.equal(r.queue.length, 0);
  assert.equal(r.expired, 1);
  assert.equal(pruneExpired(q, MAX_AGE_MS - 1).queue.length, 1);
});

test('due items and deferral', () => {
  let q = enqueue([], item('a'), 100).queue;
  assert.equal(dueItems(q, 100).length, 1);
  q = deferAll(q, 5000);
  assert.equal(dueItems(q, 4999).length, 0);
  assert.equal(dueItems(q, 5000).length, 1);
  assert.equal(removeKey(q, 'a').length, 0);
});

test('sanitize drops malformed stored items', () => {
  assert.deepEqual(sanitize('x'), []);
  assert.equal(sanitize([{ key: 'a' }, { key: 'b', createdAt: 1, nextAt: 1, attempts: 0, payload: {} }]).length, 1);
});

test('newKey is a uuid', () => {
  assert.match(newKey(), /^[0-9a-f-]{36}$/);
});

test('classify statuses', () => {
  const c = classifyStatus;
  assert.deepEqual([200, 201, 401, 403, 429, 0, 500, 502, 503, 409, 400, 404, 413].map((s) => c(s)), ['ok', 'ok', 'auth', 'feature_off', 'rate_limited', 'retry', 'retry', 'retry', 'retry', 'reject', 'reject', 'reject', 'reject']);
  assert.equal(c(403, 'quota_exceeded'), 'quota');
  assert.equal(c(403, 'not_entitled'), 'not_entitled');
  assert.equal(c(403, 'forbidden_scope'), 'scope');
  assert.equal(c(403, 'feature_off'), 'feature_off');
  assert.equal(c(429, 'token_revoked_burst'), 'auth');
  assert.equal(c(429, 'rate_limited'), 'rate_limited');
  assert.equal(c(409, 'idempotency_conflict'), 'reject');
});

test('retry-after parsing', () => {
  assert.equal(parseRetryAfter('30', 0), 30000);
  assert.equal(parseRetryAfter('0', 0), 1000);
  assert.equal(parseRetryAfter('999999', 0), 3600000);
  assert.equal(parseRetryAfter(new Date(90000).toUTCString(), 0), 90000);
  assert.equal(parseRetryAfter('soon', 0), null);
  assert.equal(parseRetryAfter(null, 0), null);
});

test('backoff doubles and is capped', () => {
  assert.deepEqual([1, 2, 3].map(backoffMs), [30000, 60000, 120000]);
  assert.equal(backoffMs(40), 3600000);
  assert.equal(waitAfterFailure(1, 45000), 45000);
  assert.equal(waitAfterFailure(2, null), 60000);
});

function harness(initial, responses) {
  const state = { queue: initial, sent: [] };
  let i = 0;
  return {
    state,
    deps: {
      load: async () => state.queue,
      save: async (q) => {
        state.queue = q;
      },
      now: () => 10000,
      send: async (payload, key) => {
        state.sent.push(key);
        const r = responses[Math.min(i++, responses.length - 1)];
        if (r === 'throw') throw new Error('network');
        return r;
      },
    },
  };
}

test('flush sends everything with the original keys and empties the queue', async () => {
  let q = [];
  for (const k of ['a', 'b']) q = enqueue(q, item(k), 1000).queue;
  const h = harness(q, [{ status: 200 }]);
  const r = await flushQueue(h.deps);
  assert.equal(r.sent, 2);
  assert.deepEqual(h.state.sent, ['a', 'b']);
  assert.equal(h.state.queue.length, 0);
});

test('flush stops at the first network error and keeps the rest', async () => {
  let q = [];
  for (const k of ['a', 'b']) q = enqueue(q, item(k), 1000).queue;
  const h = harness(q, ['throw']);
  const r = await flushQueue(h.deps);
  assert.equal(r.status, 'offline');
  assert.equal(h.state.sent.length, 1);
  assert.equal(h.state.queue.length, 2);
  assert.equal(h.state.queue[0].attempts, 1);
  assert.equal(h.state.queue[0].nextAt, 10000 + 30000);
});

test('429 defers the whole queue by Retry-After', async () => {
  let q = [];
  for (const k of ['a', 'b']) q = enqueue(q, item(k), 1000).queue;
  const h = harness(q, [{ status: 429, retryAfterMs: 120000 }]);
  const r = await flushQueue(h.deps);
  assert.equal(r.status, 'rate_limited');
  assert.ok(h.state.queue.every((i) => i.nextAt === 130000));
});

test('rejected items are dropped, 401 and 403 stop and keep the queue', async () => {
  let q = [];
  for (const k of ['a', 'b']) q = enqueue(q, item(k), 1000).queue;
  let h = harness(q, [{ status: 422 }, { status: 200 }]);
  let r = await flushQueue(h.deps);
  assert.equal(r.rejected, 1);
  assert.equal(r.sent, 1);
  h = harness(q, [{ status: 401 }]);
  r = await flushQueue(h.deps);
  assert.equal(r.status, 'auth');
  assert.equal(h.state.queue.length, 2);
  h = harness(q, [{ status: 403 }]);
  assert.equal((await flushQueue(h.deps)).status, 'feature_off');
  h = harness(q, [{ status: 403, code: 'quota_exceeded' }]);
  assert.equal((await flushQueue(h.deps)).status, 'quota');
  assert.equal(h.state.queue.length, 2);
  h = harness(q, [{ status: 429, code: 'token_revoked_burst' }]);
  assert.equal((await flushQueue(h.deps)).status, 'auth');
});

test('flush skips items not yet due and drops expired ones', async () => {
  let q = enqueue([], item('a'), 1000).queue;
  q = deferAll(q, 1e12);
  q = q.concat([{ key: 'old', createdAt: 0, nextAt: 0, attempts: 0, payload: {} }]);
  const h = harness(q, [{ status: 200 }]);
  const r = await flushQueue({ ...h.deps, now: () => MAX_AGE_MS + 5 });
  assert.equal(h.state.sent.length, 0);
  assert.ok(r.expired >= 1);
});

test('Send now (force) tries items that are still waiting out a back-off; a normal flush does not', async () => {
  let q = enqueue([], item('a'), 1000).queue;
  q = q.map((i) => ({ ...i, nextAt: 10000 + 30000, attempts: 1 }));
  let h = harness(q, [{ status: 200 }]);
  assert.equal((await flushQueue(h.deps)).sent, 0);
  h = harness(q, [{ status: 200 }]);
  const r = await flushQueue({ ...h.deps, force: true });
  assert.equal(r.sent, 1);
  assert.equal(h.state.queue.length, 0);
  h = harness(q, ['throw', { status: 200 }]);
  const stopped = await flushQueue({ ...h.deps, force: true });
  assert.equal(stopped.status, 'offline');
  assert.equal(h.state.queue.length, 1);
});

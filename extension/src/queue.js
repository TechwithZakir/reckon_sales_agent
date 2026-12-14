// The offline queue as plain data. Pure: callers load and save it.
// An item is {key, createdAt, attempts, nextAt, payload}. The payload is the capture body
// (reference plus what the user typed). Page content is never stored.
export const MAX_ITEMS = 50;
export const MAX_AGE_MS = 24 * 60 * 60 * 1000;

export function newKey(cryptoImpl = globalThis.crypto) {
  if (cryptoImpl && typeof cryptoImpl.randomUUID === 'function') return cryptoImpl.randomUUID();
  throw new Error('crypto.randomUUID is not available');
}

export function pruneExpired(queue, now) {
  const kept = queue.filter((i) => now - i.createdAt < MAX_AGE_MS);
  return { queue: kept, expired: queue.length - kept.length };
}

/** Adds an item. Oldest items are dropped when over the limit. Same key is never added twice. */
export function enqueue(queue, item, now) {
  const base = pruneExpired(queue, now);
  if (base.queue.some((i) => i.key === item.key)) return { queue: base.queue, dropped: base.expired };
  const next = base.queue.concat([{ key: item.key, createdAt: now, attempts: 0, nextAt: now, payload: item.payload }]);
  const over = Math.max(0, next.length - MAX_ITEMS);
  return { queue: next.slice(over), dropped: base.expired + over };
}

export function dueItems(queue, now) {
  return queue.filter((i) => i.nextAt <= now);
}

export function removeKey(queue, key) {
  return queue.filter((i) => i.key !== key);
}

export function updateItem(queue, key, patch) {
  return queue.map((i) => (i.key === key ? { ...i, ...patch } : i));
}

/** Delays every item (used when the server says 429 for the whole token). */
export function deferAll(queue, nextAt) {
  return queue.map((i) => ({ ...i, nextAt: Math.max(i.nextAt, nextAt) }));
}

/** Drops stored items that are not shaped like ours (for example after a bad edit of storage). */
export function sanitize(raw) {
  if (!Array.isArray(raw)) return [];
  return raw.filter(
    (i) =>
      i &&
      typeof i.key === 'string' &&
      Number.isFinite(i.createdAt) &&
      Number.isFinite(i.nextAt) &&
      Number.isFinite(i.attempts) &&
      i.payload &&
      typeof i.payload === 'object',
  );
}

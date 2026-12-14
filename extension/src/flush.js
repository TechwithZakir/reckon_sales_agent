// Sends queued captures. All outside effects are injected, so this is testable without a browser.
import { classifyStatus, waitAfterFailure, BLOCKING_KINDS } from './retry.js';
import { pruneExpired, dueItems, removeKey, updateItem, deferAll, sanitize } from './queue.js';

/**
 * deps: {load(): Promise<array>, save(array): Promise<void>, send(payload, key): Promise<{status, retryAfterMs}>, now(): number, force?: boolean}
 * force (the person pressed "Send now"): items still waiting out a back-off are tried now too. It still stops at the first failure.
 * Returns {status: 'done'|'rate_limited'|'offline'|a blocking kind (auth, feature_off, quota, not_entitled, scope), sent, rejected, expired, remaining}.
 * Items are removed only after the server answered ok (a repeat is safe anyway because of the idempotency key).
 */
export async function flushQueue(deps) {
  let queue = sanitize(await deps.load());
  const now = deps.now();
  const pruned = pruneExpired(queue, now);
  queue = pruned.queue;
  const summary = { status: 'done', sent: 0, rejected: 0, expired: pruned.expired, remaining: 0 };

  for (const item of deps.force ? queue.slice() : dueItems(queue, now)) {
    let res;
    try {
      res = await deps.send(item.payload, item.key);
    } catch (e) {
      res = { status: 0, retryAfterMs: null };
    }
    const kind = classifyStatus(res.status, res.code);
    if (kind === 'ok') {
      queue = removeKey(queue, item.key);
      summary.sent += 1;
    } else if (kind === 'reject') {
      queue = removeKey(queue, item.key);
      summary.rejected += 1;
    } else if (kind === 'rate_limited') {
      const wait = waitAfterFailure(item.attempts + 1, res.retryAfterMs);
      queue = deferAll(updateItem(queue, item.key, { attempts: item.attempts + 1 }), now + wait);
      summary.status = 'rate_limited';
      break;
    } else if (BLOCKING_KINDS.includes(kind)) {
      summary.status = kind;
      break;
    } else {
      const attempts = item.attempts + 1;
      queue = updateItem(queue, item.key, { attempts, nextAt: now + waitAfterFailure(attempts, res.retryAfterMs) });
      summary.status = 'offline';
      break;
    }
  }
  summary.remaining = queue.length;
  await deps.save(queue);
  return summary;
}

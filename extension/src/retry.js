// Retry rules. Pure.
const MIN_WAIT_MS = 1000;
const MAX_WAIT_MS = 60 * 60 * 1000;

/**
 * Result classes: ok, retry (try later), rate_limited (wait Retry-After), auth (token bad: 401 or a burst revoke),
 * feature_off, quota, not_entitled, scope (all 403, told apart by the server's `code`), reject (do not retry).
 * Contract: docs/lead-agent/leadcapture-api.md section 1.
 */
export function classifyStatus(status, code) {
  if (status >= 200 && status < 300) return 'ok';
  if (status === 401) return 'auth';
  if (status === 429) return code === 'token_revoked_burst' ? 'auth' : 'rate_limited';
  if (status === 403) {
    if (code === 'quota_exceeded') return 'quota';
    if (code === 'not_entitled') return 'not_entitled';
    if (code === 'forbidden_scope') return 'scope';
    return 'feature_off';
  }
  if (status === 0 || status === 408 || status === 425 || status >= 500) return 'retry';
  return 'reject';
}

/** Kinds that stop everything and need the person to act (the queue is kept, except for auth). */
export const BLOCKING_KINDS = ['auth', 'feature_off', 'quota', 'not_entitled', 'scope'];

/** Retry-After as seconds or an HTTP date. Returns milliseconds, clamped to 1 second .. 1 hour; null when absent or unreadable. */
export function parseRetryAfter(value, now = Date.now()) {
  if (value === null || value === undefined || value === '') return null;
  const text = String(value).trim();
  let ms;
  if (/^\d+$/.test(text)) ms = parseInt(text, 10) * 1000;
  else {
    const t = Date.parse(text);
    if (Number.isNaN(t)) return null;
    ms = t - now;
  }
  return Math.min(MAX_WAIT_MS, Math.max(MIN_WAIT_MS, ms));
}

/** Wait before attempt number `attempts` (1 = first retry): 30 s, 1 min, 2 min ... up to 1 hour. */
export function backoffMs(attempts) {
  const n = Math.max(1, Math.floor(attempts || 1));
  return Math.min(MAX_WAIT_MS, 30000 * 2 ** (n - 1));
}

/** How long to wait after a failed send. A server Retry-After wins when present. */
export function waitAfterFailure(attempts, retryAfterMs) {
  if (retryAfterMs !== null && retryAfterMs !== undefined) return Math.max(retryAfterMs, MIN_WAIT_MS);
  return backoffMs(attempts);
}

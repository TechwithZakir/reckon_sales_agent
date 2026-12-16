// Calls to the user's own Reckon site. Cookies are never sent (credentials: omit), redirects are refused.
import { apiUrl } from './urls.js';
import { parseRetryAfter } from './retry.js';

const TIMEOUT_MS = 15000;
export const TOKEN_RE = /^rsl_[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{16,}$/;

function safeText(v) {
  return typeof v === 'string' ? v.replace(/\s+/g, ' ').trim().slice(0, 200) : '';
}

export function createClient({ origin, token, fetchImpl, now = Date.now }) {
  const doFetch = fetchImpl || ((...a) => fetch(...a));

  async function call(fn, { method = 'GET', params, body, idempotencyKey } = {}) {
    let url = apiUrl(origin, fn);
    if (params) {
      const q = new URLSearchParams();
      for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') q.set(k, String(v));
      const qs = q.toString();
      if (qs) url += '?' + qs;
    }
    const headers = { 'X-Reckon-Token': token, Accept: 'application/json' };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey;
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), TIMEOUT_MS);
    try {
      const res = await doFetch(url, {
        method,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
        credentials: 'omit',
        cache: 'no-store',
        redirect: 'error',
        referrerPolicy: 'no-referrer',
        signal: ctl.signal,
      });
      let answer = null;
      try {
        answer = await res.json();
      } catch (e) {
        answer = null;
      }
      // Answers are {ok, data} or {ok:false, error, code, retry_after}. Frappe may wrap them in {message: ...}.
      let env = answer;
      if (env && typeof env === 'object' && env.message && typeof env.message === 'object' && 'ok' in env.message) env = env.message;
      const isObj = env && typeof env === 'object' && !Array.isArray(env);
      const okStatus = res.status >= 200 && res.status < 300;
      const headerWait = parseRetryAfter(res.headers && res.headers.get && res.headers.get('Retry-After'), now());
      const bodyWait = isObj && Number.isFinite(env.retry_after) ? parseRetryAfter(String(Math.floor(env.retry_after)), now()) : null;
      return {
        status: res.status,
        ok: okStatus && !(isObj && env.ok === false),
        data: isObj && 'data' in env ? env.data : isObj ? env : null,
        code: isObj && typeof env.code === 'string' ? env.code.slice(0, 60) : '',
        retryAfterMs: headerWait !== null ? headerWait : bodyWait,
        message: safeText(isObj && env.error),
      };
    } catch (e) {
      return { status: 0, ok: false, data: null, code: '', retryAfterMs: null, message: '' };
    } finally {
      clearTimeout(timer);
    }
  }

  return {
    me: () => call('me'),
    lookup: (params) => call('lookup', { params }),
    resolve: (body) => call('resolve', { method: 'POST', body }),
    capture: (body, key) => call('capture', { method: 'POST', body, idempotencyKey: key }),
    lists: () => call('lists'),
    consentWording: () => call('consent_wording'),
  };
}

/** `resolve` answer to at most 3 candidates {placeId, name, address, category}. */
export function normalizeCandidates(data) {
  const raw = data && data.candidates;
  if (!Array.isArray(raw)) return [];
  return raw
    .map((c) => ({
      placeId: safeText(c && c.place_id).slice(0, 300),
      name: safeText(c && c.name),
      address: safeText(c && c.address),
      category: safeText(c && c.category),
      saved: !!(c && c.saved),
    }))
    .filter((c) => c.placeId && c.name)
    .slice(0, 3);
}

/** `lookup` answer to {duplicates, suppressed}. */
export function normalizeLookup(data) {
  const raw = data && data.matches;
  const list = Array.isArray(raw) ? raw : [];
  return {
    suppressed: !!(data && data.suppressed),
    duplicates: list.slice(0, 5).map((d) => ({
      name: safeText(d && d.business_name),
      status: safeText(d && d.status),
      owner: safeText(d && d.saved_by && typeof d.saved_by === 'object' ? d.saved_by.name || d.saved_by.user : ''),
      lastActivity: safeText(d && d.saved_on).slice(0, 10),
      doNotContact: !!(d && d.do_not_contact),
    })),
  };
}

/** `lists` answer to {lists: [{value, label}], tags: [string]}. `value` is sent as discovery_campaign. */
export function normalizeLists(data) {
  const rawLists = (data && data.campaigns) || [];
  const lists = (Array.isArray(rawLists) ? rawLists : [])
    .slice(0, 50)
    .map((l) => ({ value: safeText(l && l.id).slice(0, 140), label: safeText(l && (l.title || l.id)) }))
    .filter((l) => l.value);
  const rawTags = (data && data.tags) || [];
  const tags = (Array.isArray(rawTags) ? rawTags : []).slice(0, 50).map((x) => safeText(x)).filter(Boolean);
  return { lists, tags };
}

/** `consent_wording` answer to {text, note}: the note is shown near Save; empty when the call failed. */
export function normalizeWording(data) {
  return { text: safeText(data && data.extension), note: safeText(data && data.disclaimer) };
}

/** `capture` answer to {result, name, flagged, replayed}. */
export function normalizeCapture(data) {
  return {
    result: data && data.result === 'duplicate' ? 'duplicate' : 'created',
    name: safeText(data && data.business_name),
    flagged: !!(data && data.flagged),
    replayed: !!(data && data.replayed),
  };
}

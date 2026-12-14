// Local mock of the Save to Reckon capture API (docs/lead-agent/leadcapture-api.md) plus a static server for QA.
// Dev only: never shipped (see STORE.md). No dependencies. Run: node extension/dev/mock_server.mjs [port]
//
//   /ext/...            the extension folder; /ext/popup/popup.html gets the chrome.* shim injected and the manifest CSP header
//   /pages/...          a fake "Maps-like" page and a page with JSON-LD
//   /api/method/reckon_sales_agent.api_v1_leadcapture.<fn>   the API (me, lookup, resolve, capture, lists)
//   /__mock/state       GET state and request log; POST {mode, fail:{fn:mode}, places, reset}
//
// Failure modes (global `mode` or per function in `fail`): ok, down (connection reset), lost (the server DOES the work, then
// resets the connection: the answer is lost), 401, feature_off, 429, 500, quota.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const EXT = path.resolve(HERE, '..');
const PORT = Number(process.argv[2] || 8765);
const MODULE = 'reckon_sales_agent.api_v1_leadcapture';
export const GOOD_TOKEN = 'rsl_0123456789abcdef.' + 'A'.repeat(43);

const manifest = JSON.parse(fs.readFileSync(path.join(EXT, 'manifest.json'), 'utf8'));
// The real extension-page CSP, with connect-src narrowed to this server (the harness is http://localhost, the real one is https:).
// Plus frame-src 'self' for the shim's hidden iframe that stands in for chrome.scripting.executeScript. Nothing else differs.
const CSP = manifest.content_security_policy.extension_pages.replace('connect-src https:', "connect-src 'self'") + "; frame-src 'self'";

function seed() {
  return {
    mode: 'ok',
    fail: {},
    places: true,
    n: 231,
    prospects: [
      { prospect: 'PROS-00231', business_name: 'Dhaka Fresh Foods', city: 'Dhaka', place_id: 'ChIJfake0001', domain: 'dhakafresh.example', phone: '+8801711000000', status: 'Pending', do_not_contact: false, saved_by: { user: 'rahim@acme.example', name: 'Rahim Uddin' }, saved_on: '2026-12-03 09:41:00', via: 'extension' },
      { prospect: 'PROS-00100', business_name: 'Blocked Traders', city: 'Dhaka', place_id: '', domain: 'blocked.example', phone: '+8801700000000', status: 'Pending', do_not_contact: true, saved_by: null, saved_on: '2026-11-01 10:00:00', via: 'import' },
    ],
    receipts: new Map(), // idempotency key -> {hash, response}
    log: [],
  };
}
let S = seed();

const send = (res, status, obj, headers = {}) => {
  res.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store', ...headers });
  res.end(JSON.stringify(obj));
};
const fail = (res, status, code, error, extra = {}, headers = {}) => send(res, status, { ok: false, error, code, ...extra }, headers);
const matchObj = (p, on) => ({ prospect: p.prospect, business_name: p.business_name, city: p.city, matched_on: on, status: p.status, do_not_contact: p.do_not_contact, saved_by: p.saved_by, saved_on: p.saved_on, via: p.via });

function findMatches({ place_id, domain, phone, name, city }) {
  const out = [];
  for (const p of S.prospects) {
    const on = [];
    if (place_id && p.place_id === place_id) on.push('place_id');
    if (domain && p.domain === domain.replace(/^www\./, '')) on.push('domain');
    if (phone && p.phone && p.phone.replace(/\D/g, '') === phone.replace(/\D/g, '')) on.push('phone');
    if (name && city && p.business_name.toLowerCase() === name.toLowerCase() && p.city.toLowerCase() === city.toLowerCase()) on.push('name_city');
    if (on.length) out.push(matchObj(p, on));
  }
  return out;
}
const suppressedFor = ({ domain, phone }) => S.prospects.some((p) => p.do_not_contact && ((domain && p.domain === domain) || (phone && p.phone.replace(/\D/g, '') === phone.replace(/\D/g, ''))));

async function body(req) {
  const chunks = [];
  let size = 0;
  for await (const c of req) {
    size += c.length;
    if (size > 32768) throw Object.assign(new Error('too large'), { tooLarge: true });
    chunks.push(c);
  }
  return Buffer.concat(chunks).toString('utf8');
}

async function api(req, res, fn, url) {
  const entry = { t: new Date().toISOString(), method: req.method, fn, auth: !!req.headers.authorization, cookie: !!req.headers.cookie, idem: req.headers['idempotency-key'] || '', query: Object.fromEntries(url.searchParams), status: 0, replayed: null };
  S.log.push(entry);
  const mode = S.fail[fn] || S.mode;
  if (mode === 'down') return req.socket.destroy();
  const expected = { me: 'GET', lookup: 'GET', lists: 'GET', resolve: 'POST', capture: 'POST' }[fn];
  if (!expected) { entry.status = 404; return fail(res, 404, 'not_found', 'Unknown function.'); }
  if (req.method !== expected) { entry.status = 405; return fail(res, 405, 'bad_method', 'Wrong method.'); }
  const auth = req.headers.authorization || '';
  if (auth !== 'Bearer ' + GOOD_TOKEN || mode === '401') { entry.status = 401; return fail(res, 401, 'invalid_token', 'Please connect again.'); }
  if (mode === 'feature_off') { entry.status = 403; return fail(res, 403, 'feature_off', 'Save to Reckon is not switched on for your company.'); }
  if (mode === 'quota') { entry.status = 403; return fail(res, 403, 'quota_exceeded', 'Your monthly quota is used up.'); }
  if (mode === '429') { entry.status = 429; return fail(res, 429, 'rate_limited', 'Too many requests. Please wait.', { retry_after: 120 }, { 'Retry-After': '120' }); }
  if (mode === '500') { entry.status = 500; return fail(res, 500, 'server_error', 'Something went wrong.'); }

  let json = {};
  if (req.method === 'POST') {
    let raw = '';
    try { raw = await body(req); } catch (e) { entry.status = 413; return fail(res, 413, 'too_large', 'Too large.'); }
    try { json = raw ? JSON.parse(raw) : {}; } catch (e) { entry.status = 400; return fail(res, 400, 'bad_request', 'Bad JSON.'); }
    entry.body = json;
    entry.raw = raw;
  }
  const ok = (data) => { entry.status = 200; send(res, 200, { ok: true, data }); };

  if (fn === 'me') return ok({ api_version: 1, company: 'Acme Ltd', user: 'rahim@acme.example', full_name: 'Rahim Uddin', label: 'QA laptop', scopes: ['capture:write', 'lookup:read'], expires_on: '2027-03-14 10:02:11', days_left: 89, places_lookup: S.places, limits: {}, remaining: {}, quota: { used: 112, limit: 1000 } });
  if (fn === 'lists') return ok({ tags: ['dhanmondi', 'grocer', 'bakery'], campaigns: [{ id: 'DISC-0004', title: 'Dhaka grocers' }, { id: 'DISC-0005', title: 'Sylhet bakers' }] });
  if (fn === 'lookup') {
    const q = Object.fromEntries(url.searchParams);
    if (!Object.keys(q).length) { entry.status = 400; return fail(res, 400, 'bad_request', 'Give at least one thing to look up.'); }
    const domain = (q.domain || '').toLowerCase();
    const matches = findMatches({ place_id: q.place_id, domain, phone: q.phone, name: q.name, city: q.city }).slice(0, 10);
    return ok({ already_saved: matches.length > 0, suppressed: suppressedFor({ domain, phone: q.phone }), matches });
  }
  if (fn === 'resolve') {
    if (!S.places) { entry.status = 409; return fail(res, 409, 'no_places_key', 'Your company has not saved a Places key.'); }
    const name = String(json.name || String(json.page_title || '').replace(/\s*-\s*Google Maps$/, '') || '').trim();
    if (!name) { entry.status = 400; return fail(res, 400, 'bad_request', 'No business name.'); }
    const cands = [
      { place_id: 'ChIJfake0001', name: 'Dhaka Fresh Foods', address: 'House 4, Road 2, Dhanmondi, Dhaka', category: 'Grocery store', lat: 23.7801, lng: 90.4102 },
      { place_id: 'ChIJfake0002', name: 'Dhaka Fresh Bakery', address: 'Road 9, Gulshan, Dhaka', category: 'Bakery', lat: 23.79, lng: 90.41 },
      { place_id: 'ChIJfake0003', name: '<b>Fresh</b> Corner & Co', address: 'Mirpur 10, Dhaka', category: 'Cafe', lat: 23.8, lng: 90.37 },
    ].map((c) => { const m = findMatches({ place_id: c.place_id })[0]; return { ...c, saved: m || null }; });
    return ok({ reference: { name, lat: json.lat ?? null, lng: json.lng ?? null, region: json.region || 'BD' }, candidates: cands });
  }
  if (fn === 'capture') {
    const key = req.headers['idempotency-key'] || '';
    if (!/^[A-Za-z0-9_-]{8,80}$/.test(key)) { entry.status = 400; return fail(res, 400, 'bad_request', 'Bad Idempotency-Key.'); }
    if (!json.business_name || typeof json.business_name !== 'string') { entry.status = 400; return fail(res, 400, 'bad_request', 'A business name is required.'); }
    const hash = crypto.createHash('sha256').update(JSON.stringify(json)).digest('hex');
    const prev = S.receipts.get(key);
    if (prev) {
      if (prev.hash !== hash) { entry.status = 409; return fail(res, 409, 'idempotency_conflict', 'Same key, different body.'); }
      entry.replayed = true;
      if (mode === 'lost') return req.socket.destroy();
      return ok({ ...prev.response, replayed: true });
    }
    const domain = String(json.website || '').replace(/^https?:\/\//, '').replace(/^www\./, '').split('/')[0].toLowerCase();
    const dups = findMatches({ place_id: json.place_id, domain, phone: json.phone, name: json.business_name, city: json.city });
    let response;
    if (dups.length) {
      response = { result: 'duplicate', prospect: dups[0].prospect, business_name: json.business_name, review_status: 'Pending', capture_method: json.place_id ? 'reference' : 'manual', flagged: false, flags: [], duplicate_of: dups[0], message: 'Already saved.', replayed: false, quota: { used: 112, limit: 1000 } };
    } else {
      S.n += 1;
      const id = 'PROS-' + String(S.n).padStart(5, '0');
      const flagged = suppressedFor({ domain, phone: json.phone });
      S.prospects.push({ prospect: id, business_name: json.business_name, city: json.city || '', place_id: json.place_id || '', domain, phone: json.phone || '', status: 'Pending', do_not_contact: flagged, saved_by: { user: 'rahim@acme.example', name: 'Rahim Uddin' }, saved_on: new Date().toISOString().slice(0, 19).replace('T', ' '), via: 'extension', _body: json });
      response = { result: 'created', prospect: id, business_name: json.business_name, review_status: 'Pending', capture_method: json.place_id ? 'reference' : 'manual', flagged, flags: flagged ? ['do_not_contact'] : [], duplicate_of: null, message: 'Saved. It waits in your review list.', replayed: false, quota: { used: 113, limit: 1000 } };
    }
    S.receipts.set(key, { hash, response });
    if (mode === 'lost') return req.socket.destroy();
    return ok(response);
  }
}

const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.png': 'image/png' };

function serveFile(res, file, extra = {}) {
  fs.readFile(file, (err, buf) => {
    if (err) { res.writeHead(404); return res.end('not found'); }
    res.writeHead(200, { 'Content-Type': TYPES[path.extname(file)] || 'application/octet-stream', 'Cache-Control': 'no-store', ...extra });
    res.end(buf);
  });
}
const inside = (root, rel) => { const f = path.resolve(root, '.' + path.sep + rel); return f.startsWith(root + path.sep) ? f : null; };

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://localhost');
  const p = decodeURIComponent(url.pathname);
  try {
    if (p.startsWith('/api/method/' + MODULE + '.')) return await api(req, res, p.slice(('/api/method/' + MODULE + '.').length), url);
    if (p === '/__mock/state') {
      if (req.method === 'POST') {
        const j = JSON.parse((await body(req)) || '{}');
        if (j.reset) S = seed();
        for (const k of ['mode', 'fail', 'places']) if (k in j) S[k] = j[k];
        if (j.clearLog) S.log = [];
      }
      return send(res, 200, { mode: S.mode, fail: S.fail, places: S.places, prospects: S.prospects.map((x) => x.prospect), receipts: [...S.receipts.keys()], log: S.log });
    }
    if (p === '/' || p === '/index.html') {
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Set-Cookie': 'sid=SESSION-COOKIE-MUST-NOT-LEAK; Path=/' });
      return res.end('<!doctype html><meta charset=utf-8><title>QA</title><body><p>Mock server up.</p>');
    }
    if (p.startsWith('/pages/')) { const f = inside(path.join(HERE, 'pages'), p.slice(7)); return f ? serveFile(res, f) : (res.writeHead(404), res.end()); }
    if (p === '/dev/shim.js') return serveFile(res, path.join(HERE, 'shim.js'));
    if (p.startsWith('/ext/')) {
      const f = inside(EXT, p.slice(5));
      if (!f) { res.writeHead(404); return res.end(); }
      if (p === '/ext/popup/popup.html') {
        let html = fs.readFileSync(f, 'utf8');
        html = html.replace('<script src="popup.js" type="module"></script>', '<script src="/dev/shim.js"></script>\n  <script src="popup.js" type="module"></script>');
        res.writeHead(200, { 'Content-Type': TYPES['.html'], 'Cache-Control': 'no-store', 'Content-Security-Policy': CSP });
        return res.end(html);
      }
      return serveFile(res, f);
    }
    res.writeHead(404); res.end('not found');
  } catch (e) {
    res.writeHead(500); res.end('mock error ' + e.message);
  }
});
server.listen(PORT, '127.0.0.1', () => console.log(`mock server on http://localhost:${PORT}`));

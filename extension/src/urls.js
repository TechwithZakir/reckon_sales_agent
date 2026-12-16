// Pure URL helpers. No browser APIs here, so they run under node's test runner.

const MAX_URL = 2000;
const MAPS_KEEP_PARAMS = ['q', 'query', 'query_place_id', 'cid', 'ftid', 'll'];

export function parseHttpUrl(value) {
  if (typeof value !== 'string' || !value.trim()) return null;
  let u;
  try {
    u = new URL(value.trim());
  } catch (e) {
    return null;
  }
  if (u.protocol !== 'https:' && u.protocol !== 'http:') return null;
  return u;
}

/** True for the Google Maps web product (where the page itself is never read). */
export function isGoogleMapsUrl(value) {
  const u = parseHttpUrl(value);
  if (!u) return false;
  const host = u.hostname.toLowerCase();
  if (host === 'maps.app.goo.gl') return true;
  if (host === 'goo.gl' && u.pathname.toLowerCase().startsWith('/maps')) return true;
  if (/^maps\.google\.(com|co\.[a-z]{2}|com\.[a-z]{2}|[a-z]{2})$/.test(host)) return true;
  if (/^(www\.)?google\.(com|co\.[a-z]{2}|com\.[a-z]{2}|[a-z]{2})$/.test(host) && u.pathname.toLowerCase().startsWith('/maps')) return true;
  return false;
}

/** True for any Google host. The page reader refuses to run on these. */
export function isGoogleHost(hostname) {
  const host = String(hostname || '').toLowerCase();
  return /(^|\.)google\.(com|co\.[a-z]{2}|com\.[a-z]{2}|[a-z]{2})$/.test(host) || /(^|\.)goo\.gl$/.test(host) || /(^|\.)g\.co$/.test(host) || /(^|\.)googleusercontent\.com$/.test(host);
}

export function cleanTitle(title) {
  let t = String(title || '').replace(/\s+/g, ' ').trim();
  t = t.replace(/\s*[-–—]\s*Google Maps\s*$/i, '').replace(/^Google Maps$/i, '').trim();
  return t.slice(0, 300);
}

function inRange(n, lo, hi) {
  return Number.isFinite(n) && n >= lo && n <= hi;
}

/** Finds map coordinates in a Maps address ("@lat,lng,zoom" or "!3dLAT!4dLNG"). */
export function coordsFromMapsUrl(value) {
  const u = parseHttpUrl(value);
  if (!u) return null;
  const path = (() => {
    try {
      return decodeURIComponent(u.pathname);
    } catch (e) {
      return u.pathname;
    }
  })();
  let m = path.match(/!3d(-?\d{1,3}(?:\.\d+)?)!4d(-?\d{1,3}(?:\.\d+)?)/);
  if (!m) m = path.match(/@(-?\d{1,3}(?:\.\d+)?),(-?\d{1,3}(?:\.\d+)?)/);
  if (!m) return null;
  const lat = parseFloat(m[1]);
  const lng = parseFloat(m[2]);
  if (!inRange(lat, -90, 90) || !inRange(lng, -180, 180)) return null;
  return { lat, lng };
}

export function placeNameFromMapsUrl(value) {
  const u = parseHttpUrl(value);
  if (!u) return '';
  const m = u.pathname.match(/\/maps\/place\/([^/]+)/i);
  if (!m) return '';
  try {
    return decodeURIComponent(m[1].replace(/\+/g, ' ')).replace(/\s+/g, ' ').trim().slice(0, 200);
  } catch (e) {
    return '';
  }
}

/** The address we may send for a Maps page: path plus a few reference parameters, no tracking, no hash. */
export function mapsReferenceUrl(value) {
  const u = parseHttpUrl(value);
  if (!u) return '';
  const out = new URL(u.origin + u.pathname);
  for (const key of MAPS_KEEP_PARAMS) {
    const v = u.searchParams.get(key);
    if (v) out.searchParams.set(key, v.slice(0, 300));
  }
  return out.toString().slice(0, MAX_URL);
}

/** Address of an ordinary page with query and hash removed (they often carry tracking or personal data). */
export function plainSourceUrl(value) {
  const u = parseHttpUrl(value);
  if (!u) return '';
  return (u.origin + u.pathname).slice(0, MAX_URL);
}

/**
 * What the extension knows about the tab, from its address and title only.
 * Returns the reference we may send to the server's `resolve` call.
 */
export function describeTab(url, title) {
  const u = parseHttpUrl(url);
  if (!u) return { supported: false, isMaps: false };
  if (isGoogleMapsUrl(url)) {
    const coords = coordsFromMapsUrl(url);
    return {
      supported: true,
      isMaps: true,
      pageUrl: mapsReferenceUrl(url),
      pageTitle: cleanTitle(title),
      nameHint: placeNameFromMapsUrl(url) || cleanTitle(title),
      lat: coords ? coords.lat : null,
      lng: coords ? coords.lng : null,
    };
  }
  return {
    supported: true,
    isMaps: false,
    pageUrl: plainSourceUrl(url),
    pageTitle: String(title || '').replace(/\s+/g, ' ').trim().slice(0, 300),
    host: u.hostname.toLowerCase(),
    origin: u.origin,
  };
}

export function domainOf(value) {
  const u = parseHttpUrl(value) || parseHttpUrl('https://' + String(value || '').trim());
  if (!u || !u.hostname.includes('.')) return '';
  return u.hostname.toLowerCase().replace(/^www\./, '');
}

/** Site address typed at setup. Only a plain https origin is accepted. */
export function normalizeSiteAddress(input) {
  const raw = String(input || '').trim();
  if (!raw) return { ok: false, reason: 'empty' };
  const withScheme = /^[a-z][a-z0-9+.-]*:\/\//i.test(raw) ? raw : 'https://' + raw;
  let u;
  try {
    u = new URL(withScheme);
  } catch (e) {
    return { ok: false, reason: 'invalid' };
  }
  if (u.protocol !== 'https:') return { ok: false, reason: 'insecure' };
  if (u.username || u.password) return { ok: false, reason: 'invalid' };
  if (!u.hostname.includes('.')) return { ok: false, reason: 'invalid' };
  if (/^\d{1,3}(\.\d{1,3}){3}$/.test(u.hostname)) return { ok: false, reason: 'invalid' };
  return { ok: true, origin: u.origin };
}

export const API_MODULE = 'reckon_sales_agent.api_v1_leadcapture';
export const API_FUNCTIONS = ['me', 'lookup', 'resolve', 'capture', 'lists', 'consent_wording'];

export function apiUrl(origin, fn) {
  if (!API_FUNCTIONS.includes(fn)) throw new Error('unknown api function');
  return `${origin}/api/method/${API_MODULE}.${fn}`;
}

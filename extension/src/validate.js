// Validation and payload building for a capture. Pure.
import { parseHttpUrl, domainOf } from './urls.js';

// Limits follow docs/lead-agent/leadcapture-api.md section 6.
export const LIMITS = { name: 140, address: 140, city: 140, note: 1000, tag: 40, tags: 10, list: 140, email: 140, phone: 30, website: 1000, url: 1000 };

const EMAIL_RE = /^[^\s@<>"',;]+@[^\s@<>"',;]+\.[^\s@<>"',;]{2,}$/;

function str(v) {
  return typeof v === 'string' ? v.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, '').trim() : '';
}

export function normalizeTags(input) {
  const seen = new Set();
  const out = [];
  for (const raw of Array.isArray(input) ? input : []) {
    const tag = str(raw).replace(/\s+/g, ' ').slice(0, LIMITS.tag);
    const k = tag.toLowerCase();
    if (!tag || seen.has(k)) continue;
    seen.add(k);
    out.push(tag);
    if (out.length >= LIMITS.tags) break;
  }
  return out;
}

export function normalizePhone(value) {
  const v = str(value).replace(/^tel:/i, '').split(/[?;]/)[0];
  return v.replace(/[^\d+()\-.\s]/g, '').replace(/\s+/g, ' ').trim();
}

export function normalizeWebsite(value) {
  const v = str(value);
  if (!v) return '';
  const u = parseHttpUrl(v) || parseHttpUrl('https://' + v);
  if (!u || !u.hostname.includes('.')) return null;
  return u.origin + (u.pathname === '/' ? '' : u.pathname);
}

/**
 * draft: what the user sees in the form. Returns {ok, errors, value}.
 * errors maps a field to a message key, never to server text.
 */
export function validateDraft(draft) {
  const errors = {};
  const d = draft || {};
  const name = str(d.name).replace(/\s+/g, ' ');
  if (!name) errors.name = 'errNameRequired';
  else if (name.length > LIMITS.name) errors.name = 'errTooLong';

  const address = str(d.address);
  if (address.length > LIMITS.address) errors.address = 'errTooLong';

  const email = str(d.email).replace(/^mailto:/i, '').split('?')[0].toLowerCase();
  if (email && (email.length > LIMITS.email || !EMAIL_RE.test(email))) errors.email = 'errEmail';

  const city = str(d.city).replace(/\s+/g, ' ');
  if (city.length > LIMITS.city) errors.city = 'errTooLong';

  const phone = normalizePhone(d.phone);
  if (phone) {
    const digits = phone.replace(/\D/g, '').length;
    if (digits < 6 || digits > 15 || phone.length > LIMITS.phone) errors.phone = 'errPhone';
  }

  const website = normalizeWebsite(d.website);
  if (website === null || (website && website.length > LIMITS.website)) errors.website = 'errWebsite';

  const note = str(d.note);
  if (note.length > LIMITS.note) errors.note = 'errTooLong';

  const list = str(d.list).slice(0, LIMITS.list);
  const tags = normalizeTags(d.tags);

  return {
    ok: Object.keys(errors).length === 0,
    errors,
    value: { name, address, city, email, phone, website: website || '', note, list, tags },
  };
}

/** Builds the JSON body for `capture`. Contains only the reference and what the user typed or confirmed. */
export function buildCapturePayload(draft, tab) {
  const v = validateDraft(draft);
  if (!v.ok) return { ok: false, errors: v.errors };
  const placeId = str(draft.placeId).slice(0, 300);
  const t = tab || {};
  const payload = { business_name: v.value.name };
  if (placeId) payload.place_id = placeId; // the server then fetches website and phone itself with the Company's key
  if (v.value.address) payload.address = v.value.address;
  if (v.value.city) payload.city = v.value.city;
  if (!placeId) {
    if (v.value.website) payload.website = v.value.website;
    if (v.value.phone) payload.phone = v.value.phone;
    if (v.value.email) payload.email = v.value.email;
  }
  if (t.pageUrl) payload.page_url = t.pageUrl.slice(0, LIMITS.url);
  if (v.value.list) payload.discovery_campaign = v.value.list;
  if (v.value.tags.length) payload.tags = v.value.tags;
  if (v.value.note) payload.note = v.value.note;
  return { ok: true, payload };
}

/** Parameters for the duplicate check, built from the same draft. */
export function buildLookupParams(draft, tab) {
  const params = {};
  const placeId = str(draft && draft.placeId);
  if (placeId) {
    params.place_id = placeId;
    return params;
  }
  const domain = domainOf(draft && draft.website) || (tab && tab.host && !tab.isMaps ? domainOf(tab.host) : '');
  if (domain) params.domain = domain;
  const phone = normalizePhone(draft && draft.phone);
  if (phone.replace(/\D/g, '').length >= 6) params.phone = phone;
  const name = str(draft && draft.name).replace(/\s+/g, ' ');
  const city = str(draft && draft.city).replace(/\s+/g, ' ');
  if (name && city) {
    params.name = name.slice(0, LIMITS.name);
    params.city = city.slice(0, LIMITS.city);
  }
  if (tab && tab.pageUrl) params.source_url = tab.pageUrl;
  return params;
}

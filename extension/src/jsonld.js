// Reads business details from JSON-LD text and mailto/tel links that the page reader collected. Pure.
import { normalizePhone } from './validate.js';

const MAX_RAW = 200000;
const BUSINESS_TYPE = /(Organization|LocalBusiness|Corporation|Store|Restaurant|Hotel|Dentist|Physician|Pharmacy|Bakery|Cafe|CafeOrCoffeeShop|Bank|School|Attorney|Notary|AutoRepair|BeautySalon|HealthClub|Gym|ProfessionalService|Consultant|Library|Hospital|Clinic|MedicalBusiness|FoodEstablishment|ShoppingCenter)$/i;
const EMAIL_RE = /^[^\s@<>"',;]+@[^\s@<>"',;]+\.[^\s@<>"',;]{2,}$/;

function asText(v) {
  if (typeof v === 'string') return v.replace(/\s+/g, ' ').trim();
  if (typeof v === 'number') return String(v);
  return '';
}

function typesOf(node) {
  const t = node && node['@type'];
  if (Array.isArray(t)) return t.map(asText);
  return t ? [asText(t)] : [];
}

function flatten(value, out, depth) {
  if (depth > 6 || out.length > 200 || !value || typeof value !== 'object') return;
  if (Array.isArray(value)) {
    for (const v of value) flatten(v, out, depth + 1);
    return;
  }
  out.push(value);
  if (value['@graph']) flatten(value['@graph'], out, depth + 1);
  for (const key of ['mainEntity', 'mainEntityOfPage', 'publisher', 'provider']) {
    if (value[key] && typeof value[key] === 'object') flatten(value[key], out, depth + 1);
  }
}

function addressText(a) {
  if (typeof a === 'string') return asText(a);
  if (!a || typeof a !== 'object') return '';
  return [a.streetAddress, a.addressLocality, a.addressRegion, a.postalCode, typeof a.addressCountry === 'object' ? a.addressCountry && a.addressCountry.name : a.addressCountry]
    .map(asText)
    .filter(Boolean)
    .join(', ');
}

/** rawBlocks: array of strings (script contents). Returns the first usable business or null. */
export function parseJsonLd(rawBlocks) {
  const nodes = [];
  for (const raw of Array.isArray(rawBlocks) ? rawBlocks : []) {
    if (typeof raw !== 'string' || raw.length > MAX_RAW) continue;
    try {
      flatten(JSON.parse(raw), nodes, 0);
    } catch (e) {
      // Invalid JSON-LD is ignored.
    }
  }
  for (const node of nodes) {
    if (!typesOf(node).some((t) => BUSINESS_TYPE.test(t))) continue;
    const name = asText(node.name || node.legalName).slice(0, 200);
    if (!name) continue;
    const email = asText(node.email).replace(/^mailto:/i, '').toLowerCase();
    return {
      name,
      website: asText(node.url).slice(0, 300),
      phone: normalizePhone(asText(node.telephone)),
      email: EMAIL_RE.test(email) ? email : '',
      address: addressText(node.address).slice(0, 300),
      city: node.address && typeof node.address === 'object' ? asText(node.address.addressLocality).slice(0, 140) : '',
    };
  }
  return null;
}

/** First valid email from mailto: links, first plausible phone from tel: links. */
export function parseContactLinks(mailtos, tels) {
  let email = '';
  for (const m of Array.isArray(mailtos) ? mailtos : []) {
    const v = asText(m).replace(/^mailto:/i, '').split('?')[0];
    let decoded = v;
    try {
      decoded = decodeURIComponent(v);
    } catch (e) {
      // keep raw
    }
    decoded = decoded.toLowerCase();
    if (EMAIL_RE.test(decoded)) {
      email = decoded;
      break;
    }
  }
  let phone = '';
  for (const t of Array.isArray(tels) ? tels : []) {
    const v = normalizePhone(decodeSafe(asText(t)));
    const digits = v.replace(/\D/g, '').length;
    if (digits >= 6 && digits <= 15) {
      phone = v;
      break;
    }
  }
  return { email, phone };
}

function decodeSafe(s) {
  try {
    return decodeURIComponent(s);
  } catch (e) {
    return s;
  }
}

/** Combines everything the page reader returned into prefill values for the form. */
export function prefillFromPage(read, tab) {
  const r = read || {};
  const ld = parseJsonLd(r.jsonld) || {};
  const links = parseContactLinks(r.mailto, r.tel);
  return {
    name: ld.name || guessNameFromTitle(tab && tab.pageTitle),
    website: ld.website || (tab && tab.origin) || '',
    phone: ld.phone || links.phone || '',
    email: ld.email || links.email || '',
    address: ld.address || '',
    city: ld.city || '',
  };
}

export function guessNameFromTitle(title) {
  const t = asText(title);
  if (!t) return '';
  const parts = t.split(/\s+[|–—-]\s+/).map((p) => p.trim()).filter(Boolean);
  // "Page | Company" puts the company last; "Company - tagline" puts it first. Prefer the shortest non-trivial part.
  const candidates = parts.filter((p) => p.length >= 2);
  if (!candidates.length) return t.slice(0, 200);
  return candidates.reduce((a, b) => (b.length < a.length ? b : a)).slice(0, 200);
}

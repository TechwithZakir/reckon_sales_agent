// Popup: connect screen and the Save flow. Everything is rendered with textContent. One save per click.
import { t, applyI18n } from '../src/i18n.js';
import { normalizeSiteAddress, describeTab } from '../src/urls.js';
import { buildCapturePayload, buildLookupParams, validateDraft, normalizeTags, LIMITS } from '../src/validate.js';
import { prefillFromPage } from '../src/jsonld.js';
import { readPage } from '../src/page_reader.js';
import { createClient, TOKEN_RE, normalizeCandidates, normalizeLookup, normalizeLists, normalizeCapture, normalizeWording } from '../src/api.js';
import { classifyStatus, waitAfterFailure, BLOCKING_KINDS } from '../src/retry.js';
import { enqueue, newKey, updateItem } from '../src/queue.js';
import { getConnection, saveConnection, loadQueue, saveQueue, loadPrefs, savePrefs, wipeAll, wipeCredentialsAndQueue } from '../src/storage.js';

const $ = (id) => document.getElementById(id);
const VIEWS = ['loading', 'connect', 'blocked', 'save'];

const state = {
  conn: null,
  client: null,
  tab: null,
  candidates: [],
  choiceMade: false,
  chosen: null, // a candidate object, or null for typing it in
  tags: [],
  tagSuggestions: [],
  dupSig: '',
  dupFound: false,
  saving: false,
  done: false,
};

function show(name) {
  for (const v of VIEWS) $('view-' + v).hidden = v !== name;
  $('btn-signout').hidden = !(state.conn && name !== 'connect');
}

function setStatus(text, kind) {
  const s = $('status');
  if (!text) {
    s.hidden = true;
    s.textContent = '';
    return;
  }
  s.hidden = false;
  s.className = kind || '';
  s.textContent = text;
}

function minutes(ms) {
  return String(Math.max(1, Math.ceil((ms || 60000) / 60000)));
}

function clearErrors() {
  for (const el of document.querySelectorAll('.err')) {
    el.hidden = true;
    el.textContent = '';
  }
}

function showErrors(errors) {
  for (const [field, key] of Object.entries(errors)) {
    const el = $('err-' + field);
    if (el) {
      el.hidden = false;
      el.textContent = t(key);
    }
  }
}

function mk(tag, text, cls) {
  const n = document.createElement(tag);
  if (text) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}

// ---------------------------------------------------------------- connect

/** A short technical tail for support, for example " (code 401)". It never contains the token or the answer body. */
function technical(res) {
  const code = res && res.code ? ' ' + String(res.code).replace(/[^a-z0-9_]/gi, '').slice(0, 40) : '';
  return ' (code ' + (res && Number.isFinite(res.status) ? res.status : 0) + code + ')';
}

async function onConnect(ev) {
  ev.preventDefault();
  setStatus('');
  const site = normalizeSiteAddress($('in-site').value);
  if (!site.ok) return setStatus(t({ empty: 'errSiteEmpty', invalid: 'errSiteInvalid', insecure: 'errSiteInsecure' }[site.reason]), 'error');
  const token = $('in-token').value.trim();
  if (!TOKEN_RE.test(token)) return setStatus(t('errTokenFormat'), 'error');
  const remember = true; // The token stays on this computer until you sign out (it also stops working after 90 days).

  // Asks Chrome for access to this one site only; must run straight from the click.
  let granted = false;
  try {
    granted = await chrome.permissions.request({ origins: [site.origin + '/*'] });
  } catch (e) {
    granted = false;
  }
  if (!granted) return setStatus(t('msgPermissionDenied'), 'error');

  $('btn-connect').disabled = true;
  const client = createClient({ origin: site.origin, token });
  const res = await client.me();
  $('btn-connect').disabled = false;
  const kind = classifyStatus(res.status, res.code);
  if (kind === 'auth') {
    // Nothing was saved, so give the site access back too: a refused token leaves no trace in the browser.
    try {
      await chrome.permissions.remove({ origins: [site.origin + '/*'] });
    } catch (e) {
      // Chrome may refuse; nothing else is stored.
    }
    return setStatus(t('msgTokenRejected') + technical(res), 'error');
  }
  if (kind === 'rate_limited') return setStatus(t('msgRateLimited', [minutes(res.retryAfterMs)]), 'error');
  if (kind === 'retry' || kind === 'reject') return setStatus(t('msgCannotReach') + technical(res), 'error');
  // feature_off, quota, not_entitled, scope: the token is real, so keep it and explain on the next screen.

  await saveConnection({ origin: site.origin, token, remember });
  $('in-token').value = '';
  state.conn = { origin: site.origin, token, remember };
  await enter(res);
}

async function signOut() {
  const origin = state.conn && state.conn.origin;
  state.conn = null;
  state.client = null;
  await wipeAll();
  try {
    if (origin) await chrome.permissions.remove({ origins: [origin + '/*'] });
  } catch (e) {
    // Chrome may refuse; the token is gone either way.
  }
  $('queue-line').hidden = true;
  show('connect');
  setStatus(t('msgSignedOut'), 'ok');
}

// ---------------------------------------------------------------- entering the app

function blocked(text) {
  $('blocked-text').textContent = text;
  show('blocked');
}

/** Turns a failed call into a screen or message. Returns true when the screen was replaced. */
async function handleFailure(res) {
  const kind = classifyStatus(res.status, res.code);
  if (kind === 'auth') {
    await wipeCredentialsAndQueue();
    state.conn = null;
    show('connect');
    setStatus(t('msgSessionEnded') + technical(res), 'error');
    return true;
  }
  if (BLOCKING_KINDS.includes(kind)) {
    blocked(t({ feature_off: 'msgFeatureOff', quota: 'msgQuota', not_entitled: 'msgNotEntitled', scope: 'msgScope' }[kind]));
    return true;
  }
  if (kind === 'rate_limited') {
    blocked(t('msgRateLimited', [minutes(res.retryAfterMs)]));
    return true;
  }
  return false;
}

async function enter(meResult) {
  show('loading');
  state.client = createClient({ origin: state.conn.origin, token: state.conn.token });
  let me = meResult;
  if (!me) {
    me = await state.client.me();
    if (await handleFailure(me)) return;
  }
  const company = me.ok && me.data && typeof me.data.company === 'string' ? me.data.company.slice(0, 100) : '';
  await refreshQueueLine();
  chrome.runtime.sendMessage({ type: 'flush' }).then(refreshQueueLine, () => {});

  let lists = { lists: [], tags: [] };
  const lr = await state.client.lists();
  if (await handleFailure(lr)) return;
  if (lr.ok) lists = normalizeLists(lr.data);
  await startSave(lists, company, !me.ok);
  showWording();
}

/** The short "what we tell people" note near Save. Asked after the screen is up; if the call fails nothing shows. */
async function showWording() {
  try {
    const res = await state.client.consentWording();
    const w = res.ok ? normalizeWording(res.data) : { text: '', note: '' };
    $('wording-text').textContent = w.text;
    $('wording-note').textContent = w.note;
    $('wording').hidden = !w.text;
  } catch (e) {
    $('wording').hidden = true;
  }
}

// ---------------------------------------------------------------- the Save screen

async function startSave(lists, company, offline) {
  state.done = false;
  state.candidates = [];
  state.chosen = null;
  state.choiceMade = false;
  state.tags = [];
  state.dupSig = '';
  state.dupFound = false;
  $('box-duplicate').hidden = true;
  $('box-candidates').hidden = true;
  clearErrors();

  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  state.tab = describeTab(tab && tab.url, tab && tab.title);
  if (!state.tab.supported) return blocked(t('msgNoPage'));
  // Your own Reckon site is not a business: refuse so its page title is never saved as one.
  try {
    if (state.conn && new URL(state.conn.origin).hostname === state.tab.host) return blocked(t('msgOwnSite'));
  } catch (e) {
    // An unreadable address simply skips this check.
  }

  fillLists(lists);
  $('page-line').textContent = (company ? t('msgSavingTo', [company]) + t('sentenceEnd') : '') + t('pageLine', [state.tab.isMaps ? 'Google Maps' : state.tab.host]);
  for (const id of ['f-name', 'f-website', 'f-city', 'f-phone', 'f-email', 'f-address', 'f-note']) $(id).value = '';
  $('btn-save').disabled = false;
  show('save');
  setStatus(offline ? t('msgOfflineNote') : '');

  if (state.tab.isMaps) {
    // Only the address and title of the tab are used. The Maps page itself is never read.
    $('contact-fields').hidden = true;
    $('f-name').value = state.tab.nameHint || '';
    setStatus(t('msgLookingUp'));
    const body = { page_url: state.tab.pageUrl, page_title: state.tab.pageTitle, name: state.tab.nameHint };
    if (state.tab.lat !== null) {
      body.lat = state.tab.lat;
      body.lng = state.tab.lng;
    }
    const res = await state.client.resolve(body);
    if (await handleFailure(res)) return;
    setStatus('');
    state.candidates = res.ok ? normalizeCandidates(res.data) : [];
    renderCandidates();
    if (!state.candidates.length) {
      // No Places key, Places down, offline or simply no match: the person can still type it in.
      const why = { no_places_key: 'msgNoPlacesKey', places_unavailable: 'msgPlacesDown' }[res.code];
      setStatus(t(why || 'msgNoCandidates'));
      chooseCandidate(null);
    }
  } else {
    $('contact-fields').hidden = false;
    let read = null;
    try {
      const [out] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: readPage });
      read = out && out.result;
    } catch (e) {
      read = null; // Some pages (the Chrome Web Store, chrome:// pages) cannot be read. The form stays empty.
    }
    const p = prefillFromPage(read, state.tab);
    $('f-name').value = p.name;
    $('f-website').value = p.website;
    $('f-phone').value = p.phone;
    $('f-email').value = p.email;
    $('f-address').value = p.address;
    $('f-city').value = p.city || '';
  }
}

function fillLists(lists) {
  const sel = $('f-list');
  sel.textContent = '';
  const none = mk('option', t('noList'));
  none.value = '';
  sel.appendChild(none);
  for (const l of lists.lists) {
    const o = mk('option', l.label || l.value);
    o.value = l.value;
    sel.appendChild(o);
  }
  state.tagSuggestions = lists.tags.slice(0, 8);
  renderTags();
  loadPrefs().then((p) => {
    if (p.list && [...sel.options].some((o) => o.value === p.list)) sel.value = p.list;
  });
}

function renderCandidates() {
  const box = $('candidates');
  box.textContent = '';
  if (!state.candidates.length) return void ($('box-candidates').hidden = true);
  $('box-candidates').hidden = false;
  const items = state.candidates.map((c, i) => ({ c, id: 'cand-' + i }));
  items.push({ c: null, id: 'cand-none' });
  for (const { c, id } of items) {
    const row = mk('label', '', 'cand');
    const radio = document.createElement('input');
    radio.type = 'radio';
    radio.name = 'cand';
    radio.id = id;
    radio.addEventListener('change', () => chooseCandidate(c));
    const text = mk('span');
    text.appendChild(mk('strong', c ? c.name : t('noneOfThese')));
    if (c && c.address) text.appendChild(mk('small', c.address));
    row.append(radio, text);
    box.appendChild(row);
  }
}

function chooseCandidate(c) {
  state.chosen = c;
  state.choiceMade = true;
  state.dupSig = '';
  $('box-duplicate').hidden = true;
  if (c) {
    $('f-name').value = c.name;
    $('f-address').value = c.address;
    $('contact-fields').hidden = true;
    checkDuplicates();
  } else {
    $('contact-fields').hidden = false;
  }
}

function readDraft() {
  return {
    name: $('f-name').value,
    website: $('f-website').value,
    city: $('f-city').value,
    phone: $('f-phone').value,
    email: $('f-email').value,
    address: $('f-address').value,
    note: $('f-note').value,
    list: $('f-list').value,
    tags: state.tags,
    placeId: state.chosen ? state.chosen.placeId : '',
  };
}

function dupMessage(d) {
  const parts = [t('dupFound', [d.name || '?'])];
  if (d.owner) parts.push(t('dupBy', [d.owner]));
  if (d.status) parts.push(t('dupStatus', [d.status]));
  if (d.lastActivity) parts.push(t('dupLast', [d.lastActivity]));
  if (d.doNotContact) parts.push(t('dupDnc'));
  return parts.join(' ');
}

/** Asks the server whether this business is already saved. Returns true when a warning is showing. */
async function checkDuplicates() {
  const draft = readDraft();
  const params = buildLookupParams(draft, state.tab);
  const sig = JSON.stringify(params);
  if (!Object.keys(params).length || sig === state.dupSig) return state.dupFound;
  const res = await state.client.lookup(params);
  if (await handleFailure(res)) return false;
  state.dupSig = sig;
  const found = res.ok ? normalizeLookup(res.data) : { duplicates: [], suppressed: false };
  const lines = found.duplicates.map(dupMessage);
  if (found.suppressed && !found.duplicates.some((d) => d.doNotContact)) lines.push(t('dupDnc'));
  state.dupFound = lines.length > 0;
  $('box-duplicate').hidden = !state.dupFound;
  $('dup-confirm').checked = false;
  $('dup-confirm-row').hidden = !state.dupFound;
  if (state.dupFound) $('dup-text').textContent = lines.join('\n');
  return state.dupFound;
}

async function onSave(ev) {
  ev.preventDefault();
  if (state.saving || state.done) return;
  clearErrors();
  setStatus('');
  if (state.candidates.length && !state.choiceMade) {
    setStatus(t('msgPickOne'), 'error');
    return;
  }
  const draft = readDraft();
  const v = validateDraft(draft);
  if (!v.ok) {
    showErrors(v.errors);
    return;
  }
  state.saving = true;
  $('btn-save').disabled = true;
  try {
    const hadWarning = await checkDuplicates();
    if (hadWarning && !$('dup-confirm').checked) {
      setStatus(t('msgConfirmDuplicate'), 'error');
      return;
    }
    const built = buildCapturePayload(draft, state.tab);
    if (!built.ok) return showErrors(built.errors);
    const key = newKey();
    const res = await state.client.capture(built.payload, key);
    const kind = classifyStatus(res.status, res.code);
    if (kind === 'ok') {
      const c = normalizeCapture(res.data);
      const msgKey = c.result === 'duplicate' ? 'msgSavedDuplicate' : c.flagged ? 'msgSavedFlagged' : 'msgSaved';
      setStatus(t(msgKey, [c.name || v.value.name]), c.flagged ? 'error' : 'ok');
      state.done = true;
      await savePrefs({ list: v.value.list });
      return;
    }
    if (BLOCKING_KINDS.includes(kind)) {
      await handleFailure(res);
      return;
    }
    if (kind === 'retry' || kind === 'rate_limited') {
      const wait = waitAfterFailure(1, res.retryAfterMs);
      const q = enqueue(await loadQueue(), { key, payload: built.payload }, Date.now());
      await saveQueue(updateItem(q.queue, key, { nextAt: Date.now() + wait }));
      await savePrefs({ list: v.value.list });
      state.done = true;
      show('save');
      setStatus(kind === 'rate_limited' ? t('msgQueuedRateLimited', [minutes(wait)]) : t('msgQueued'), 'ok');
      if (q.dropped) setStatus(t('msgQueueDropped'), 'error');
      await refreshQueueLine();
      return;
    }
    setStatus(res.message || t('msgRejected'), 'error'); // server text is shown as plain text only
  } finally {
    state.saving = false;
    $('btn-save').disabled = state.done;
  }
}

// ---------------------------------------------------------------- tags, queue line

function renderTags() {
  const box = $('tag-chips');
  box.textContent = '';
  for (const tag of state.tags) {
    const chip = mk('button', tag + ' ×', 'chip');
    chip.type = 'button';
    chip.setAttribute('aria-label', t('removeTag', [tag]));
    chip.addEventListener('click', () => {
      state.tags = state.tags.filter((x) => x !== tag);
      renderTags();
    });
    box.appendChild(chip);
  }
  const sug = $('tag-suggestions');
  sug.textContent = '';
  const have = new Set(state.tags.map((x) => x.toLowerCase()));
  for (const tag of state.tagSuggestions) {
    if (have.has(tag.toLowerCase())) continue;
    const chip = mk('button', '+ ' + tag, 'chip suggest');
    chip.type = 'button';
    chip.addEventListener('click', () => addTag(tag));
    sug.appendChild(chip);
  }
}

function addTag(value) {
  state.tags = normalizeTags(state.tags.concat([value]));
  renderTags();
}

async function refreshQueueLine() {
  const q = await loadQueue();
  $('queue-line').hidden = q.length === 0;
  if (q.length) $('queue-text').textContent = t('msgQueueCount', [String(q.length)]);
}

async function onFlush() {
  $('btn-flush').disabled = true;
  const r = await chrome.runtime.sendMessage({ type: 'flush', force: true }).catch(() => null);
  $('btn-flush').disabled = false;
  await refreshQueueLine();
  if (!r) return;
  if (r.status === 'auth') {
    state.conn = null;
    show('connect');
    return setStatus(t('msgSessionEnded'), 'error');
  }
  if (r.status === 'feature_off') return setStatus(t('msgFeatureOff'), 'error');
  if (r.sent) setStatus(t('msgQueueSent', [String(r.sent)]), 'ok');
  else if (r.status === 'rate_limited') {
    const next = Math.min(...(await loadQueue()).map((i) => i.nextAt));
    setStatus(t('msgRateLimited', [minutes(Number.isFinite(next) ? next - Date.now() : 0)]), 'error');
  } else if (r.remaining) setStatus(t('msgQueued'));
}

// ---------------------------------------------------------------- start

async function init() {
  applyI18n();
  $('f-tag').maxLength = LIMITS.tag;
  $('form-connect').addEventListener('submit', onConnect);
  $('form-save').addEventListener('submit', onSave);
  $('btn-signout').addEventListener('click', signOut);
  $('btn-flush').addEventListener('click', onFlush);
  $('btn-blocked-retry').addEventListener('click', () => (state.conn ? enter() : show('connect')));
  $('f-tag').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ',') {
      e.preventDefault();
      addTag(e.target.value);
      e.target.value = '';
    }
  });
  for (const id of ['f-website', 'f-phone', 'f-name']) $(id).addEventListener('input', () => (state.dupSig = ''));

  state.conn = await getConnection();
  if (!state.conn) {
    show('connect');
    await refreshQueueLine();
    return;
  }
  await enter();
}

init().catch(() => {
  setStatus(t('msgCannotReach'), 'error');
});

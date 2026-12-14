// Storage layout.
//   chrome.storage.local   : site (address), remember (bool), queue, prefs (last list), and the token only when "keep me signed in" is on
//   chrome.storage.session : the token by default (cleared when the browser closes; not readable by content scripts)
// `areas` is injectable so tests can pass in-memory fakes.
const KEYS = { site: 'site', token: 'token', remember: 'remember', queue: 'queue', prefs: 'prefs' };

function defaultAreas() {
  return { local: chrome.storage.local, session: chrome.storage.session };
}

export async function getConnection(areas = defaultAreas()) {
  const local = await areas.local.get([KEYS.site, KEYS.remember, KEYS.token]);
  const session = await areas.session.get([KEYS.token]);
  const token = session[KEYS.token] || local[KEYS.token] || '';
  if (!local[KEYS.site] || !token) return null;
  return { origin: local[KEYS.site], token, remember: !!local[KEYS.remember] };
}

export async function saveConnection({ origin, token, remember }, areas = defaultAreas()) {
  await areas.local.set({ [KEYS.site]: origin, [KEYS.remember]: !!remember });
  if (remember) {
    await areas.local.set({ [KEYS.token]: token });
    await areas.session.remove(KEYS.token);
  } else {
    await areas.session.set({ [KEYS.token]: token });
    await areas.local.remove(KEYS.token);
  }
}

export async function loadQueue(areas = defaultAreas()) {
  const r = await areas.local.get(KEYS.queue);
  return Array.isArray(r[KEYS.queue]) ? r[KEYS.queue] : [];
}

export async function saveQueue(queue, areas = defaultAreas()) {
  await areas.local.set({ [KEYS.queue]: queue });
}

export async function loadPrefs(areas = defaultAreas()) {
  const r = await areas.local.get(KEYS.prefs);
  return r[KEYS.prefs] && typeof r[KEYS.prefs] === 'object' ? r[KEYS.prefs] : {};
}

export async function savePrefs(prefs, areas = defaultAreas()) {
  await areas.local.set({ [KEYS.prefs]: prefs });
}

/** Sign out: removes the token everywhere, the queue, the saved site and the preferences. */
export async function wipeAll(areas = defaultAreas()) {
  await areas.session.clear();
  await areas.local.clear();
}

/** Removes only the token and the queue (token no longer valid). The site address stays so reconnecting is quick. */
export async function wipeCredentialsAndQueue(areas = defaultAreas()) {
  await areas.session.remove(KEYS.token);
  await areas.local.remove([KEYS.token, KEYS.queue]);
}

// QA shim: a thin chrome.* for running the REAL popup.js and background.js in an ordinary page (dev only, never shipped).
// What is real: popup.html/css/js, every file in src/, the locale files, the manifest CSP (sent as a header by the mock server).
// What is faked: chrome.storage (page storage), chrome.tabs.query, chrome.scripting (runs readPage in a same-origin iframe),
// chrome.permissions, chrome.runtime messaging (calls the real background.js listeners), and https://mock.example.com -> this server.
// Options in the page URL: tab=<url> title=<text> page=</pages/x.html> lang=en|bn perm=deny
(() => {
  const q = new URLSearchParams(location.search);
  const MOCK_HOST = 'https://mock.example.com';
  const log = (window.__shim = { calls: [], net: [], violations: [] });
  document.addEventListener('securitypolicyviolation', (e) => log.violations.push(e.violatedDirective + ' ' + e.blockedURI));

  const area = (store, prefix) => ({
    async get(keys) {
      const out = {};
      const list = keys === null || keys === undefined ? Object.keys(store).filter((k) => k.startsWith(prefix)).map((k) => k.slice(prefix.length)) : Array.isArray(keys) ? keys : [keys];
      for (const k of list) { const v = store.getItem(prefix + k); if (v !== null) out[k] = JSON.parse(v); }
      return out;
    },
    async set(obj) { for (const [k, v] of Object.entries(obj)) store.setItem(prefix + k, JSON.stringify(v)); },
    async remove(keys) { for (const k of Array.isArray(keys) ? keys : [keys]) store.removeItem(prefix + k); },
    async clear() { for (const k of Object.keys(store)) if (k.startsWith(prefix)) store.removeItem(k); },
  });

  // messages
  const lang = q.get('lang') || 'en';
  const load = (l) => { const x = new XMLHttpRequest(); x.open('GET', '/ext/_locales/' + l + '/messages.json', false); x.send(); return JSON.parse(x.responseText); };
  const en = load('en');
  const msgs = lang === 'en' ? en : load(lang);
  function getMessage(key, subs) {
    const m = msgs[key] || en[key];
    if (!m) return '';
    const arr = subs === undefined ? [] : Array.isArray(subs) ? subs : [subs];
    let text = m.message.replace(/\$([A-Za-z0-9_@]+)\$/g, (all, name) => {
      const ph = m.placeholders && Object.entries(m.placeholders).find(([k]) => k.toLowerCase() === name.toLowerCase());
      return ph ? ph[1].content : all;
    });
    return text.replace(/\$(\d)/g, (all, n) => (arr[Number(n) - 1] !== undefined ? arr[Number(n) - 1] : ''));
  }

  const listeners = [];
  let ready;
  window.chrome = {
    i18n: { getMessage },
    storage: { local: area(localStorage, 'xl:'), session: area(sessionStorage, 'xs:') },
    runtime: {
      id: 'qa-shim-extension-id',
      onStartup: { addListener() {} },
      onMessage: { addListener: (fn) => listeners.push(fn) },
      async sendMessage(message) {
        await ready;
        log.calls.push(['sendMessage', message.type]);
        return new Promise((resolve) => {
          let answered = false;
          const respond = (v) => { answered = true; resolve(v); };
          let async = false;
          for (const fn of listeners) if (fn(message, { id: 'qa-shim-extension-id' }, respond) === true) async = true;
          if (!async && !answered) resolve(undefined);
        });
      },
    },
    permissions: {
      async request(p) { log.calls.push(['permissions.request', JSON.stringify(p)]); return q.get('perm') !== 'deny'; },
      async remove(p) { log.calls.push(['permissions.remove', JSON.stringify(p)]); return true; },
    },
    tabs: { async query() { log.calls.push(['tabs.query']); return [{ id: 1, url: q.get('tab') || '', title: q.get('title') || '' }]; } },
    scripting: {
      async executeScript({ func }) {
        log.calls.push(['executeScript', func.name]);
        const page = q.get('page');
        if (!page) throw new Error('Cannot access this page');
        const f = document.createElement('iframe');
        f.style.display = 'none';
        f.src = page;
        document.body.appendChild(f);
        await new Promise((r) => (f.onload = r));
        const result = f.contentWindow.eval('(' + func.toString() + ')()');
        f.remove();
        return [{ result }];
      },
    },
  };

  // The extension talks to https://mock.example.com; send that to this server. Anything else is recorded as external.
  const realFetch = window.fetch.bind(window);
  window.fetch = (input, init) => {
    let url = String(input);
    const external = !url.startsWith(location.origin) && !url.startsWith(MOCK_HOST);
    log.net.push({ url, method: (init && init.method) || 'GET', credentials: init && init.credentials, redirect: init && init.redirect, external });
    if (url.startsWith(MOCK_HOST)) url = location.origin + url.slice(MOCK_HOST.length);
    return realFetch(url, init);
  };

  ready = import('/ext/src/background.js').catch((e) => log.calls.push(['background import failed', String(e)]));
})();

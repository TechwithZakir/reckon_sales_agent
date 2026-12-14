// Service worker. It only (1) sends the offline queue when the browser starts or the popup asks,
// and (2) handles sign-out. It never opens tabs, never visits pages, never runs timers that browse.
import { createClient } from './api.js';
import { flushQueue } from './flush.js';
import { getConnection, loadQueue, saveQueue, wipeCredentialsAndQueue, wipeAll } from './storage.js';

async function runFlush(force) {
  const conn = await getConnection();
  if (!conn) return { status: 'no_connection', sent: 0, remaining: 0 };
  const client = createClient({ origin: conn.origin, token: conn.token });
  const summary = await flushQueue({
    load: loadQueue,
    save: saveQueue,
    now: () => Date.now(),
    force: !!force,
    send: (payload, key) => client.capture(payload, key),
  });
  if (summary.status === 'auth') await wipeCredentialsAndQueue();
  return summary;
}

chrome.runtime.onStartup.addListener(() => {
  runFlush().catch(() => {});
});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  // Only our own extension pages may talk to us.
  if (!sender || sender.id !== chrome.runtime.id || !message || typeof message.type !== 'string') return false;
  if (message.type === 'flush') {
    runFlush(message.force === true).then(sendResponse, () => sendResponse({ status: 'offline', sent: 0, remaining: 0 }));
    return true;
  }
  if (message.type === 'signout') {
    wipeAll().then(() => sendResponse({ ok: true }), () => sendResponse({ ok: false }));
    return true;
  }
  return false;
});

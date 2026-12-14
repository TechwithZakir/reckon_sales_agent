// Runs inside the active tab ONLY after the user clicked Save, and only on ordinary (non-Google) sites.
// It reads: JSON-LD blocks, mailto: and tel: links. Nothing else. It never scrolls, clicks or navigates.
// This function is serialised by chrome.scripting.executeScript, so it must not use anything from outside itself.
export function readPage() {
  const host = String(location.hostname || '').toLowerCase();
  if (/(^|\.)google\.(com|co\.[a-z]{2}|com\.[a-z]{2}|[a-z]{2})$/.test(host) || /(^|\.)goo\.gl$/.test(host) || /(^|\.)g\.co$/.test(host)) {
    return { blocked: true, jsonld: [], mailto: [], tel: [] };
  }
  const pick = (selector, read, max) => {
    const out = [];
    for (const node of document.querySelectorAll(selector)) {
      const value = read(node);
      if (value) out.push(value);
      if (out.length >= max) break;
    }
    return out;
  };
  return {
    blocked: false,
    jsonld: pick('script[type="application/ld+json"]', (n) => (n.textContent || '').slice(0, 200000), 10),
    mailto: pick('a[href^="mailto:" i]', (n) => (n.getAttribute('href') || '').slice(0, 300), 10),
    tel: pick('a[href^="tel:" i]', (n) => (n.getAttribute('href') || '').slice(0, 100), 10),
  };
}

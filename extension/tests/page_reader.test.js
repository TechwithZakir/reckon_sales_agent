// readPage runs inside the visited tab. These tests run it with a stub location and document (found in QA sprint LC5).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readPage } from '../src/page_reader.js';

function run(hostname, html = {}) {
  const nodes = (sel) => (html[sel] || []).map((v) => ({ textContent: v, getAttribute: () => v }));
  globalThis.location = { hostname };
  globalThis.document = { querySelectorAll: (sel) => nodes(sel) };
  try {
    return readPage();
  } finally {
    delete globalThis.location;
    delete globalThis.document;
  }
}

const PAGE = { 'script[type="application/ld+json"]': ['{"@type":"Bakery","name":"X"}'], 'a[href^="mailto:" i]': ['mailto:a@b.example'], 'a[href^="tel:" i]': ['tel:+8801812345678'] };

test('readPage reads JSON-LD, mailto and tel on an ordinary site', () => {
  const r = run('rahimbakery.example', PAGE);
  assert.equal(r.blocked, false);
  assert.equal(r.jsonld.length, 1);
  assert.equal(r.mailto.length, 1);
  assert.equal(r.tel.length, 1);
});

test('readPage refuses every Google host and returns nothing', () => {
  for (const host of ['www.google.com', 'maps.google.com', 'google.co.uk', 'www.google.com.bd', 'maps.app.goo.gl', 'g.co']) {
    const r = run(host, PAGE);
    assert.equal(r.blocked, true, host);
    assert.deepEqual([r.jsonld, r.mailto, r.tel], [[], [], []], host);
  }
});

import test from 'node:test';
import assert from 'node:assert/strict';
import { validateDraft, buildCapturePayload, buildLookupParams, normalizeTags, normalizePhone, normalizeWebsite } from '../src/validate.js';

test('name is required and capped', () => {
  assert.equal(validateDraft({ name: '  ' }).errors.name, 'errNameRequired');
  assert.equal(validateDraft({ name: 'x'.repeat(141) }).errors.name, 'errTooLong');
  assert.equal(validateDraft({ name: 'Acme  Ltd' }).value.name, 'Acme Ltd');
});

test('email, phone, website checks', () => {
  assert.equal(validateDraft({ name: 'a', email: 'nope' }).errors.email, 'errEmail');
  assert.equal(validateDraft({ name: 'a', email: 'mailto:Sales@Acme.com?subject=x' }).value.email, 'sales@acme.com');
  assert.equal(validateDraft({ name: 'a', phone: '123' }).errors.phone, 'errPhone');
  assert.equal(validateDraft({ name: 'a', phone: '+880 1711-223344' }).ok, true);
  assert.equal(validateDraft({ name: 'a', website: 'javascript:alert(1)' }).errors.website, 'errWebsite');
  assert.equal(validateDraft({ name: 'a', website: 'acme.com' }).value.website, 'https://acme.com');
  assert.equal(normalizeWebsite('http://acme.com/'), 'http://acme.com');
  assert.equal(normalizeWebsite(''), '');
});

test('phone normaliser removes junk', () => {
  assert.equal(normalizePhone('tel:+8801711223344'), '+8801711223344');
  assert.equal(normalizePhone('abc 017-11 <script>'), '017-11');
});

test('tags are trimmed, deduplicated, capped', () => {
  assert.deepEqual(normalizeTags([' a ', 'A', 'b', '', 5, null]), ['a', 'b']);
  assert.equal(normalizeTags(Array.from({ length: 30 }, (_, i) => 't' + i)).length, 10);
  assert.equal(normalizeTags('x').length, 0);
});

test('payload for a chosen place sends the reference, not contact fields', () => {
  const tab = { pageUrl: 'https://www.google.com/maps/place/X', pageTitle: 'X' };
  const r = buildCapturePayload({ name: 'X', placeId: 'ChIJabc', address: 'Road 1', phone: '0171122334455', list: 'DISC-0004', tags: ['a'], note: 'hi' }, tab);
  assert.equal(r.ok, true);
  assert.equal(r.payload.business_name, 'X');
  assert.equal(r.payload.place_id, 'ChIJabc');
  assert.equal(r.payload.phone, undefined);
  assert.equal(r.payload.discovery_campaign, 'DISC-0004');
  assert.equal(r.payload.page_url, 'https://www.google.com/maps/place/X');
  assert.deepEqual(r.payload.tags, ['a']);
  assert.equal('capture_method' in r.payload, false);
  assert.equal('company' in r.payload, false);
});

test('manual payload carries the typed fields', () => {
  const r = buildCapturePayload({ name: 'Acme', website: 'acme.com', phone: '+8801711223344', email: 'a@acme.com', address: 'Dhaka', city: 'Dhaka' }, { pageUrl: 'https://acme.com/', pageTitle: 'Acme' });
  assert.equal(r.payload.city, 'Dhaka');
  assert.equal(r.payload.page_url, 'https://acme.com/');
  assert.equal(r.payload.website, 'https://acme.com');
  assert.equal(r.payload.email, 'a@acme.com');
  assert.equal('place_id' in r.payload, false);
});

test('invalid draft gives errors and no payload', () => {
  const r = buildCapturePayload({ name: '' }, {});
  assert.equal(r.ok, false);
  assert.ok(r.errors.name);
});

test('lookup params prefer place id', () => {
  assert.deepEqual(buildLookupParams({ placeId: 'p1', name: 'x' }, {}), { place_id: 'p1' });
  const p = buildLookupParams({ name: 'Acme', city: 'Dhaka', website: 'https://www.acme.com/x', phone: '+8801711223344' }, { pageUrl: 'https://acme.com/' });
  assert.equal(p.domain, 'acme.com');
  assert.equal(p.phone, '+8801711223344');
  assert.equal(p.name, 'Acme');
  assert.equal(p.city, 'Dhaka');
  assert.equal('name' in buildLookupParams({ name: 'Acme' }, {}), false); // the server needs name together with city
  assert.equal(p.source_url, 'https://acme.com/');
});

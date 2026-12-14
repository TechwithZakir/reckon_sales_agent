import test from 'node:test';
import assert from 'node:assert/strict';
import { parseJsonLd, parseContactLinks, prefillFromPage, guessNameFromTitle } from '../src/jsonld.js';

test('reads a LocalBusiness', () => {
  const raw = JSON.stringify({
    '@context': 'https://schema.org',
    '@type': 'LocalBusiness',
    name: 'Acme Bakery',
    url: 'https://acme.example',
    telephone: '+880 1711-223344',
    email: 'mailto:Hello@Acme.example',
    address: { '@type': 'PostalAddress', streetAddress: '1 Road', addressLocality: 'Dhaka', postalCode: '1212', addressCountry: 'BD' },
  });
  const r = parseJsonLd([raw]);
  assert.equal(r.name, 'Acme Bakery');
  assert.equal(r.email, 'hello@acme.example');
  assert.equal(r.phone, '+880 1711-223344');
  assert.equal(r.address, '1 Road, Dhaka, 1212, BD');
});

test('finds an Organization inside @graph and skips other types', () => {
  const raw = JSON.stringify({ '@graph': [{ '@type': 'WebSite', name: 'Site' }, { '@type': ['Thing', 'Organization'], name: 'Org Ltd' }] });
  assert.equal(parseJsonLd([raw]).name, 'Org Ltd');
});

test('ignores broken, huge and irrelevant blocks', () => {
  assert.equal(parseJsonLd(['{not json', 5, null]), null);
  assert.equal(parseJsonLd([JSON.stringify({ '@type': 'Article', name: 'x' })]), null);
  assert.equal(parseJsonLd(['x'.repeat(250000)]), null);
  assert.equal(parseJsonLd(undefined), null);
});

test('bad email in JSON-LD is dropped, not trusted', () => {
  assert.equal(parseJsonLd([JSON.stringify({ '@type': 'Organization', name: 'A', email: '<script>' })]).email, '');
});

test('mailto and tel links', () => {
  const r = parseContactLinks(['mailto:bad', 'mailto:Info%40Acme.com?subject=Hi'], ['tel:123', 'tel:+880%201711223344']);
  assert.equal(r.email, 'info@acme.com');
  assert.equal(r.phone, '+880 1711223344');
  assert.deepEqual(parseContactLinks(null, null), { email: '', phone: '' });
});

test('prefill falls back to the title and the site origin', () => {
  const p = prefillFromPage({ jsonld: [], mailto: ['mailto:a@b.co'], tel: [] }, { pageTitle: 'Contact us | Acme Ltd', origin: 'https://acme.example' });
  assert.equal(p.name, 'Acme Ltd');
  assert.equal(p.website, 'https://acme.example');
  assert.equal(p.email, 'a@b.co');
  assert.deepEqual(prefillFromPage(null, null), { name: '', website: '', phone: '', email: '', address: '', city: '' });
});

test('the town in a JSON-LD address also fills City', () => {
  const ld = JSON.stringify({ '@type': 'LocalBusiness', name: 'Acme', address: { '@type': 'PostalAddress', streetAddress: '1 Road', addressLocality: 'Dhaka' } });
  assert.equal(prefillFromPage({ jsonld: [ld] }, null).city, 'Dhaka');
  assert.equal(prefillFromPage({ jsonld: [JSON.stringify({ '@type': 'LocalBusiness', name: 'A', address: '1 Road, Dhaka' })] }, null).city, '');
});

test('title guess', () => {
  assert.equal(guessNameFromTitle('Acme Ltd'), 'Acme Ltd');
  assert.equal(guessNameFromTitle('Home - Acme Ltd - Best bakery in town'), 'Home');
  assert.equal(guessNameFromTitle(''), '');
});

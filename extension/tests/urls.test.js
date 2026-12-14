import test from 'node:test';
import assert from 'node:assert/strict';
import { isGoogleMapsUrl, isGoogleHost, cleanTitle, coordsFromMapsUrl, placeNameFromMapsUrl, mapsReferenceUrl, plainSourceUrl, describeTab, normalizeSiteAddress, apiUrl, domainOf } from '../src/urls.js';

const MAPS = 'https://www.google.com/maps/place/Dhaka+Sweets+%26+Co/@23.7808875,90.4161712,17z/data=!3m1!4b1!4m6!3m5!1s0x3755b8:0xabc!8m2!3d23.78!4d90.41?entry=ttu&utm_source=x';

test('recognises Google Maps addresses only', () => {
  assert.equal(isGoogleMapsUrl(MAPS), true);
  assert.equal(isGoogleMapsUrl('https://maps.google.com/?q=abc'), true);
  assert.equal(isGoogleMapsUrl('https://maps.app.goo.gl/AbCd123'), true);
  assert.equal(isGoogleMapsUrl('https://www.google.com.bd/maps/search/cafe'), true);
  assert.equal(isGoogleMapsUrl('https://www.google.com/search?q=maps'), false);
  assert.equal(isGoogleMapsUrl('https://example.com/maps/place/x'), false);
  assert.equal(isGoogleMapsUrl('https://google.example.com/maps/place/x'), false);
  assert.equal(isGoogleMapsUrl('javascript:alert(1)'), false);
  assert.equal(isGoogleMapsUrl(''), false);
});

test('isGoogleHost covers the page reader block list', () => {
  for (const h of ['www.google.com', 'maps.google.co.uk', 'goo.gl', 'g.co', 'lh3.googleusercontent.com']) assert.equal(isGoogleHost(h), true, h);
  for (const h of ['example.com', 'notgoogle.com', 'google.example.com']) assert.equal(isGoogleHost(h), false, h);
});

test('cleans the Maps title', () => {
  assert.equal(cleanTitle('Dhaka Sweets - Google Maps'), 'Dhaka Sweets');
  assert.equal(cleanTitle('Google Maps'), '');
  assert.equal(cleanTitle('  a \n b  '), 'a b');
});

test('finds coordinates', () => {
  assert.deepEqual(coordsFromMapsUrl(MAPS), { lat: 23.78, lng: 90.41 });
  assert.deepEqual(coordsFromMapsUrl('https://www.google.com/maps/@23.5,90.2,12z'), { lat: 23.5, lng: 90.2 });
  assert.equal(coordsFromMapsUrl('https://www.google.com/maps/@123.5,90.2,12z'), null);
  assert.equal(coordsFromMapsUrl('https://maps.app.goo.gl/abc'), null);
});

test('place name from the address', () => {
  assert.equal(placeNameFromMapsUrl(MAPS), 'Dhaka Sweets & Co');
  assert.equal(placeNameFromMapsUrl('https://www.google.com/maps/search/cafe'), '');
});

test('reference url drops tracking and hash', () => {
  const ref = mapsReferenceUrl(MAPS + '#frag');
  assert.ok(!ref.includes('utm_source'));
  assert.ok(!ref.includes('entry='));
  assert.ok(!ref.includes('#'));
  assert.ok(ref.includes('/maps/place/'));
  assert.equal(mapsReferenceUrl('https://maps.google.com/?q=Cafe+Dhaka&foo=1'), 'https://maps.google.com/?q=Cafe+Dhaka');
});

test('plain source url strips query and hash', () => {
  assert.equal(plainSourceUrl('https://example.com/about?x=1&utm=2#team'), 'https://example.com/about');
  assert.equal(plainSourceUrl('ftp://x'), '');
});

test('describeTab', () => {
  const m = describeTab(MAPS, 'Dhaka Sweets & Co - Google Maps');
  assert.equal(m.isMaps, true);
  assert.equal(m.lat, 23.78);
  assert.equal(m.pageTitle, 'Dhaka Sweets & Co');
  const p = describeTab('https://example.com/contact?a=1', ' Contact | Example Ltd ');
  assert.equal(p.isMaps, false);
  assert.equal(p.host, 'example.com');
  assert.equal(p.pageUrl, 'https://example.com/contact');
  assert.equal(p.pageTitle, 'Contact | Example Ltd');
  assert.equal(describeTab('chrome://extensions', 'x').supported, false);
  assert.equal(describeTab(undefined, undefined).supported, false);
});

test('site address normalisation', () => {
  assert.deepEqual(normalizeSiteAddress('shop.example.com'), { ok: true, origin: 'https://shop.example.com' });
  assert.deepEqual(normalizeSiteAddress(' https://shop.example.com/app/home?x=1 '), { ok: true, origin: 'https://shop.example.com' });
  assert.equal(normalizeSiteAddress('http://shop.example.com').reason, 'insecure');
  assert.equal(normalizeSiteAddress('').reason, 'empty');
  assert.equal(normalizeSiteAddress('https://user:pw@shop.example.com').reason, 'invalid');
  assert.equal(normalizeSiteAddress('https://localhost').reason, 'invalid');
  assert.equal(normalizeSiteAddress('https://10.0.0.1').reason, 'invalid');
  assert.equal(normalizeSiteAddress('javascript:alert(1)').reason, 'invalid');
  assert.equal(normalizeSiteAddress('ftp://x.example.com').reason, 'insecure');
});

test('api url builder allows only known functions', () => {
  assert.equal(apiUrl('https://a.example.com', 'capture'), 'https://a.example.com/api/method/reckon_sales_agent.api_v1_leadcapture.capture');
  assert.throws(() => apiUrl('https://a.example.com', 'frappe.client.get'));
});

test('domainOf', () => {
  assert.equal(domainOf('https://www.Example.com/x'), 'example.com');
  assert.equal(domainOf('example.com'), 'example.com');
  assert.equal(domainOf('nodots'), '');
});

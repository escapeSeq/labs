'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { toRecord, centerOf, distanceTo } = require('../server/records');

const square = {
  type: 'Feature',
  id: 'a-1',
  geometry: { type: 'Polygon', coordinates: [[[10, 60], [10.2, 60], [10.2, 60.1], [10, 60.1], [10, 60]]] },
  properties: { navn: 'Tunet', kommune: 'Lom', arkitekt: null, informasjon: 'x'.repeat(600) },
};

test('centre comes from senterpunkt when present, else from the outline', () => {
  assert.deepEqual(centerOf(square), { lat: 60.05, lon: 10.1 });
  const withPoint = { ...square, properties: { senterpunkt: { type: 'Point', coordinates: [10.11, 60.04] } } };
  assert.deepEqual(centerOf(withPoint), { lat: 60.04, lon: 10.11 });
  assert.equal(centerOf({ geometry: null, properties: {} }), null);
});

test('records drop empty values, shorten long text and leave geometry out', () => {
  const r = toRecord(square, { link: (id) => `https://x/#k/${id}` });
  assert.equal(r.id, 'a-1');
  assert.equal(r.title, 'Tunet');
  assert.equal(r.geometry_type, 'Polygon');
  assert.equal(r.web_url, 'https://x/#k/a-1');
  assert.ok(!('arkitekt' in r.properties));
  assert.ok(r.properties.informasjon.length < 500 && r.properties.informasjon.includes('truncated'));
  assert.ok(!('geometry' in r));
});

test('full, fields and geometry options', () => {
  assert.equal(toRecord(square, { full: true }).properties.informasjon.length, 600);
  assert.deepEqual(Object.keys(toRecord(square, { fields: ['kommune'] }).properties), ['kommune']);
  assert.equal(toRecord(square, { geometry: true }).geometry.type, 'Polygon');
});

test('distance is to the nearest corner or the centre', () => {
  assert.equal(distanceTo(square, 60, 10), 0);
  assert.equal(distanceTo(square, 60.05, 10.1), 0);
  const d = distanceTo(square, 60, 9.99);
  assert.ok(d > 500 && d < 600, String(d));
});

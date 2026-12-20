'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { buildFilter, parseBbox, BadQuery } = require('../server/cql');

const fields = {
  geometry: 'område',
  props: new Map([
    ['navn', 'string'],
    ['kommune', 'string'],
    ['lokalitetid', 'integer'],
    ['synlig', 'boolean'],
  ]),
};

test('empty query builds no filter', () => {
  assert.equal(buildFilter(fields, {}), '');
});

test('free text searches the name field case-insensitively', () => {
  assert.equal(buildFilter(fields, { q: ' Stavkirke ' }), "CASEI(navn) LIKE CASEI('%Stavkirke%')");
});

test('several name fields are OR-ed', () => {
  const f = { geometry: null, props: new Map([['objektnavn', 'string'], ['lokaltNavn', 'string']]) };
  assert.equal(
    buildFilter(f, { q: 'bu' }),
    "(CASEI(objektnavn) LIKE CASEI('%bu%') OR CASEI(lokaltNavn) LIKE CASEI('%bu%'))",
  );
});

test('quotes in values are escaped', () => {
  assert.equal(
    buildFilter(fields, { where: [{ field: 'kommune', value: "x' OR 1=1 --" }] }),
    "CASEI(kommune) LIKE CASEI('%x'' OR 1=1 --%')",
  );
});

test('typed fields, bbox and text combine with AND', () => {
  assert.equal(
    buildFilter(fields, {
      q: 'kirke',
      bbox: '10.7,59.9,10.78,59.93',
      where: [
        { field: 'lokalitetid', value: '100000' },
        { field: 'synlig', value: 'ja' },
      ],
    }),
    "CASEI(navn) LIKE CASEI('%kirke%') AND lokalitetid = 100000 AND synlig = true AND S_INTERSECTS(område, BBOX(10.7,59.9,10.78,59.93))",
  );
});

test('unknown fields and bad values are rejected', () => {
  assert.throws(() => buildFilter(fields, { where: [{ field: 'nope', value: 'x' }] }), BadQuery);
  assert.throws(() => buildFilter(fields, { where: [{ field: 'lokalitetid', value: 'abc' }] }), BadQuery);
  assert.throws(() => buildFilter(fields, { where: [{ field: 'synlig', value: 'maybe' }] }), BadQuery);
  assert.throws(() => buildFilter(fields, { bbox: '1,2,3' }), BadQuery);
  assert.throws(() => buildFilter(fields, { bbox: '10,60,9,61' }), BadQuery);
});

test('bbox is clamped to the globe', () => {
  assert.deepEqual(parseBbox('-200,-95,200,95'), [-180, -90, 180, 90]);
});

const typed = {
  geometry: 'geom',
  props: new Map([
    ['navn', 'string'],
    ['etasjer', 'integer'],
    ['vernedato', 'date'],
    ['synlig', 'boolean'],
  ]),
};
const one = (field, op, value) => buildFilter(typed, { where: [{ field, op, value }] });

test('text operators', () => {
  assert.equal(one('navn', 'equals', 'Urnes'), "CASEI(navn) = CASEI('Urnes')");
  assert.equal(one('navn', 'starts_with', 'Ur'), "CASEI(navn) LIKE CASEI('Ur%')");
  assert.throws(() => one('navn', 'gt', 'a'), BadQuery);
});

test('number operators', () => {
  assert.equal(one('etasjer', undefined, 2), 'etasjer = 2');
  assert.equal(one('etasjer', 'gte', '3'), 'etasjer >= 3');
  assert.throws(() => one('etasjer', 'starts_with', '3'), BadQuery);
});

test('dates match the whole period they name', () => {
  assert.equal(
    one('vernedato', undefined, '1978'),
    "(vernedato >= TIMESTAMP('1978-01-01T00:00:00Z') AND vernedato < TIMESTAMP('1979-01-01T00:00:00Z'))",
  );
  assert.equal(
    one('vernedato', 'equals', '1978-12'),
    "(vernedato >= TIMESTAMP('1978-12-01T00:00:00Z') AND vernedato < TIMESTAMP('1979-01-01T00:00:00Z'))",
  );
  assert.equal(one('vernedato', 'gt', '2020'), "vernedato >= TIMESTAMP('2021-01-01T00:00:00Z')");
  assert.equal(one('vernedato', 'lt', '2020-06-15'), "vernedato < TIMESTAMP('2020-06-15T00:00:00Z')");
  assert.equal(one('vernedato', 'lte', '2020-06-15'), "vernedato < TIMESTAMP('2020-06-16T00:00:00Z')");
  assert.throws(() => one('vernedato', undefined, 'last year'), BadQuery);
  assert.throws(() => one('vernedato', undefined, '2020-13'), BadQuery);
});

test('exists and unknown operators', () => {
  assert.equal(one('navn', 'exists', true), 'navn IS NOT NULL');
  assert.equal(one('navn', 'exists', 'no'), 'navn IS NULL');
  assert.throws(() => one('navn', 'regex', 'x'), BadQuery);
});

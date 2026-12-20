'use strict';

// Turns GeoJSON features from api.ra.no into compact records for MCP tools.
// Geometries can run to thousands of coordinates, so a record carries a
// centre point and the geometry type unless the caller asks for the outline.

const { NAME_FIELDS } = require('./cql');

const KIND_FIELDS = [
  'enkeltminneart', 'lokalitetsart', 'KulturminneEnkeltminneArt', 'bygningstype',
  'kulturmiljøkategori', 'buffersonekategori', 'sefrakFunksjon',
];
const LONG_TEXT = 400;

function titleOf(feature) {
  const p = feature.properties || {};
  for (const f of [...NAME_FIELDS, ...KIND_FIELDS]) if (p[f]) return String(p[f]);
  return null;
}

// Calls fn(lon, lat) for every position in a GeoJSON geometry.
function eachPosition(geometry, fn) {
  const walk = (c) => {
    if (typeof c[0] === 'number') fn(c[0], c[1]);
    else for (const part of c) walk(part);
  };
  if (!geometry) return;
  if (geometry.type === 'GeometryCollection') for (const g of geometry.geometries || []) eachPosition(g, fn);
  else if (geometry.coordinates) walk(geometry.coordinates);
}

const round = (n) => Number(n.toFixed(6));

function centerOf(feature) {
  const sp = feature.properties && feature.properties.senterpunkt;
  if (sp && sp.type === 'Point' && Array.isArray(sp.coordinates)) {
    return { lat: round(sp.coordinates[1]), lon: round(sp.coordinates[0]) };
  }
  let w = Infinity, s = Infinity, e = -Infinity, n = -Infinity;
  eachPosition(feature.geometry, (lon, lat) => {
    if (lon < w) w = lon;
    if (lon > e) e = lon;
    if (lat < s) s = lat;
    if (lat > n) n = lat;
  });
  return Number.isFinite(w) ? { lat: round((s + n) / 2), lon: round((w + e) / 2) } : null;
}

function haversine(lat1, lon1, lat2, lon2) {
  const rad = Math.PI / 180;
  const a =
    Math.sin(((lat2 - lat1) * rad) / 2) ** 2 +
    Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(((lon2 - lon1) * rad) / 2) ** 2;
  return 2 * 6371008.8 * Math.asin(Math.sqrt(a));
}

// Metres from a point to the nearest corner of the outline or to the centre.
// A point inside a large area can therefore still measure more than zero.
function distanceTo(feature, lat, lon) {
  let best = Infinity;
  eachPosition(feature.geometry, (x, y) => {
    const d = haversine(lat, lon, y, x);
    if (d < best) best = d;
  });
  const c = centerOf(feature);
  if (c) best = Math.min(best, haversine(lat, lon, c.lat, c.lon));
  return Number.isFinite(best) ? Math.round(best) : null;
}

// options: { fields?: string[], full?: boolean, geometry?: boolean, link?: (id) => string }
function toRecord(feature, options = {}) {
  const props = {};
  for (const [name, value] of Object.entries(feature.properties || {})) {
    if (value == null || value === '' || name === 'senterpunkt') continue;
    if (options.fields && !options.fields.includes(name)) continue;
    props[name] =
      !options.full && !options.fields && typeof value === 'string' && value.length > LONG_TEXT
        ? `${value.slice(0, LONG_TEXT)}… [truncated, use get_record for the full text]`
        : value;
  }
  const record = {
    id: feature.id,
    title: titleOf(feature),
    center: centerOf(feature),
    geometry_type: feature.geometry ? feature.geometry.type : null,
    properties: props,
  };
  if (options.link) record.web_url = options.link(feature.id);
  if (options.geometry) record.geometry = feature.geometry || null;
  return record;
}

module.exports = { toRecord, titleOf, centerOf, distanceTo, haversine };

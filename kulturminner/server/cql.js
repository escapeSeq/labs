'use strict';

// Builds CQL2 text filters for api.ra.no from the app's own, simpler query
// parameters. Every identifier is checked against the collection's known
// fields and every value is quoted here, so nothing a caller sends reaches
// the upstream filter as syntax.

// Fields tried, in order, for the free-text search and for a record's title.
const NAME_FIELDS = ['navn', 'tittel', 'objektnavn', 'lokaltNavn'];

const OPS = ['contains', 'equals', 'starts_with', 'gt', 'gte', 'lt', 'lte', 'exists'];
const COMPARE = { gt: '>', gte: '>=', lt: '<', lte: '<=' };

class BadQuery extends Error {}

function quote(value) {
  return `'${String(value).replace(/'/g, "''")}'`;
}

function like(field, pattern) {
  return `CASEI(${field}) LIKE CASEI(${quote(pattern)})`;
}

function parseBool(field, v) {
  if (/^(true|yes|ja|1)$/i.test(v)) return true;
  if (/^(false|no|nei|0)$/i.test(v)) return false;
  throw new BadQuery(`${field} must be yes or no`);
}

// A year, month, day or full timestamp, as the half-open period it covers.
function parsePeriod(field, v) {
  const m = /^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$/.exec(v);
  if (m) {
    const y = Number(m[1]);
    const mo = m[2] ? Number(m[2]) - 1 : 0;
    const d = m[3] ? Number(m[3]) : 1;
    const start = new Date(Date.UTC(y, mo, d));
    const end = m[3] ? new Date(Date.UTC(y, mo, d + 1)) : m[2] ? new Date(Date.UTC(y, mo + 1, 1)) : new Date(Date.UTC(y + 1, 0, 1));
    start.setUTCFullYear(y); // years below 100 are otherwise read as 19xx
    if (!Number.isNaN(start.getTime()) && start.getUTCMonth() === mo) return { start, end };
  } else {
    const t = new Date(v);
    if (/^\d{4}-\d{2}-\d{2}T/.test(v) && !Number.isNaN(t.getTime())) {
      return { start: t, end: new Date(t.getTime() + 1000) };
    }
  }
  throw new BadQuery(`${field} must be a date such as 1978, 1978-06 or 1978-06-09`);
}

const stamp = (date) => `TIMESTAMP('${date.toISOString().replace(/\.\d{3}Z$/, 'Z')}')`;

function clause(field, type, op, raw) {
  const v = String(raw).trim();
  if (op && !OPS.includes(op)) throw new BadQuery(`Unknown operator: ${op}`);

  if (op === 'exists') return `${field} IS ${parseBool(field, v) ? 'NOT NULL' : 'NULL'}`;

  if (type === 'integer' || type === 'number') {
    const n = Number(v.replace(',', '.'));
    if (!Number.isFinite(n)) throw new BadQuery(`${field} must be a number`);
    if (op && COMPARE[op]) return `${field} ${COMPARE[op]} ${n}`;
    if (op === 'starts_with') throw new BadQuery(`${field} is a number; starts_with does not apply`);
    return `${field} = ${n}`;
  }

  if (type === 'boolean') {
    if (op && op !== 'equals' && op !== 'contains') throw new BadQuery(`${field} is yes/no; only equals applies`);
    return `${field} = ${parseBool(field, v)}`;
  }

  if (type === 'date') {
    const { start, end } = parsePeriod(field, v);
    if (op === 'gt') return `${field} >= ${stamp(end)}`;
    if (op === 'gte') return `${field} >= ${stamp(start)}`;
    if (op === 'lt') return `${field} < ${stamp(start)}`;
    if (op === 'lte') return `${field} < ${stamp(end)}`;
    if (op === 'starts_with') throw new BadQuery(`${field} is a date; starts_with does not apply`);
    return `(${field} >= ${stamp(start)} AND ${field} < ${stamp(end)})`;
  }

  if (op && COMPARE[op]) throw new BadQuery(`${field} is text; ${op} does not apply`);
  if (op === 'equals') return `CASEI(${field}) = CASEI(${quote(v)})`;
  if (op === 'starts_with') return like(field, `${v}%`);
  return like(field, `%${v}%`);
}

function parseBbox(raw) {
  if (!raw) return null;
  const parts = (Array.isArray(raw) ? raw : String(raw).split(',')).map(Number);
  if (parts.length !== 4 || parts.some((n) => !Number.isFinite(n))) {
    throw new BadQuery('bbox must be four numbers: west,south,east,north');
  }
  let [w, s, e, n] = parts;
  w = Math.max(-180, w);
  e = Math.min(180, e);
  s = Math.max(-90, s);
  n = Math.min(90, n);
  if (w >= e || s >= n) throw new BadQuery('bbox is empty');
  return [w, s, e, n].map((v) => Number(v.toFixed(6)));
}

// fields: { geometry: 'område' | null, props: Map<name, type> }
// query:  { q, bbox, where: [{ field, op?, value }] }
function buildFilter(fields, query) {
  const clauses = [];

  const q = (query.q || '').trim();
  if (q) {
    const names = NAME_FIELDS.filter((f) => fields.props.get(f) === 'string');
    if (!names.length) throw new BadQuery('This collection has no name field to search');
    const ors = names.map((f) => like(f, `%${q}%`));
    clauses.push(ors.length > 1 ? `(${ors.join(' OR ')})` : ors[0]);
  }

  for (const { field, op, value } of query.where || []) {
    const type = fields.props.get(field);
    if (!type) throw new BadQuery(`Unknown field: ${field}`);
    if (value == null || String(value).trim() === '') continue;
    clauses.push(clause(field, type, op, value));
  }

  const bbox = parseBbox(query.bbox);
  if (bbox) {
    if (!fields.geometry) throw new BadQuery('This collection has no geometry');
    // The upstream `bbox` parameter also matches records with no geometry,
    // so the extent goes in as an explicit spatial predicate instead.
    clauses.push(`S_INTERSECTS(${fields.geometry}, BBOX(${bbox.join(',')}))`);
  }

  return clauses.join(' AND ');
}

module.exports = { buildFilter, parseBbox, BadQuery, NAME_FIELDS, OPS };

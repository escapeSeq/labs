'use strict';

const { buildFilter, BadQuery } = require('./cql');

const BASE = (process.env.RA_API_BASE || 'https://api.ra.no').replace(/\/+$/, '');
const TIMEOUT_MS = Number(process.env.RA_TIMEOUT_MS) || 25000;
const CACHE_TTL_MS = Number(process.env.CACHE_TTL_MS) || 5 * 60 * 1000;
const CACHE_MAX = 300;
const MAX_LIMIT = 500;

class UpstreamError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

// Small in-memory cache so panning back and forth, and several visitors
// looking at the same place, don't each hit api.ra.no.
const cache = new Map();

async function getJson(url, ttl = CACHE_TTL_MS) {
  const hit = cache.get(url);
  if (hit && hit.expires > Date.now()) {
    cache.delete(url);
    cache.set(url, hit);
    return hit.promise;
  }
  const promise = fetchJson(url);
  cache.set(url, { promise, expires: Date.now() + ttl });
  if (cache.size > CACHE_MAX) cache.delete(cache.keys().next().value);
  promise.catch(() => cache.delete(url));
  return promise;
}

async function fetchJson(url) {
  let res;
  try {
    res = await fetch(url, {
      headers: { accept: 'application/geo+json, application/json' },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch (err) {
    const timedOut = err.name === 'TimeoutError';
    throw new UpstreamError(
      timedOut ? 'api.ra.no took too long to answer' : 'Could not reach api.ra.no',
      timedOut ? 504 : 502,
    );
  }
  if (res.status === 404) throw new UpstreamError('Not found at api.ra.no', 404);
  if (!res.ok) {
    let detail = '';
    try {
      detail = (await res.json()).detail || '';
    } catch {
      /* not JSON */
    }
    throw new UpstreamError(`api.ra.no answered ${res.status}${detail ? `: ${detail}` : ''}`, 502);
  }
  return res.json();
}

function collectionUrl(entry) {
  return `${BASE}/${entry.dataset}/collections/${entry.collection}`;
}

// The collection's filterable fields, from its queryables document.
async function getFields(entry) {
  const doc = await getJson(`${collectionUrl(entry)}/queryables?f=json`, 6 * 60 * 60 * 1000);
  const props = new Map();
  let geometry = null;
  for (const [name, def] of Object.entries(doc.properties || {})) {
    const kind = String(def.format || def.type || '');
    if (kind.startsWith('geometry')) {
      if (!geometry) geometry = name;
    } else if (def.type === 'string' && /^date/.test(def.format || '')) {
      props.set(name, 'date');
    } else if (['string', 'integer', 'number', 'boolean'].includes(def.type)) {
      props.set(name, def.type);
    }
  }
  return { geometry, props };
}

const DAY = 24 * 60 * 60 * 1000;

// The fields results can be sorted on.
async function getSortables(entry) {
  const doc = await getJson(`${collectionUrl(entry)}/sortables?f=json`, DAY / 4);
  return Object.keys(doc.properties || {});
}

// Riksantikvaren's own description of the collection, as plain text.
async function getDescription(entry) {
  const doc = await getJson(`${collectionUrl(entry)}?f=json`, DAY / 4);
  return String(doc.description || '')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<[^>]+>/g, '')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

async function getCount(entry) {
  const doc = await getJson(`${collectionUrl(entry)}/items?f=json&limit=1`, DAY / 4);
  return doc.numberMatched ?? null;
}

async function getItems(entry, query) {
  const fields = await getFields(entry);
  const params = new URLSearchParams({ f: 'json' });
  const limit = Math.min(Math.max(parseInt(query.limit, 10) || 100, 1), MAX_LIMIT);
  const offset = Math.max(parseInt(query.offset, 10) || 0, 0);
  params.set('limit', String(limit));
  if (offset) params.set('offset', String(offset));
  const filter = buildFilter(fields, query);
  if (filter) params.set('filter', filter);
  if (query.sortBy) {
    if (!(await getSortables(entry)).includes(query.sortBy)) {
      throw new BadQuery(`Cannot sort on ${query.sortBy}`);
    }
    params.set('sortby', `${query.sortDesc ? '-' : ''}${query.sortBy}`);
  }
  const doc = await getJson(`${collectionUrl(entry)}/items?${params}`);
  return {
    numberMatched: doc.numberMatched ?? null,
    numberReturned: doc.numberReturned ?? (doc.features || []).length,
    offset,
    limit,
    features: doc.features || [],
  };
}

function getItem(entry, id) {
  return getJson(`${collectionUrl(entry)}/items/${encodeURIComponent(id)}?f=json`);
}

function sourceUrl(entry, id) {
  const base = `${collectionUrl(entry)}/items`;
  return id == null ? base : `${base}/${encodeURIComponent(id)}`;
}

module.exports = {
  getFields, getSortables, getDescription, getCount, getItems, getItem, sourceUrl, UpstreamError, BASE, MAX_LIMIT,
};

'use strict';

const path = require('path');
const express = require('express');
const helmet = require('helmet');
const compression = require('compression');
const { rateLimit } = require('express-rate-limit');

const { CATALOG, BY_KEY } = require('./catalog');
const { BadQuery, NAME_FIELDS } = require('./cql');
const ra = require('./ra');
const { mountMcp } = require('./mcp');

const app = express();
app.disable('x-powered-by');
app.set('trust proxy', 1);

app.use(
  helmet({
    contentSecurityPolicy: {
      directives: {
        defaultSrc: ["'self'"],
        scriptSrc: ["'self'"],
        styleSrc: ["'self'", "'unsafe-inline'"],
        // Map tiles and the photos attached to user-contributed entries.
        imgSrc: ["'self'", 'data:', 'https:'],
        connectSrc: ["'self'"],
      },
    },
    crossOriginEmbedderPolicy: false,
  }),
);
app.use(compression());

app.get('/healthz', (_req, res) => res.json({ ok: true }));

// Every data request ends up at api.ra.no, so keep one caller from flooding it.
const limiter = rateLimit({
  windowMs: 60 * 1000,
  limit: Number(process.env.RATE_LIMIT_PER_MINUTE) || 120,
  standardHeaders: 'draft-7',
  legacyHeaders: false,
  message: { error: 'Too many requests, slow down' },
});
app.use(['/api', '/mcp'], limiter);

mountMcp(app, express);

app.get('/api/collections', (_req, res) => {
  res.set('Cache-Control', 'public, max-age=300');
  res.json({
    source: ra.BASE,
    collections: CATALOG.map(({ key, title, localTitle, description }) => ({
      key,
      title,
      localTitle,
      description,
    })),
  });
});

function entryFor(req) {
  const entry = BY_KEY.get(req.params.key);
  if (!entry) {
    const err = new Error('Unknown collection');
    err.status = 404;
    throw err;
  }
  return entry;
}

const wrap = (fn) => (req, res, next) => fn(req, res).catch(next);

app.get(
  '/api/collections/:key/fields',
  wrap(async (req, res) => {
    const entry = entryFor(req);
    const fields = await ra.getFields(entry);
    res.set('Cache-Control', 'public, max-age=3600');
    res.json({
      hasGeometry: Boolean(fields.geometry),
      nameFields: NAME_FIELDS.filter((f) => fields.props.get(f) === 'string'),
      fields: [...fields.props].map(([name, type]) => ({ name, type })),
    });
  }),
);

// `where` is repeated: where=kommune:Oslo&where=vernetype:fredet
function parseWhere(raw) {
  const list = raw == null ? [] : Array.isArray(raw) ? raw : [raw];
  if (list.length > 10) throw new BadQuery('Too many filters');
  return list.map((item) => {
    const text = String(item);
    const cut = text.indexOf(':');
    if (cut < 1) throw new BadQuery('Each filter must look like field:value');
    return { field: text.slice(0, cut), value: text.slice(cut + 1).slice(0, 200) };
  });
}

app.get(
  '/api/collections/:key/items',
  wrap(async (req, res) => {
    const entry = entryFor(req);
    const result = await ra.getItems(entry, {
      q: String(req.query.q || '').slice(0, 200),
      bbox: req.query.bbox ? String(req.query.bbox) : '',
      where: parseWhere(req.query.where),
      limit: req.query.limit,
      offset: req.query.offset,
    });
    res.set('Cache-Control', 'public, max-age=120');
    res.json(result);
  }),
);

app.get(
  '/api/collections/:key/items/:id',
  wrap(async (req, res) => {
    const entry = entryFor(req);
    const feature = await ra.getItem(entry, req.params.id);
    res.set('Cache-Control', 'public, max-age=120');
    res.json({ feature, source: ra.sourceUrl(entry, req.params.id) });
  }),
);

app.use('/api', (_req, res) => res.status(404).json({ error: 'Not found' }));

app.use(
  '/vendor/leaflet',
  express.static(path.dirname(require.resolve('leaflet/dist/leaflet.js')), { maxAge: '7d' }),
);
app.use(express.static(path.join(__dirname, '..', 'public'), { maxAge: '5m' }));

// eslint-disable-next-line no-unused-vars
app.use((err, _req, res, _next) => {
  if (err instanceof BadQuery) return res.status(400).json({ error: err.message });
  if (err instanceof ra.UpstreamError) return res.status(err.status).json({ error: err.message });
  if (err.status === 404) return res.status(404).json({ error: err.message });
  console.error(err);
  res.status(500).json({ error: 'Something went wrong' });
});

if (require.main === module) {
  const port = Number(process.env.PORT) || 3000;
  app.listen(port, () => console.log(`kulturminner listening on :${port}`));
}

module.exports = app;

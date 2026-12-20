'use strict';

// MCP interface: the same heritage data the web page shows, as retrieval
// tools for AI assistants. Served statelessly over Streamable HTTP at /mcp.

const { McpServer } = require('@modelcontextprotocol/sdk/server/mcp.js');
const { StreamableHTTPServerTransport } = require('@modelcontextprotocol/sdk/server/streamableHttp.js');
const { z } = require('zod');

const { CATALOG, BY_KEY } = require('./catalog');
const { BadQuery, NAME_FIELDS, OPS } = require('./cql');
const ra = require('./ra');
const { toRecord, distanceTo } = require('./records');
const { version } = require('../package.json');

const KEYS = CATALOG.map((c) => c.key);
const MAX_RESULTS = 100;

const INSTRUCTIONS = `Read-only access to Norway's registered cultural heritage: open data from Riksantikvaren (the Directorate for Cultural Heritage) at api.ra.no, licensed NLOD. Credit "Riksantikvaren" when you use it.

Start with list_collections. Field names and most values are Norwegian and differ between collections, so call describe_collection before filtering, and sample_field_values to learn which values a field takes (for example vernetype or datering). Then use search_records, find_nearby, count_records and get_record. Coordinates are WGS84 latitude and longitude. Records with restricted access are not in the data.`;

const collection = z.enum(KEYS).describe('Collection key, from list_collections');
const text = z
  .string()
  .max(200)
  .optional()
  .describe('Case-insensitive text to find in the record name. Not available in collections without a name field');
const filters = z
  .array(
    z.object({
      field: z.string().describe('Field name exactly as describe_collection lists it'),
      op: z
        .enum(OPS)
        .optional()
        .describe(
          'contains (default for text), equals, starts_with: case-insensitive text match. gt, gte, lt, lte: numbers and dates. exists: value true/false keeps records where the field is set/empty. Dates accept 1978, 1978-06 or 1978-06-09 and match the whole period',
        ),
      value: z.union([z.string(), z.number(), z.boolean()]).describe('Value to compare with'),
    }),
  )
  .max(10)
  .optional()
  .describe('Conditions that must all hold');
const bbox = z
  .array(z.number())
  .length(4)
  .optional()
  .describe('Bounding box [west, south, east, north] in degrees; keeps records whose geometry intersects it');
const includeGeometry = z
  .boolean()
  .optional()
  .describe('Include the full GeoJSON geometry. Off by default: outlines can be very large, and every record already has a centre point');

function entryOf(key) {
  return BY_KEY.get(key);
}

function ok(data) {
  return { content: [{ type: 'text', text: JSON.stringify(data) }] };
}

// Tool problems the caller can fix come back as tool errors, not protocol errors.
function guard(fn) {
  return async (args) => {
    try {
      return ok(await fn(args));
    } catch (err) {
      if (err instanceof BadQuery || err instanceof ra.UpstreamError) {
        return { isError: true, content: [{ type: 'text', text: err.message }] };
      }
      console.error(err);
      return { isError: true, content: [{ type: 'text', text: 'Unexpected error while reading api.ra.no' }] };
    }
  };
}

const READ_ONLY = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true };

function buildServer(baseUrl) {
  const server = new McpServer({ name: 'kulturminner', version }, { instructions: INSTRUCTIONS });
  const linker = (key) => (id) => `${baseUrl}/#${key}/${encodeURIComponent(id)}`;

  server.registerTool(
    'list_collections',
    {
      title: 'List collections',
      description:
        'Lists the heritage collections available, with what each holds and how many records it has. Call this first to choose a collection.',
      inputSchema: {},
      annotations: READ_ONLY,
    },
    guard(async () => ({
      source: 'https://api.ra.no (Riksantikvaren, NLOD licence)',
      collections: await Promise.all(
        CATALOG.map(async (c) => ({
          collection: c.key,
          title: c.title,
          norwegian_title: c.localTitle,
          description: c.description,
          records: await ra.getCount(c).catch(() => null),
        })),
      ),
    })),
  );

  server.registerTool(
    'describe_collection',
    {
      title: 'Describe a collection',
      description:
        "Describes one collection: Riksantikvaren's own explanation of it, every field you can filter on with its type, the fields you can sort on, the record count and one example record. Call this before filtering, because field names differ between collections.",
      inputSchema: { collection },
      annotations: READ_ONLY,
    },
    guard(async ({ collection: key }) => {
      const entry = entryOf(key);
      const [fields, sortable, description, records, sample] = await Promise.all([
        ra.getFields(entry),
        ra.getSortables(entry).catch(() => []),
        ra.getDescription(entry).catch(() => ''),
        ra.getCount(entry).catch(() => null),
        ra.getItems(entry, { limit: 1 }).catch(() => ({ features: [] })),
      ]);
      return {
        collection: key,
        title: entry.title,
        norwegian_title: entry.localTitle,
        description: entry.description,
        description_from_source: description || null,
        records,
        has_geometry: Boolean(fields.geometry),
        text_search_fields: NAME_FIELDS.filter((f) => fields.props.get(f) === 'string'),
        fields: [...fields.props].map(([name, type]) => ({ name, type })),
        sortable_fields: sortable,
        example_record: sample.features[0] ? toRecord(sample.features[0], { link: linker(key) }) : null,
      };
    }),
  );

  server.registerTool(
    'search_records',
    {
      title: 'Search records',
      description:
        'Searches one collection by name text, field conditions and/or a bounding box, with sorting and paging. Returns compact records: id, title, centre point, properties (long texts shortened) and a link to the record on the map. Use get_record for the full text of one record.',
      inputSchema: {
        collection,
        text,
        filters,
        bbox,
        sort_by: z.string().optional().describe('Field to sort on, from sortable_fields in describe_collection'),
        sort_descending: z.boolean().optional().describe('Sort from highest to lowest'),
        fields: z
          .array(z.string())
          .max(40)
          .optional()
          .describe('Return only these properties, untruncated. Omit for all properties that have a value'),
        include_geometry: includeGeometry,
        limit: z.number().int().min(1).max(MAX_RESULTS).optional().describe('Records to return, default 20'),
        offset: z.number().int().min(0).optional().describe('Records to skip, for paging'),
      },
      annotations: READ_ONLY,
    },
    guard(async (a) => {
      const entry = entryOf(a.collection);
      const result = await ra.getItems(entry, {
        q: a.text,
        where: a.filters,
        bbox: a.bbox,
        sortBy: a.sort_by,
        sortDesc: a.sort_descending,
        limit: a.limit || 20,
        offset: a.offset || 0,
      });
      const end = result.offset + result.features.length;
      const total = result.numberMatched;
      return {
        collection: a.collection,
        total_matching: total,
        returned: result.features.length,
        offset: result.offset,
        next_offset: result.features.length && (total == null || end < total) ? end : null,
        records: result.features.map((f) =>
          toRecord(f, { fields: a.fields, geometry: a.include_geometry, link: linker(a.collection) }),
        ),
      };
    }),
  );

  server.registerTool(
    'find_nearby',
    {
      title: 'Find records near a point',
      description:
        'Finds records around a latitude/longitude, nearest first, with the distance in metres. Distance is measured to the nearest corner of the outline or to the centre, so it is approximate for large areas. Optionally narrow by name text or field conditions.',
      inputSchema: {
        collection: collection.default('kulturminner'),
        latitude: z.number().min(-90).max(90),
        longitude: z.number().min(-180).max(180),
        radius_m: z.number().min(1).max(50000).optional().describe('Search radius in metres, default 500'),
        text,
        filters,
        include_geometry: includeGeometry,
        limit: z.number().int().min(1).max(MAX_RESULTS).optional().describe('Records to return, default 20'),
      },
      annotations: READ_ONLY,
    },
    guard(async (a) => {
      const entry = entryOf(a.collection);
      const radius = a.radius_m || 500;
      const dLat = radius / 111320;
      const dLon = radius / (111320 * Math.max(Math.cos((a.latitude * Math.PI) / 180), 0.01));
      const result = await ra.getItems(entry, {
        q: a.text,
        where: a.filters,
        bbox: [a.longitude - dLon, a.latitude - dLat, a.longitude + dLon, a.latitude + dLat],
        limit: ra.MAX_LIMIT,
      });
      const within = result.features
        .map((f) => ({ f, d: distanceTo(f, a.latitude, a.longitude) }))
        .filter((x) => x.d != null && x.d <= radius)
        .sort((x, y) => x.d - y.d);
      const limit = a.limit || 20;
      const out = {
        collection: a.collection,
        within_radius: within.length,
        returned: Math.min(within.length, limit),
        records: within.slice(0, limit).map(({ f, d }) => ({
          distance_m: d,
          ...toRecord(f, { geometry: a.include_geometry, link: linker(a.collection) }),
        })),
      };
      if (result.numberMatched != null && result.numberMatched > result.features.length) {
        out.note = `Only ${result.features.length} of the ${result.numberMatched} records in this area were examined, so nearer ones may be missing. Use a smaller radius or add filters.`;
      }
      return out;
    }),
  );

  server.registerTool(
    'get_record',
    {
      title: 'Get one record',
      description:
        'Returns one record in full by its id: every property with untruncated text, photos where the collection has them, the centre point and a link to the record on the map.',
      inputSchema: {
        collection,
        id: z.union([z.string(), z.number()]).describe('Record id, as returned by search_records or find_nearby'),
        include_geometry: includeGeometry,
      },
      annotations: READ_ONLY,
    },
    guard(async (a) => {
      const entry = entryOf(a.collection);
      const feature = await ra.getItem(entry, a.id);
      return {
        collection: a.collection,
        ...toRecord(feature, { full: true, geometry: a.include_geometry, link: linker(a.collection) }),
        source_url: ra.sourceUrl(entry, a.id),
      };
    }),
  );

  server.registerTool(
    'count_records',
    {
      title: 'Count records',
      description:
        'Counts the records in a collection that match name text, field conditions and/or a bounding box, without returning them. Use it for "how many" questions and to size a search before paging through it.',
      inputSchema: { collection, text, filters, bbox },
      annotations: READ_ONLY,
    },
    guard(async (a) => {
      const entry = entryOf(a.collection);
      const result = await ra.getItems(entry, { q: a.text, where: a.filters, bbox: a.bbox, limit: 1 });
      return { collection: a.collection, total_matching: result.numberMatched };
    }),
  );

  server.registerTool(
    'sample_field_values',
    {
      title: 'Sample the values of a field',
      description:
        'Shows which values a field takes, with how often each occurs in a sample of up to 500 matching records spread across the result. Use it to learn the exact spelling of categories (for example vernetype, datering or enkeltminneart) before filtering. The counts describe the sample, not the whole collection; rare values can be absent.',
      inputSchema: {
        collection,
        field: z.string().describe('Field name exactly as describe_collection lists it'),
        text,
        filters,
        bbox,
      },
      annotations: READ_ONLY,
    },
    guard(async (a) => {
      const entry = entryOf(a.collection);
      const fields = await ra.getFields(entry);
      if (!fields.props.has(a.field)) throw new BadQuery(`Unknown field: ${a.field}`);
      const query = { q: a.text, where: a.filters, bbox: a.bbox };
      const total = (await ra.getItems(entry, { ...query, limit: 1 })).numberMatched;
      // Records come back in id order, so a large result is sampled in five
      // slices spread from the first record to the last, not just its start.
      const SLICES = 5;
      const size = ra.MAX_LIMIT / SLICES;
      const pages =
        total == null || total <= ra.MAX_LIMIT
          ? [ra.getItems(entry, { ...query, limit: ra.MAX_LIMIT })]
          : Array.from({ length: SLICES }, (_, i) =>
              ra.getItems(entry, { ...query, limit: size, offset: Math.floor((i * (total - size)) / (SLICES - 1)) }),
            );
      const features = (await Promise.all(pages)).flatMap((page) => page.features);
      const tally = new Map();
      let empty = 0;
      for (const f of features) {
        const v = (f.properties || {})[a.field];
        if (v == null || v === '') empty += 1;
        else tally.set(String(v), (tally.get(String(v)) || 0) + 1);
      }
      const values = [...tally].sort((x, y) => y[1] - x[1]);
      return {
        collection: a.collection,
        field: a.field,
        sampled_records: features.length,
        total_matching: total,
        records_without_value: empty,
        distinct_values_in_sample: values.length,
        values: values.slice(0, 60).map(([value, count]) => ({ value, count })),
      };
    }),
  );

  return server;
}

const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'POST, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type, Accept, Authorization, Mcp-Protocol-Version, Mcp-Session-Id',
  'Access-Control-Max-Age': '86400',
};

function mountMcp(app, express) {
  app.use('/mcp', (req, res, next) => {
    res.set(CORS);
    if (req.method === 'OPTIONS') return res.sendStatus(204);
    next();
  });

  app.post('/mcp', express.json({ limit: '1mb' }), async (req, res) => {
    // Stateless: every request gets its own server and transport.
    const server = buildServer(`${req.protocol}://${req.get('host')}`);
    const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
    res.on('close', () => {
      transport.close();
      server.close();
    });
    try {
      await server.connect(transport);
      await transport.handleRequest(req, res, req.body);
    } catch (err) {
      console.error(err);
      if (!res.headersSent) {
        res.status(500).json({ jsonrpc: '2.0', error: { code: -32603, message: 'Internal server error' }, id: null });
      }
    }
  });

  // No server-to-client stream and no sessions to end.
  app.all('/mcp', (_req, res) => {
    res.set('Allow', 'POST, OPTIONS');
    res.status(405).json({ jsonrpc: '2.0', error: { code: -32000, message: 'Use POST for MCP requests' }, id: null });
  });
}

module.exports = { mountMcp, buildServer };

const { Client } = require('@modelcontextprotocol/sdk/client/index.js');
const { StreamableHTTPClientTransport } = require('@modelcontextprotocol/sdk/client/streamableHttp.js');
(async () => {
  const url = process.argv[2];
  const client = new Client({ name: 'check', version: '1.0.0' });
  await client.connect(new StreamableHTTPClientTransport(new URL(url)));
  console.log('server:', client.getServerVersion(), '| instructions', (client.getInstructions() || '').length, 'chars');
  const { tools } = await client.listTools();
  console.log('tools:', tools.map((t) => t.name).join(', '));
  const call = async (name, args, show) => {
    const t0 = Date.now();
    const r = await client.callTool({ name, arguments: args });
    const text = r.content[0].text;
    let out = text;
    if (!r.isError) { const d = JSON.parse(text); out = show ? show(d) : text; }
    console.log(`\n## ${name} ${JSON.stringify(args)} [${Date.now() - t0}ms, ${text.length} chars${r.isError ? ', ERROR' : ''}]\n  `, typeof out === 'string' ? out.slice(0, 700) : JSON.stringify(out).slice(0, 700));
  };
  await call('list_collections', {}, (d) => d.collections.map((c) => `${c.collection}:${c.records}`));
  await call('describe_collection', { collection: 'kulturminner' }, (d) => ({ n: d.records, f: d.fields.length, dates: d.fields.filter((f) => f.type === 'date').map((f) => f.name), sort: d.sortable_fields.length, text: d.text_search_fields, src: d.description_from_source.slice(0, 80), ex: d.example_record.title }));
  await call('search_records', { collection: 'kulturminner', text: 'stavkirke', filters: [{ field: 'kommune', op: 'equals', value: 'lom' }] });
  await call('search_records', { collection: 'kulturminner', filters: [{ field: 'vernedato', op: 'gte', value: '2024' }, { field: 'kommune', value: 'Oslo' }], sort_by: 'vernedato', sort_descending: true, fields: ['navn', 'vernedato', 'vernetype'], limit: 3 });
  await call('search_records', { collection: 'fredabygninger', bbox: [10.70, 59.90, 10.78, 59.93], limit: 2, include_geometry: true }, (d) => ({ total: d.total_matching, next: d.next_offset, first: d.records[0] }));
  await call('find_nearby', { latitude: 59.9075, longitude: 10.7386, radius_m: 300, limit: 5 }, (d) => ({ within: d.within_radius, note: d.note, recs: d.records.map((r) => [r.distance_m, r.title]) }));
  await call('find_nearby', { collection: 'verdensarv', latitude: 60.3975, longitude: 5.3245, radius_m: 2000 }, (d) => d.records.map((r) => [r.distance_m, r.title]));
  await call('get_record', { collection: 'kulturminner', id: '100000-1' });
  await call('get_record', { collection: 'sefrak', id: 473116 }, (d) => ({ id: d.id, title: d.title, center: d.center, n: Object.keys(d.properties).length }));
  await call('count_records', { collection: 'kulturminner', filters: [{ field: 'vernetype', value: 'Automatisk fredet' }, { field: 'fylke', op: 'equals', value: 'Innlandet' }] });
  await call('sample_field_values', { collection: 'kulturminner', field: 'vernetype' }, (d) => ({ sampled: d.sampled_records, total: d.total_matching, values: d.values.slice(0, 12) }));
  await call('search_records', { collection: 'kulturminner', filters: [{ field: 'bogus', value: 'x' }] });
  await call('search_records', { collection: 'sikringssoner', text: 'x' });
  await call('get_record', { collection: 'kulturminner', id: 'nope' });
  await client.close();
})().catch((e) => { console.error('FAILED', e); process.exit(1); });

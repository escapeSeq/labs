/* global L */
(() => {
  'use strict';

  const PAGE = 200;
  const TITLE_FIELDS = ['navn', 'tittel', 'objektnavn', 'lokaltNavn'];
  const KIND_FIELDS = [
    'enkeltminneart', 'lokalitetsart', 'KulturminneEnkeltminneArt', 'bygningstype',
    'kulturmiljøkategori', 'buffersonekategori', 'sefrakFunksjon',
  ];
  const BADGE_FIELDS = ['vernetype', 'datering', 'kulturminneDatering', 'tidsangivelse', 'kommune', 'fylke'];
  const DESC_FIELDS = ['informasjon', 'beskrivelse'];
  const HIDDEN_FIELDS = new Set([...TITLE_FIELDS, ...DESC_FIELDS, 'senterpunkt', 'kulturminnesøk', 'bilder']);

  const $ = (id) => document.getElementById(id);
  const el = {
    collection: $('collection'), desc: $('collection-desc'), form: $('search-form'),
    q: $('q'), qField: $('q-field'), filters: $('filters'), addFilter: $('add-filter'),
    inview: $('inview'), inviewField: $('inview-field'), status: $('status'),
    results: $('results'), more: $('more'), searchView: $('search-view'),
    detailView: $('detail-view'), detail: $('detail'), back: $('back'),
  };

  const state = {
    collections: [], key: null, fields: null,
    features: [], matched: null, loading: false, request: 0, controller: null,
    selected: null, selectedId: null, layers: new Map(),
  };

  // ---------- map ----------
  const map = L.map('map', { zoomControl: true, preferCanvas: true }).setView([59.9127, 10.7461], 15);
  const topo = L.tileLayer(
    'https://cache.kartverket.no/v1/wmts/1.0.0/topo/default/webmercator/{z}/{y}/{x}.png',
    { maxZoom: 18, attribution: '&copy; <a href="https://www.kartverket.no/">Kartverket</a>' },
  ).addTo(map);
  const osm = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  });
  L.control.layers({ 'Kartverket topo': topo, OpenStreetMap: osm }, null, { position: 'topright' }).addTo(map);
  L.control.scale({ imperial: false }).addTo(map);

  const STYLE = { color: '#1f5f5b', weight: 2, fillColor: '#1f5f5b', fillOpacity: 0.22, radius: 6 };
  const STYLE_ACTIVE = { color: '#c2410c', weight: 3, fillColor: '#f97316', fillOpacity: 0.45, radius: 8 };
  const featureLayer = L.geoJSON(null, {
    style: () => STYLE,
    pointToLayer: (_f, latlng) => L.circleMarker(latlng, STYLE),
    onEachFeature: (feature, layer) => {
      state.layers.set(String(feature.id), layer);
      layer.bindTooltip(titleOf(feature), { sticky: true });
      layer.on('click', (e) => { L.DomEvent.stopPropagation(e); select(feature, { pan: false }); });
    },
  }).addTo(map);

  // ---------- helpers ----------
  async function api(path, signal) {
    const res = await fetch(path, { signal });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.error || `Request failed (${res.status})`);
    return body;
  }

  const fmt = new Intl.NumberFormat('en-GB');

  function titleOf(feature) {
    const p = feature.properties || {};
    for (const f of TITLE_FIELDS) if (p[f]) return String(p[f]);
    for (const f of KIND_FIELDS) if (p[f]) return String(p[f]);
    return `${currentCollection().localTitle} ${feature.id}`;
  }

  function subtitleOf(feature) {
    const p = feature.properties || {};
    const title = titleOf(feature);
    const parts = [];
    for (const f of KIND_FIELDS) if (p[f] && p[f] !== title) { parts.push(p[f]); break; }
    if (p.vernetype) parts.push(p.vernetype);
    if (p.kommune) parts.push(p.kommune);
    return parts.join(' · ');
  }

  // "førsteDigitaliseringsdato" -> "Første digitaliseringsdato"
  function label(name) {
    const spaced = name.replace(/_/g, ' ').replace(/([a-zæøå0-9])([A-ZÆØÅ])/g, '$1 $2').toLowerCase();
    return spaced.charAt(0).toUpperCase() + spaced.slice(1);
  }

  function display(value) {
    if (value === true) return 'Yes';
    if (value === false) return 'No';
    if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}T[\d:.]+Z?$/.test(value)) {
      const d = new Date(value);
      if (!Number.isNaN(d.getTime())) {
        return d.toLocaleDateString('en-GB', { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' });
      }
    }
    if (typeof value === 'object') return JSON.stringify(value);
    return String(value);
  }

  const isUrl = (v) => typeof v === 'string' && /^https?:\/\/\S+$/.test(v);

  function node(tag, attrs = {}, ...children) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === 'class') n.className = v;
      else if (k === 'text') n.textContent = v;
      else n.setAttribute(k, v);
    }
    n.append(...children);
    return n;
  }

  const currentCollection = () => state.collections.find((c) => c.key === state.key);

  // ---------- filters ----------
  function addFilterRow(field = '', value = '') {
    if (!state.fields) return;
    const select = node('select', { 'aria-label': 'Field' });
    for (const f of state.fields.fields) {
      select.append(node('option', { value: f.name, text: label(f.name) }));
    }
    if (field) select.value = field;
    else if (state.fields.fields.some((f) => f.name === 'kommune')) select.value = 'kommune';
    const input = node('input', { type: 'text', 'aria-label': 'Value', maxlength: '200' });
    input.value = value;
    const setHint = () => {
      const type = (state.fields.fields.find((f) => f.name === select.value) || {}).type;
      input.placeholder = { boolean: 'yes or no', integer: 'number', number: 'number', date: 'year or date, e.g. 1978' }[type] || 'contains…';
    };
    select.addEventListener('change', setHint);
    setHint();
    const remove = node('button', { type: 'button', 'aria-label': 'Remove filter', title: 'Remove filter', text: '×' });
    const row = node('div', { class: 'filter' }, select, input, remove);
    remove.addEventListener('click', () => { row.remove(); search(); });
    el.filters.append(row);
    input.focus();
  }

  function readFilters() {
    return [...el.filters.querySelectorAll('.filter')]
      .map((row) => ({ field: row.querySelector('select').value, value: row.querySelector('input').value.trim() }))
      .filter((f) => f.value);
  }

  // ---------- search ----------
  function buildQuery(offset) {
    const params = new URLSearchParams({ limit: String(PAGE) });
    if (offset) params.set('offset', String(offset));
    const q = el.q.value.trim();
    if (q && !el.qField.hidden) params.set('q', q);
    for (const f of readFilters()) params.append('where', `${f.field}:${f.value}`);
    if (el.inview.checked && state.fields.hasGeometry) {
      const b = map.getBounds();
      params.set('bbox', [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()].map((n) => n.toFixed(5)).join(','));
    }
    return params;
  }

  async function search({ append = false } = {}) {
    if (!state.fields) return;
    const request = ++state.request;
    if (state.controller) state.controller.abort();
    state.controller = new AbortController();
    const offset = append ? state.features.length : 0;
    setStatus(append ? 'Loading more…' : 'Searching…');
    el.more.hidden = true;
    try {
      const data = await api(`/api/collections/${state.key}/items?${buildQuery(offset)}`, state.controller.signal);
      if (request !== state.request) return;
      if (!append) {
        state.features = [];
        state.layers.clear();
        featureLayer.clearLayers();
        el.results.replaceChildren();
      }
      const known = new Set(state.features.map((f) => String(f.id)));
      const fresh = data.features.filter((f) => !known.has(String(f.id)));
      state.features.push(...fresh);
      state.matched = data.numberMatched;
      featureLayer.addData(fresh.filter((f) => f.geometry));
      for (const f of fresh) el.results.append(resultItem(f));
      drawSelected();
      highlight();
      const total = state.matched ?? state.features.length;
      el.more.hidden = data.features.length < data.limit || state.features.length >= total;
      renderStatus();
      if (!append && !el.inview.checked && featureLayer.getLayers().length) {
        map.fitBounds(featureLayer.getBounds(), { padding: [40, 40], maxZoom: 16 });
      }
    } catch (err) {
      if (err.name === 'AbortError') return;
      setStatus(err.message, true);
    }
  }

  function renderStatus() {
    const shown = state.features.length;
    const total = state.matched ?? shown;
    const where = el.inview.checked && state.fields.hasGeometry ? ' in this map view' : '';
    el.status.className = 'status';
    if (!shown) {
      el.status.textContent = `Nothing found${where}. ${where ? 'Zoom out, move the map or untick “Only within the map view”.' : 'Try a broader search.'}`;
      return;
    }
    el.status.replaceChildren(
      node('strong', { text: fmt.format(shown) }),
      shown < total ? ` of ${fmt.format(total)} shown${where}. Zoom in or add a filter to narrow it down.` : ` found${where}.`,
    );
  }

  function setStatus(text, error = false) {
    el.status.className = error ? 'status error' : 'status';
    el.status.textContent = text;
  }

  function resultItem(feature) {
    const id = String(feature.id);
    const button = node('button', { type: 'button', class: 'result', 'data-id': id },
      node('div', { class: 'title', text: titleOf(feature) }));
    const sub = subtitleOf(feature);
    if (sub) button.append(node('div', { class: 'sub', text: sub }));
    if (!feature.geometry) button.append(node('div', { class: 'nogeo', text: 'No map position' }));
    button.addEventListener('click', () => select(feature, { pan: true }));
    button.addEventListener('mouseenter', () => paint(id, true));
    button.addEventListener('mouseleave', () => paint(id, id === state.selectedId));
    return node('li', {}, button);
  }

  function paint(id, active) {
    const layer = state.layers.get(id);
    if (!layer) return;
    layer.setStyle(active ? STYLE_ACTIVE : STYLE);
    if (layer.setRadius) layer.setRadius((active ? STYLE_ACTIVE : STYLE).radius);
    if (active && layer.bringToFront) layer.bringToFront();
  }

  // The open record stays on the map even when it isn't among the loaded results.
  function drawSelected() {
    const f = state.selected;
    if (f && f.geometry && !state.layers.has(String(f.id))) featureLayer.addData(f);
  }

  function highlight() {
    for (const id of state.layers.keys()) paint(id, id === state.selectedId);
  }

  // ---------- detail ----------
  function select(feature, { pan }) {
    state.selected = feature;
    state.selectedId = String(feature.id);
    drawSelected();
    highlight();
    renderDetail(feature);
    el.searchView.hidden = true;
    el.detailView.hidden = false;
    el.detailView.scrollTop = 0;
    history.replaceState(null, '', `#${state.key}/${encodeURIComponent(feature.id)}`);
    if (pan && feature.geometry) {
      const bounds = L.geoJSON(feature).getBounds();
      // Fitting would move the map and trigger a new in-view search; only
      // move when the feature isn't already comfortably visible.
      if (!map.getBounds().contains(bounds)) map.fitBounds(bounds, { padding: [60, 60], maxZoom: 17 });
    }
  }

  function closeDetail() {
    state.selected = null;
    state.selectedId = null;
    highlight();
    el.detailView.hidden = true;
    el.searchView.hidden = false;
    history.replaceState(null, '', location.pathname + location.search);
  }

  function renderDetail(feature) {
    const p = feature.properties || {};
    const c = currentCollection();
    const out = [node('h2', { text: titleOf(feature) })];

    const badges = node('div', { class: 'badges' }, node('span', { class: 'badge', text: c.title }));
    const seen = new Set([titleOf(feature)]);
    for (const f of [...KIND_FIELDS, ...BADGE_FIELDS]) {
      if (!p[f] || seen.has(p[f])) continue;
      seen.add(p[f]);
      badges.append(node('span', { class: 'badge', text: display(p[f]) }));
    }
    out.push(badges);

    for (const f of DESC_FIELDS) if (p[f]) out.push(node('p', { class: 'desc', text: String(p[f]).trim() }));

    if (Array.isArray(p.bilder) && p.bilder.length) {
      const photos = node('div', { class: 'photos' });
      for (const b of p.bilder.slice(0, 6)) {
        if (!isUrl(b.url)) continue;
        const caption = [b.beskrivelse, b.fotograf && `Photo: ${b.fotograf}`, b.lisens].filter(Boolean).join(' · ');
        photos.append(node('figure', {},
          node('img', { src: b.url, alt: b.beskrivelse || titleOf(feature), loading: 'lazy' }),
          node('figcaption', { text: caption })));
      }
      out.push(photos);
    }

    const links = node('div', { class: 'links' });
    const rows = node('tbody');
    for (const [name, value] of Object.entries(p)) {
      if (value == null || value === '') continue;
      if (isUrl(value)) {
        links.append(node('a', { href: value, target: '_blank', rel: 'noopener', text: `${label(name.replace(/^link/i, ''))} ↗` }));
      } else if (!HIDDEN_FIELDS.has(name)) {
        rows.append(node('tr', {}, node('th', { scope: 'row', text: label(name) }), node('td', { text: display(value) })));
      }
    }
    rows.append(node('tr', {}, node('th', { scope: 'row', text: 'Id' }), node('td', { text: String(feature.id) })));
    links.append(node('a', {
      href: `/api/collections/${state.key}/items/${encodeURIComponent(feature.id)}`,
      target: '_blank', rel: 'noopener', text: 'Raw JSON ↗',
    }));
    out.push(links, node('table', { class: 'props' }, rows));
    el.detail.replaceChildren(...out);
  }

  // ---------- collection switching ----------
  async function setCollection(key, { runSearch = true } = {}) {
    state.key = key;
    state.fields = null;
    el.collection.value = key;
    const c = currentCollection();
    el.desc.textContent = `${c.localTitle} – ${c.description}`;
    el.filters.replaceChildren();
    closeDetail();
    setStatus('Loading…');
    try {
      state.fields = await api(`/api/collections/${key}/fields`);
    } catch (err) {
      setStatus(err.message, true);
      return;
    }
    if (state.key !== key) return;
    el.qField.hidden = !state.fields.nameFields.length;
    el.inviewField.hidden = !state.fields.hasGeometry;
    if (runSearch) await search();
  }

  // ---------- events ----------
  el.collection.addEventListener('change', () => setCollection(el.collection.value));
  el.form.addEventListener('submit', (e) => { e.preventDefault(); search(); });
  el.addFilter.addEventListener('click', () => addFilterRow());
  el.inview.addEventListener('change', () => search());
  el.more.addEventListener('click', () => search({ append: true }));
  el.back.addEventListener('click', closeDetail);

  let moveTimer;
  map.on('moveend', () => {
    if (!el.inview.checked || !state.fields || !state.fields.hasGeometry) return;
    clearTimeout(moveTimer);
    moveTimer = setTimeout(() => search(), 350);
  });

  // ---------- start ----------
  async function start() {
    try {
      const data = await api('/api/collections');
      state.collections = data.collections;
    } catch (err) {
      setStatus(err.message, true);
      return;
    }
    for (const c of state.collections) {
      el.collection.append(node('option', { value: c.key, text: `${c.title} (${c.localTitle})` }));
    }

    // A shared link looks like #<collection>/<id>.
    const [hashKey, hashId] = decodeURIComponent(location.hash.slice(1)).split(/\/(.*)/);
    if (hashId && state.collections.some((c) => c.key === hashKey)) {
      await setCollection(hashKey, { runSearch: false });
      try {
        const { feature } = await api(`/api/collections/${hashKey}/items/${encodeURIComponent(hashId)}`);
        if (feature.geometry) {
          map.fitBounds(L.geoJSON(feature).getBounds(), { padding: [60, 60], maxZoom: 17, animate: false });
        }
        await search();
        select(feature, { pan: false });
        return;
      } catch {
        /* fall through to a normal start */
      }
      await search();
      return;
    }
    await setCollection(state.collections[0].key);
  }

  start();
})();

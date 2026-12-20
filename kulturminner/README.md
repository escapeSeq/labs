# Kulturminner

A map and search explorer for Norway's registered cultural heritage. It reads the open data that Riksantikvaren (the Directorate for Cultural Heritage) publishes at [api.ra.no](https://api.ra.no) under the [NLOD](https://data.norge.no/nlod) licence.

It is a standalone project: it does not sit behind the labs proxy and needs no login, since the data is public. It runs at [kulturminner-production.up.railway.app](https://kulturminner-production.up.railway.app).

## What it does

- Shows the records inside the current map view, and reloads as you pan and zoom.
- Searches by name across all of Norway (untick "Only within the map view").
- Filters on any field the dataset supports, for example `kommune`, `vernetype` or `datering`.
- Opens a record with its description, protection status, dating, photos and links to Askeladden and Kulturminnesøk.
- Gives every record a shareable link (`/#<dataset>/<id>`).

Twelve collections are available, including heritage sites, localities, individual monuments, protected buildings, SEFRAK buildings, cultural environments and World Heritage areas. The list is in [`server/catalog.js`](server/catalog.js).

## How it works

A small Express server serves the page and proxies api.ra.no, which is an OGC API Features service:

| Route | Purpose |
| --- | --- |
| `GET /api/collections` | The collections the app offers |
| `GET /api/collections/:key/fields` | The fields a collection can be filtered on |
| `GET /api/collections/:key/items` | Search: `q`, `bbox`, repeated `where=field:value`, `limit`, `offset` |
| `GET /api/collections/:key/items/:id` | One record |
| `POST /mcp` | MCP server, see below |
| `GET /healthz` | Health check |

The server turns those parameters into a CQL2 filter ([`server/cql.js`](server/cql.js)). The map extent is sent as `S_INTERSECTS(<geometry>, BBOX(...))` rather than the upstream `bbox` parameter, because that one also returns records that have no geometry. Answers are cached in memory for five minutes.

## MCP server

The same data is available to AI assistants through a [Model Context Protocol](https://modelcontextprotocol.io) server at `/mcp` (Streamable HTTP, stateless, no login). Add `https://<host>/mcp` as a remote MCP server or custom connector in your client.

| Tool | Purpose |
| --- | --- |
| `list_collections` | The collections, what each holds and its record count |
| `describe_collection` | Source description, filterable fields with types, sortable fields and an example record |
| `search_records` | Search by name text, field conditions and bounding box, with sorting and paging |
| `find_nearby` | Records around a latitude/longitude, nearest first, with distance in metres |
| `get_record` | One record in full by id |
| `count_records` | How many records match, without returning them |
| `sample_field_values` | The values a field takes, tallied over a sample of up to 500 records |

Field conditions take an operator: `contains` (default for text), `equals`, `starts_with`, `gt`, `gte`, `lt`, `lte` and `exists`. Dates accept `1978`, `1978-06` or `1978-06-09` and match the whole period. Records come back without their outline unless `include_geometry` is set, since outlines can be very large; each record has a centre point and a link to the map.

All tools are read-only. `/api` and `/mcp` share a limit of 120 requests a minute per address (`RATE_LIMIT_PER_MINUTE`).

`node test/mcp-smoke.cjs http://localhost:3000/mcp` calls every tool against a running server.

## Run it

```bash
cd kulturminner
npm install
npm start          # http://localhost:3000
npm test
```

Or with Docker: `docker build -t kulturminner . && docker run -p 3000:3000 kulturminner`.

Optional environment variables: `PORT` (default 3000), `RA_API_BASE` (default `https://api.ra.no`), `RA_TIMEOUT_MS` (default 25000), `CACHE_TTL_MS` (default 300000).

## Deploy

It has its own Railway project, `kulturminner`, with one service of the same name; it is not part of the `labs` project. Railway builds the `Dockerfile` in this folder ([`railway.toml`](railway.toml)). Set the service's root directory to `kulturminner`, or deploy from this folder with `railway up`. The service sets `PORT=3000` to match its public domain; no other variables and no database are needed.

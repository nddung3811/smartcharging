# Self-hosted OSRM runtime

P-036 Product location discovery uses one OSRM `Table` request for the driver
origin plus its bounded, Haversine-preselected station candidates. OSRM is the
only authority for published `road_distance_km`, `travel_time_min`, and
`routing_source=OSRM_TABLE`. Haversine is never a route fallback.

The production topology is:

```text
backend -- private Docker network --> osrm:5000
```

`docker-compose.yml` wires the backend through
`P036_OSRM_BASE_URL=http://osrm:5000`. The OSRM port is exposed only inside the
Compose network, not to the host. Another private-network URL may be supplied
with `P036_OSRM_BASE_URL`. When `APP_ENV` is `development` or `test` and no URL
is configured, Product falls back to `https://router.project-osrm.org` for
zero-setup local demos. `APP_ENV=production` never uses that public fallback;
production must provide its own `P036_OSRM_BASE_URL`.

## Bundled station registry

The backend image copies the tracked frozen MVP snapshot at
`data/runtime/vgreen_station_registry.jsonl`, so no external worktree path is
required. `ProductDemoService` resolves the registry in this order: constructor
path, `P036_STATION_REGISTRY_PATH`, then the bundled file. The environment
variable is optional and is reserved for deployment-specific mounted data or a
future snapshot; an explicit missing or malformed path fails rather than
silently using the bundled registry. The snapshot preserves station
identity/geography provenance and connector-enrichment provenance. Operational
charger state remains `P036_SIMULATED`; OSRM remains static road routing, not
live traffic.

## Bootstrap

Place a region-specific `.osm.pbf` outside Git, then preprocess it with the
same `osrm/osrm-backend:latest` image and mount the resulting files at
`./osrm-data`. For MLD, the input must be extracted, partitioned, and
customized before starting `osrm-routed`:

```sh
docker run --rm -t -v "$(pwd)/osrm-data:/data" osrm/osrm-backend:latest osrm-extract -p /opt/car.lua /data/region.osm.pbf
docker run --rm -t -v "$(pwd)/osrm-data:/data" osrm/osrm-backend:latest osrm-partition /data/region.osrm
docker run --rm -t -v "$(pwd)/osrm-data:/data" osrm/osrm-backend:latest osrm-customize /data/region.osrm
```

Do not commit the PBF or generated `.osrm*` artifacts. Select the regional
extract intentionally, retain OSM attribution/licensing obligations, and
refresh the dataset through an operational deployment process. OSRM routing is
static road routing; it does not provide live traffic.

## In-memory cache

The OSRM provider has an optional process-local LRU cache. It stores only a
successful authoritative OSRM Table response and never serves expired entries.
No database, Redis, external cache, or Haversine route estimate is involved.

| Setting | Default | Meaning |
| --- | ---: | --- |
| `P036_ROUTING_CACHE_ENABLED` | `true` | Enables the cache. |
| `P036_ROUTING_CACHE_TTL_SECONDS` | `30` | Short TTL for a successful Table result. |
| `P036_ROUTING_CACHE_MAX_ENTRIES` | `256` | Maximum LRU entries per backend process. |
| `P036_ROUTING_CACHE_ORIGIN_PRECISION` | `4` | Decimal places for origin latitude/longitude (~11 m latitude cell). |
| `P036_OSRM_ROUTING_PROFILE` | `driving` | OSRM profile included in the cache key. |
| `P036_OSRM_TIMEOUT_SECONDS` | `10` | OSRM request timeout. |

The cache key is `(routing profile, quantized origin latitude/longitude,
ordered (station ID, latitude, longitude) destinations)`. Destination ordering
is intentionally part of the key because Table response ordering is business
meaningful. Access is protected by a re-entrant lock; cache hits/misses and
OSRM request duration are logged without driver coordinates.

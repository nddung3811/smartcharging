# Production topology and configuration

The production Compose stack contains one release job and five long-running roles:

```text
browser -> frontend -> API -> PostgreSQL
                         -> private OSRM
                         -> private geocoder
                    worker -> PostgreSQL + private OSRM
                 scheduler -> PostgreSQL
             migrate (one shot) -> PostgreSQL
```

## Required configuration

Supply these values through the deployment secret/configuration store; never commit them:

- `P036_DATABASE_URL`: PostgreSQL SQLAlchemy URL reachable inside the stack.
- `P036_POSTGRES_PASSWORD`: password used to initialize PostgreSQL.
- `P036_SESSION_SIGNING_KEY`: random value of at least 32 bytes.
- `P036_OPERATOR_USERNAME`: server-side operator login identifier.
- `P036_OPERATOR_PASSWORD`: server-side operator password of at least 12 characters.
- `P036_CORS_ORIGINS`: exact comma-separated frontend origins; wildcard is rejected.
- `P036_PUBLIC_API_URL`: API URL reachable by the end user's browser.
- `P036_GEOCODER_BASE_URL`: private Nominatim-compatible service.
- `P036_OSRM_IMAGE`: reviewed, pinned OSRM image tag or digest.

`P036_OSRM_BASE_URL` is the private Compose address and is already set to
`http://osrm:5000`. The region dataset must be prepared in `./osrm-data` as
described in `SELF_HOSTED_OSRM.md`.

## Release order

1. Back up PostgreSQL.
2. Pull/build the reviewed images.
3. Run the `migrate` service and require exit code 0.
4. Start PostgreSQL, OSRM, API, worker, scheduler, and frontend.
5. Require `/health` for process liveness and `/ready` for configuration, database, worker/scheduler heartbeat, OSRM, and geocoder readiness.

Scrape `/metrics` on the private API network. Metrics group requests by bounded
product surface rather than raw paths, so request/station UUIDs do not create
unbounded labels. Alert on sustained readiness failures, 5xx rate, worker heartbeat
age, and optimization failure events.

The API fails at startup when production configuration is incomplete. It never
falls back to SQLite, a development signing key, public OSRM, or public geocoding
in production.

Operator endpoints require a time-limited bearer token obtained from the login
screen. Driver access requires a durable account backed by a salted password hash;
anonymous Driver session creation must remain disabled in production. The browser
keeps signed session credentials only in `sessionStorage`, so closing the tab clears
the local session. Request ownership remains scoped to the account's durable Driver
session, including after logging in from a new browser.

Bearer auth does not use cookies, so the application has no ambient browser
credential and does not require a CSRF token. CORS allows only configured exact
origins. Chat, explanation, geocoder, and login paths have an application-level
abuse limit; the ingress should also enforce a distributed per-IP limit when API
replicas are scaled. Request bodies default to 64 KiB maximum. Every response
returns `X-Request-ID`, and HTTP logs are structured JSON without query strings or
request bodies.

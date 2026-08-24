# P-036 Product API v2 Contract

Status: `APPROVED FOR INCREMENTAL IMPLEMENTATION`

Date: `2026-08-24`

Prefix: `/api/product/v2`

This contract introduces durable multi-request Product behavior. It does not change optimizer, verifier, runtime, economics, or M4 authority semantics.

## Common rules

- IDs are opaque server-generated UUID strings.
- Timestamps are ISO 8601 with timezone; Product uses `Asia/Ho_Chi_Minh` for presentation, UTC storage is recommended.
- Commands accept `Idempotency-Key` when they create or select durable business state.
- Mutable resources expose an integer `version`; stale commands return `409 STALE_RESOURCE_VERSION`.
- Error body:

```json
{
  "error": {
    "code": "STABLE_MACHINE_CODE",
    "message": "Thông báo trình bày an toàn",
    "correlation_id": "opaque-id",
    "details": {}
  }
}
```

- List endpoints use `limit` and opaque `cursor`, not unbounded arrays.
- Primary responses never include secret, raw prompt, internal exception, or unbounded technical payload.

## Authentication and session

Driver production access is account-based. `POST /driver/accounts` registers a Driver and returns a signed session bound to one durable `driver_session`; `POST /driver/session` restores that same session after credential verification; `GET /driver/me` returns only the current account's public profile. Email is normalized and unique, passwords are stored as salted PBKDF2 hashes, and cross-session request access returns `404`.

Registration may claim a correctly signed legacy anonymous session so existing request IDs and history survive the upgrade. `POST /driver/sessions` is test-compatibility only and is rejected unless `P036_ALLOW_ANONYMOUS_DRIVER=true`; production validation rejects that setting.

Operator endpoints require a time-limited bearer token from `POST /operator/session`. Operator self-registration is not exposed. Production username, password and signing key come only from deployment configuration.

## Driver requests

### `POST /driver/requests`

Creates a canonical request and queues optimization.

Response: `202 Accepted`.

```json
{
  "request": {
    "id": "uuid",
    "version": 1,
    "status": "SUBMITTED",
    "deadline_at": "2026-08-24T02:50:00+07:00"
  },
  "optimization": {
    "status": "QUEUED",
    "job_id": "uuid"
  }
}
```

### `GET /driver/requests`

Lists requests owned by the current Driver session.

### `GET /driver/requests/{request_id}`

Returns the current projection: canonical request, current optimization run, valid offers, decision, charging session summary, conversation summary, and freshness metadata.

### `PATCH /driver/requests/{request_id}`

Updates draft/eligible constraints with `expected_version`. A material change invalidates current offers and queues a new run.

### `POST /driver/requests/{request_id}/messages`

Persists one Driver turn, runs grounding/tools, and returns/persists the Assistant turn. This endpoint may update a draft; it cannot accept an offer implicitly.

### `POST /driver/requests/{request_id}/location`

Stores browser coordinates or a geocoded address result with provenance and triggers a run when canonical input is complete.

### `POST /driver/requests/{request_id}/decisions`

Accepts or rejects an exact `offer_id`, `offer_version`, and `expected_request_version`. Acceptance invokes the existing fresh revalidation workflow.

### `GET /driver/requests/{request_id}/events`

SSE stream for persisted events visible to the owning Driver. Supports cursor/`Last-Event-ID`.

## Operator

### `GET /operator/requests`

Cursor-paginated queue with status, risk, station, and text filters. Default sort is deterministic risk/deadline ordering and includes the sort reason.

### `GET /operator/requests/{request_id}`

Returns request, decision, optimization, affected station/session, related events, and evidence references.

### `GET /operator/network`

Returns bounded station projections relevant to active work or a requested map viewport. Catalog capability and runtime/telemetry status are separate fields.

### `GET /operator/events`

Cursor-paginated business events. Raw technical payload is fetched only through an explicit technical detail endpoint or disclosure.

### `GET /operator/comparisons/{optimization_run_id}`

Returns policies evaluated against the exact same persisted snapshot and denominator.

### `POST /operator/copilot/messages`

Persists an Operator turn and returns an evidence-grounded answer. Available tools are read-only in the initial release.

## Stations

### `GET /stations`

Filters: `q`, connector, province, bounds, `limit`, cursor. Results include registry source/version and optional operational status with its own source/freshness.

### `GET /stations/{station_id}`

Returns full catalog detail and separately scoped operational evidence when available.

## Compatibility window

- Legacy `/api/product` endpoints remain while Driver and Operator migrate.
- Legacy handlers delegate to v2 services or the compatibility adapter; they do not own separate state.
- Removal requires v2 E2E parity, updated demo scripts, and a deprecation notice in Product docs.

## Required contract tests

- Session ownership and cross-session denial.
- Idempotent create and decision commands.
- Cursor pagination stability.
- Stale resource/offer rejection.
- Request update invalidates offers atomically.
- SSE resume from event cursor.
- Operator same-snapshot comparison invariants.
- Registry-only station never implies live operational health.

# ADR-009: Product durability, job execution, and realtime delivery

Status: `ACCEPTED`

Date: `2026-08-24`

## Context

The Product MVP currently keeps requests, conversations, events, runtime state, and charging sessions in one process-local `ProductDemoService`. Driver requests run recommendation work synchronously. Operator and Driver refresh a snapshot manually. This cannot support process restart, multiple API workers, multiple Drivers, or a live Operator queue.

## Decision

1. Use PostgreSQL as the production system of record.
2. Use SQLAlchemy 2.x repositories and Alembic migrations.
3. Permit SQLite for unit/local compatibility tests, but not as a shared multi-worker production store.
4. Introduce `/api/product/v2`; keep legacy Product endpoints temporarily as adapters.
5. Execute optimization in a separate worker using a PostgreSQL-backed job table first.
6. Claim jobs with transactional locking (`FOR UPDATE SKIP LOCKED` on PostgreSQL), bounded retries, and a deduplication key.
7. Publish persisted projection changes over Server-Sent Events (SSE).
8. Provide cursor-based polling as a fallback. Transport never becomes state authority.

## Why PostgreSQL job storage first

- It gives durable jobs without adding a paid or separately operated service.
- The request, event, input snapshot, and job can be committed transactionally.
- P-036 demo throughput does not justify Redis/Celery before measurement.
- A queue abstraction remains so Redis or another broker can be introduced if P4 load tests demonstrate need.

## Consequences

- API submission becomes fast and asynchronous; clients need explicit `OPTIMIZING` states.
- Tests must cover worker crash, duplicate delivery, retry, and stale jobs.
- SQLite cannot validate PostgreSQL locking semantics; PostgreSQL integration tests are mandatory for the worker.
- SSE consumers must reconnect using an event cursor and display freshness.
- Database migrations become a release concern and must not run independently in every API/worker process.

## Alternatives rejected for the initial rebuild

- Process-local memory: cannot survive restart or coordinate workers.
- Browser/local storage: cannot be authoritative or visible cross-role.
- SQLite production: unsafe for the intended multi-process topology and job claiming.
- Redis/Celery immediately: adds infrastructure before workload evidence requires it.
- WebSocket as the first transport: bidirectional transport is unnecessary for persisted one-way state updates.

## Revisit triggers

- Sustained job claim/write contention exceeds performance targets.
- Workload requires distributed priority queues or delayed jobs beyond the SQL implementation.
- SSE connection scale or proxy constraints make another transport materially better.

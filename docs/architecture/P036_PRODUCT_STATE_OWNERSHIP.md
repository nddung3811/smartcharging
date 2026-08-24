# P-036 Product State Ownership and Migration Contract

Status: `APPROVED FOR P1 IMPLEMENTATION`

Date: `2026-08-24`

This document freezes ownership boundaries while Product moves from process-local demo state to durable persistence. Persistence may store and project canonical objects; it must not steal decision authority from the optimizer, verifier, runtime state machine, or workflow.

## Ownership matrix

| State | Current owner | Durable owner | Mutation authority | Read projections |
| --- | --- | --- | --- | --- |
| Driver session | Browser only / implicit | `driver_sessions` repository | Product session service | Driver API |
| Charging request identity and canonical inputs | `ProductDemoService.requests` | `charging_requests` repository | Product command service after validation | Driver and Operator APIs |
| Conversation turns | `ProductRequest.conversation_history` | `conversation_turns` repository | Conversation service | Driver and Operator Assistant |
| Recommendation working state | `ProductRequest.working_state` | Versioned workflow artifact | M4 workflow | Driver request projection |
| Verified offers | `ProductRequest.last_offers` | `recommendation_offers` | M3 coordinator + verifier output only | Driver/Operator projections |
| Driver acceptance | `accepted_station_id` and workflow state | `driver_decisions` | M4 acceptance/revalidation workflow | Driver/Operator projections |
| ActionProposal | `ProductRequest.proposal` | Versioned proposal artifact | M4 workflow after fresh verification | Driver/Operator projections |
| Station runtime state | `InMemoryAuthoritativeNetworkState` | Runtime snapshot/event repository | M3.2 runtime state machine | Operator network projection |
| Charging session | `_charging_demos` | `charging_sessions` | Runtime transition adapter | Driver/Operator projections |
| Product events | `ProductDemoService.events` | Append-only `domain_events` | Owning application boundary | SSE/activity/audit projections |
| Location context and routes | `_location_contexts` | Request/run-scoped input snapshot/cache | Routing provider + Product composition | Offer evidence |
| Optimization job/run | Synchronous request call or fixture | `optimization_jobs` and `optimization_runs` | Job producer/worker | Driver/Operator progress |
| Policy comparison | Hard-coded `CMP-*` call | `policy_run_results` tied to run snapshot | Evaluation worker | Operator comparison |
| Explanation | Process response text | `explanation_artifacts` | LLM renderer over structured facts | Driver/Operator conversation |

## Persistence rules

1. Repository writes occur at application boundaries, never inside pure domain models.
2. Domain events and state changes are committed atomically where they represent one command.
3. Historical events are append-only. Corrections create a new event/projection version.
4. Offer and proposal records retain the exact source version used for verification.
5. Updating request constraints invalidates current offers/acceptance/proposal in the same transaction or through a guaranteed outbox event.
6. Runtime state is persisted and restored as typed data that must pass existing validation before becoming authoritative.
7. JSON payloads carry an explicit schema version; frequently filtered identities/status/timestamps use typed columns.
8. Frontend state is a cache of server projections, never a second business authority.

## Migration sequence

1. Introduce repository protocols and an in-memory compatibility adapter.
2. Add SQL models and migrations for session, request, conversation, event, and idempotency.
3. Dual-path parity tests compare in-memory and SQL adapters.
4. Compose Product with SQL repositories by configuration; tests may continue to inject in-memory repositories.
5. Add durable optimization/runtime tables only after request persistence is stable.
6. Remove module-global mutable Product state after restart and multi-instance tests pass.

## Compatibility and rollback

- Existing `/api/product` endpoints remain available during the v2 migration window.
- New durable APIs live under `/api/product/v2`.
- Old endpoints may delegate to the same services but may not maintain a separate state store.
- Rollback means deploying the prior application version against a backward-compatible schema; destructive column/table removal is deferred to a later cleanup migration.
- Migrations that cannot be rolled back without data loss require an explicit backup/restore plan and Product Owner notification.

## Acceptance tests

- Two requests survive API process restart.
- Two API instances read the same request and event versions.
- Duplicate idempotent submission returns the original result.
- A stale acceptance is rejected after request/source version changes.
- Runtime state restored from persistence passes canonical validation.
- No SQL repository method computes feasibility, schedule, economics, or runtime transitions.

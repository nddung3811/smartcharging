# M3.2 Runtime Reoptimization Contract v1.2

Status: `APPROVED`
Approver: Product Owner / user
Approval date: 2026-08-14

This is the frozen source of truth for M3.2 D01-D20. It keeps M1/M2 and
M3.1 public semantics unchanged.

## D01-D04 — rolling input and runtime state

`RollingOptimizationConfig(slot_minutes, planning_horizon_minutes)` is
immutable; slots are 5, 10 or 15 and the horizon is positive. At time `t`,
the horizon is `max(t + planning_horizon_minutes, deadline of every active
incomplete PROTECTED session)`. Surviving reference-plan boundaries are part
of the canonical partition.

`StationRuntimeState` holds current minute, station, runtime sessions,
reference plan/source/guarantee, append-only termination outcomes, last event
sequence and rolling config. `RuntimeSession` has the approved physical phase
and service status fields. `BLOCKED_BY_FAULT` is DISRUPTED only; connected
charging may be PROTECTED or DISRUPTED; complete sessions remain physically
occupying. Duplicate physical occupancy is invalid.

The internal reference representation preserves normalized assignments and
normalized future charging slices together. Assignment churn uses the stored
assignment; it is never inferred from electrical slices. The immutable rolling
solver view copies station/charger limits and status, protected obligations,
charger-keyed fixed occupancy, canonical segments, total waiting-reference
assignments, and reference activity regridded onto those segments. These are
internal representation details and do not alter D01-D20 product semantics.

Deadline passage alone does not change `RuntimePhase` or `ServiceStatus`. An
active incomplete `PROTECTED` session with
`energy_deadline_minute <= current_minute` is a representable runtime state;
it remains `PROTECTED`, while its expired hard obligation is
`INFEASIBLE` for rolling optimization. Transaction A remains committed, and
fallback represents the lost guarantee through `FULL`, `DEGRADED` or `NONE`
and `disrupted_request_ids` without automatically mutating `service_status`.
An already `DISRUPTED` overdue session remains `DISRUPTED`; requalification
after its deadline fails safely as `INFEASIBLE`.

## D05-D10 — observation and physical messages

Every ordered message requires exact next sequence, monotonic time and an
authoritative observation at the same minute. Observation synchronizes
remaining energy before message preconditions and physical mutation. The
pipeline is observation, physical transaction A, reference clear/snapshot,
then reoptimization transaction B; a solve failure never rolls back A.

Messages are `RuntimeObserved`, `SessionAdmitted`, `VehicleConnected`,
`VehicleDeparted`, `ChargerFaulted`, `ChargerRecovered`, `VehicleRelocated`
and `SessionRequalificationRequested`. Rejects return structured results and
preserve the exact prior state. Departures append immutable outcomes with the
approved completion/early/waiting reason.

## D11-D16 — fault, recovery and protected adapter

Faulting an occupied charging session makes it `BLOCKED_BY_FAULT` and
`DISRUPTED`; it remains physically occupied and receives zero power. Recovery
restores physical connected phase but not protection, then makes one automatic
requalification attempt. Relocation is only for blocked fault recovery.

Requalification trials all PROTECTED sessions plus the requested DISRUPTED
session as protected. Only verified success atomically restores protection and
installs a FULL reference. DISRUPTED blocked occupancy is fixed physical state,
not an M3.1 protected faulted charger obligation. Unaffected PROTECTED energy
obligations are always hard.

## D17-D20 — references, churn, fallback and verification

Physical commit clears the active reference immediately and snapshots its
future fragment. Reference slices are clipped at current time. Rolling
objectives are completion, waiting-assignment churn, activity-XOR churn,
canonical assignment and canonical power. Reference persistence has exactly
two transactions: physical state first, optimization/reference second.

Fallback for INFEASIBLE/TIME_LIMIT/ERROR/INVALID_RESULT clips, physically
filters and normalizes the prior reference. It validates no-overcharge per
request (drop all retained slices for an offending request), then derives FULL,
DEGRADED or NONE and disrupted request IDs. DEGRADED does not mutate a session
from PROTECTED to DISRUPTED. The rolling verifier independently checks future
plan safety, fixed occupancy, caps, locks, deadlines, guarantees and metadata.

## Non-goals

No multi-station routing, Agent, tariff, MARL, API, database, or M1/M2 change.

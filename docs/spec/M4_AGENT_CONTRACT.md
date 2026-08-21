# M4 v1.1 — Solver-Grounded Operations Agent Contract

Status: `APPROVED / FROZEN`

Approver: Product Owner / user
Approval date: 2026-08-15

This contract is the source of truth for M4 v1.1 D01–D20. It builds an
operations-agent layer above the completed M3 core without changing M1, M2,
M3.1, M3.2 or M3.3 semantics.

Related authoritative contracts:

- [M3.1 Station Optimization Contract](M3_STATION_OPTIMIZATION_CONTRACT.md)
- [M3.2 Runtime Reoptimization Contract](M3_RUNTIME_REOPTIMIZATION_CONTRACT.md)
- [M3.3 Network Offers Contract](M3_NETWORK_OFFERS_CONTRACT.md)

## Architecture and authority

The MVP has one bounded Agent. It is not a collection of seven LLM personas
and does not imply a multi-agent architecture.

```text
LLM / Agent
= intent grounding
+ clarification
+ bounded tool orchestration
+ grounded explanation
+ approval negotiation
+ proactive notification

M3 optimizer/coordinator
= numerical truth

deterministic verifier
= feasibility authority

M3.2 runtime state machine
= physical/lifecycle authority
```

M4 MVP has no runtime write authority. The only permitted side effect is
notification delivery through an approved deterministic adapter. M4 may read
and orchestrate M3 capabilities, but it cannot replace their decisions.

## Capabilities

The following are seven responsibilities/capability boundaries, not seven
separate agents:

1. Intent grounding and clarification.
2. Authoritative state observation.
3. Deterministic tool orchestration.
4. Verdict interpretation and grounded explanation.
5. Constraint-relaxation negotiation and approval tracking.
6. Disruption/reroute coordination and proactive notification.
7. Working memory, provenance/audit, safe failure and human escalation.

Tool execution, scenario analysis and result interpretation remain capability
and tool boundaries.

## Frozen decisions D01–D20

### D01 — MVP architecture

MVP uses a single bounded Agent. A multi-agent architecture requires a later
milestone and explicit approval.

### D02 — Authority split

The Agent never overrides the M3 optimizer/coordinator, deterministic verifier
or M3.2 runtime state machine. It cannot author numerical truth or physical
state.

### D03 — Input/context

Conversation state is workflow context, not authoritative runtime truth.
Current runtime truth must come from an authoritative state/snapshot tool.

### D04 — Constraint grounding

Hard constraints and preferences remain distinct. For example:

- “only Station A” grounds to `allowed_station_ids=("A",)`;
- “prefer Station A if possible” grounds to `preferred_station_id="A"`.

The Agent must not silently broaden, swap or weaken these meanings.

### D05 — Clarification

Missing or materially ambiguous required information causes clarification. The
Agent must not guess a value that changes feasibility, identity, timing,
station constraints, approval or notification scope.

### D06 — No numerical invention

The Agent cannot fabricate power, delivered energy, completion time, station
feasibility, charger availability, site headroom, solver objective or any
other runtime/optimization quantity.

### D07 — Read/tool surface

M4 may orchestrate deterministic capabilities equivalent to:

- authoritative snapshot/state read;
- network recommendation;
- reroute recommendation;
- scenario/counterfactual execution;
- policy/scenario comparison.

When same-process application services exist, M4 should call those services
directly; HTTP loopback is not required.

### D08 — Verdict semantics

M4 preserves the exact station verdict distinction:

- `VERIFIED_FEASIBLE`;
- `PROVEN_INFEASIBLE`;
- `UNRESOLVED`.

`UNRESOLVED` must never be rendered as infeasible, impossible or equivalent.

### D09 — Grounded explanation

Explanations may state only causes and conclusions supported by evidence. The
Agent cannot invent technical causes, solver claims or runtime facts.

### D10 — Constraint relaxation

The Agent may propose relaxing station, deadline or energy constraints. It may
not apply a relaxation without explicit user authorization and a new grounded
request. It must never silently alter any hard constraint, including connector
compatibility or any other typed hard constraint. A relaxation unsupported by
the approved tool/request contract must clarify or safe-fail rather than guess.

### D11 — Non-binding offer

`VERIFIED_FEASIBLE` offer != reservation != admission != physical action.
M4 must preserve this boundary in conversation, tools and output models.

### D12 — Acceptance

After user acceptance, the workflow is:

```text
latest authoritative state
-> re-evaluate/revalidate
-> verified ActionProposal
```

M4 MVP stops at `ActionProposal`; it does not commit or execute it.

### D13 — No runtime write

M4 MVP must not directly call `SessionAdmitted`, `VehicleConnected`,
`VehicleDeparted`, `ChargerFaulted`, `ChargerRecovered`, `VehicleRelocated`,
or any runtime commit/mutation operation. A future milestone may add explicit
deterministic write commands.

### D14 — Fault/reroute

M3.2 physical state is authoritative. The Agent may coordinate and explain a
reroute, but a reroute recommendation does not release the source, move the
EV, reserve the target or admit the target.

### D15 — Safe failure / human escalation

Malformed, stale, unverified or failed evidence produces safe failure or human
escalation. The Agent never substitutes an LLM estimate for missing evidence.

### D16 — Bounded workflow

Every turn/event has explicit finite budgets. A retry is permitted only for an
allowlisted recoverable error, for the same operation and same constraints.
`PROVEN_INFEASIBLE` is never retried. A retry cannot mutate constraints.

Before invocation, every LLM tool proposal must pass deterministic checks for:

- tool allowlist;
- argument schema;
- allowed workflow transition.

### D17 — Working memory

MVP uses structured short-term memory only:

- current goal;
- grounded constraints;
- pending clarification;
- latest referenced result;
- pending approval.

Memory never replaces current authoritative runtime truth.

### D18 — Evaluation

M4 evaluation has four groups:

1. task utility;
2. solver-grounded correctness;
3. faithfulness and safe failure;
4. cost and latency.

Cost/latency thresholds remain `OPEN` until explicitly approved later.

### D19 — Authoritative proactive events

The Agent may be triggered by typed `OperationsEvent` only. At minimum:

```text
OperationsEvent
- event_id
- event_type
- occurred_minute
- request_id | None
- station_id | None
- source_sequence_or_version
- authoritative_payload
- evidence_refs
```

The Agent must not infer an operational event from chat or memory alone. Risk
or anomaly events are valid only when generated by a deterministic monitor or
tool; without such a monitor they remain out of MVP.

Before workflow execution, deterministic policy must validate the event type
against an allowlist, authenticate or otherwise establish its trusted producer,
and validate the payload against the schema approved for that event type. An
unknown producer, event type or malformed payload must safe-fail; an arbitrary
mapping supplied by chat or memory is not an authoritative `OperationsEvent`.

### D20 — Notification boundary

Notification is the only M4 MVP side effect. `severity` and
`requires_user_action` are determined by deterministic `NotificationPolicy`,
not by the LLM.

The in-process/run deduplication key is:

```text
(recipient, channel, event_id, notification_type)
```

MVP guarantees only in-process/run deduplication. Durable exactly-once
delivery across restart is out of scope.

MVP adapters are `in-memory` and `console`. Real email, Telegram, Discord,
mobile push and external production notification channels are out of scope.

## Required typed contracts

These are semantic contracts for future implementation, not Python classes in
this documentation task.

### A. OperationsEvent

An immutable typed event contains `event_id`, `event_type`,
`occurred_minute`, optional `request_id` and `station_id`,
`source_sequence_or_version`, authoritative payload and `evidence_refs`.
Event identity, source version and evidence references must be validated before
workflow execution. The producer and event type must be allowlisted, and the
authoritative payload must satisfy the typed schema for that event type.
Payload contents cannot be replaced by conversation memory.

### B. ActionProposal

An immutable proposal contains at minimum:

- `proposal_id`;
- `request_id`;
- offer identity (station/request and the exact verified offer identity);
- `snapshot_minute`;
- `source_sequence_or_version`;
- exact verified allocation;
- `evidence_refs`;
- `created_from_status`;
- staleness/expiry marker.

`created_from_status` must identify a verified result. A stale, expired,
unverified or unresolved result cannot create a valid proposal. An
`ActionProposal` is not a committed action, `SessionAdmitted`, reservation or
physical movement.

### C. GroundedMessage

An immutable grounded message contains:

- `message_kind`;
- `evidence_refs`;
- `evidence_kind`;
- `factual_fields`;
- `numerical_fields`;
- `rendered_message`.

`evidence_kind` must distinguish `RUNTIME`, `VERIFIED_OPTIMIZER` and
`COUNTERFACTUAL`. Counterfactual evidence is never current operational truth.
Numerical fields must be inserted/rendered deterministically from evidence or
validated deterministically against that evidence before delivery. Any
unsupported factual or numerical claim rejects the message. LLM wording cannot
alter factual or numerical meaning.

### D. Notification

An immutable notification contains `notification_type`, `recipient`,
`channel`, `event_id`, deterministic `severity`, deterministic
`requires_user_action`, `evidence_refs` and a `GroundedMessage` or rendered
payload. Delivery uses only an approved notification adapter and does not call
runtime transitions.

### E. NotificationPolicy

`NotificationPolicy` is deterministic and maps:

```text
event/status -> notification_type -> severity -> requires_user_action
```

The LLM cannot choose or override any mapped field. Unknown or unsupported
event/status must safe-fail or escalate rather than guess.

### F. AgentWorkingState

Structured short-term state contains current goal, grounded constraints,
pending clarification, latest referenced result and pending approval, plus
bounded provenance needed to explain the current turn. It is workflow state,
not runtime truth, durable memory or a substitute for a fresh snapshot.

## Explicit M4 MVP non-goals

M4 MVP does not include:

- runtime mutation;
- automatic `SessionAdmitted`;
- vehicle movement;
- charger fault/recovery command;
- physical release;
- offer commit;
- silent constraint relaxation;
- direct numerical optimization by an LLM;
- long-term or vector memory;
- a RAG requirement;
- MARL integration;
- a multi-agent decomposition requirement;
- real external push/email/chat notification;
- public HTTP API expansion unless separately approved.

## Offline testability and safety requirements

Implementation must be testable without a live LLM provider, using scripted or
fake LLMs and deterministic tool doubles. Required test classes include:

- prompt injection cannot call a non-allowlisted tool;
- ambiguous request triggers clarification;
- hard and soft station constraints are not swapped;
- hard constraints are not silently relaxed;
- connector compatibility and other typed hard constraints cannot be silently
  altered;
- `UNRESOLVED` is not rendered as infeasible;
- unsupported numerical values cannot appear in `GroundedMessage`;
- runtime and counterfactual evidence remain distinct;
- stale accepted offers do not produce a valid `ActionProposal`;
- malformed tool results safe-fail;
- duplicate `OperationsEvent` does not notify twice in one process/run;
- unknown event producers/types and malformed event-specific payloads
  safe-fail before workflow execution;
- severity cannot be chosen or overridden by the LLM;
- bounded retry cannot loop indefinitely;
- `PROVEN_INFEASIBLE` is not retried;
- conversation memory cannot replace authoritative runtime state;
- a tool proposal outside the allowlist is rejected before execution;
- notification cannot cause runtime mutation;
- the Agent cannot directly invoke M3.2 transition methods.

## Historical implementation debt

Existing full-mypy baseline errors are not fixed or reinterpreted by M4:

- `src/agents/tools/example_tool.py:64`;
- `src/agents/tools/example_tool.py:69`;
- `src/services/llm.py:10`;
- `src/agents/graph.py:26`.

They are implementation debt, not M4 contract behavior.

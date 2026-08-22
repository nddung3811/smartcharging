---
title: "P-036 Phase 1-6 System Audit"
description: "Audit kiến trúc, provenance, E2E flows, benchmark và Product readiness"
date: 2026-08-22
status: "approved"
weight: 20
---

## 1. Executive Summary

Audit date: 2026-08-22. All Phase 1-6 documents exist. Source and test evidence confirm the offline data lane, deterministic scenario generation, runtime/M3, Product modes, and telemetry replay.

`pytest -q` passed: 792 tests in 344.93s. Ruff, compileall, and `git diff --check` passed.

Overall verdict: **READY WITH REQUIRED FIXES**. It is suitable for controlled offline experiments and demos after P0 secret remediation. It is not production-ready, live-OCPP-ready, or fault-benchmark-complete.

## 2. Audit Scope

Reviewed Phase plans, M1/M2/M3/M4/M5/Product contracts, `src/`, manifests, fixtures, frontend/API entry points, and tests. No feature, core-logic, infrastructure, or test-assertion change was made during this audit.

## 3. Phase 1-6 Verification

| Phase | Claimed implementation | Source evidence | Test evidence | Status |
|---|---|---|---|---|
| 1 | Contracts, provenance, catalogs, provider | `contracts.py`, catalogs, generator | Phase 1 pipeline/integration tests | CONFIRMED |
| 2 | ACN normalization/templates | `adapters/acn.py`, `templates.py` | ACN + simulator/M3 tests | CONFIRMED |
| 3 | OSM/OSRM matrix/cache | `geography.py`, `travel.py`, OSRM adapter | Phase 3 tests | CONFIRMED |
| 4 | Reliability/fault schedule | `faults.py`, reliability/fault manifests | Phase 4 tests | CONFIRMED |
| 5 | Provider-backed benchmark/Product | consumer helper, benchmark, Product | Phase 5 tests | PARTIAL |
| 6 | Private boundary/telemetry replay | VinUni adapter, `telemetry/` | Phase 6 tests | CONFIRMED, replay only |

Phase 5 is PARTIAL because the four-policy benchmark deliberately rejects fault-recovery profiles rather than compare policies unfairly.

## 4. Current System Architecture

| Boundary | Verdict | Evidence |
|---|---|---|
| External data -> pipeline | GOOD | Adapters normalize before domain mapping |
| Pipeline -> ScenarioConfig | GOOD | Catalog provider maps existing domain models |
| ScenarioConfig -> simulation | GOOD | Runner remains source-agnostic |
| Runtime -> M3 | GOOD | Typed authoritative snapshots |
| M3 -> Agent/Product | GOOD | Verified offers and grounded state |
| Telemetry -> runtime | ACCEPTABLE | Offline replay only; live protocol deferred |

## 5. Current Data Architecture

```mermaid
flowchart LR
  V[Catalogs REAL] --> S[ScenarioProvider]
  A[ACN REAL input] --> T[Empirical template]
  T --> S
  O[OSM REAL] --> R[OSRM travel DERIVED]
  R --> S
  F[Reliability evidence] --> P[Fault profile CALIBRATED_SYNTHETIC]
  P --> S
  Y[Scenario controls PURE_SYNTHETIC] --> S
  S --> C[ScenarioConfig + manifest]
  C --> B[Simulation / Benchmark]
  C --> D[Product initial state]
  Q[Replay telemetry PURE_SYNTHETIC] --> I[Canonical event + ingestor]
  I --> U[Authoritative runtime]
  U --> M[M3 / verifier / Product]
```

## 6. Data Provenance Matrix

| Field | Source | Transformation | Final provenance |
|---|---|---|---|
| vehicle max power | curated VinFast catalog | canonical mapping | REAL |
| charger power | curated V-Green catalog | canonical mapping | REAL |
| arrival/energy/deadline | ACN template | joint resample | CALIBRATED_SYNTHETIC |
| dwell | ACN connection/disconnect | derived feature | DERIVED |
| origin/site cap | profile controls | seeded/configured | PURE_SYNTHETIC |
| travel time | OSM + OSRM fixture/cache | seconds rounded up to minutes | DERIVED |
| fault category/severity | reliability metadata | taxonomy mapping | CALIBRATED_SYNTHETIC |
| fault count/time/recovery | fault profile | seeded sensitivity schedule | PURE_SYNTHETIC |
| telemetry replay status | project-authored fixture | canonicalization | PURE_SYNTHETIC |
| approved VinUni/live telemetry | not present | not applicable | UNKNOWN |

ACN semantics are preserved: connection, done-charging, and disconnect are separate; requested energy is not delivered energy; request demand is not battery size.

## 7. Scenario Profiles Inventory

| Profile/mode | Consumer | Provenance summary | State |
|---|---|---|---|
| `catalog_smoke` | provider/simulator | catalog REAL, others synthetic | ACTIVE test |
| `acn_calibrated_smoke` | provider/simulator | ACN calibrated, travel synthetic | ACTIVE test |
| `acn_osrm_smoke` | benchmark/Product | ACN calibrated, travel DERIVED | ACTIVE |
| `acn_osrm_fault_smoke` | simulator/runtime | above + synthetic schedule | ACTIVE test; benchmark blocked |
| Product `legacy` | Product | hardcoded demo | LEGACY |
| `telemetry_replay` | Product/runtime | synthetic replay fixture | TEST ONLY |

## 8. End-to-End Validation

| Flow | Evidence | Result |
|---|---|---|
| Normal -> offer -> acceptance -> revalidation -> proposal | `test_normal_recommendation_acceptance_revalidates_without_runtime_commit` | PASS |
| Congestion, same four policies | `test_congestion_comparison_runs_exactly_four_deterministic_same_workload_policies` | PASS |
| Fault -> disruption -> reroute -> fresh acceptance | `test_fault_notification_and_reroute_acceptance_end_in_nonbinding_action_proposal` | PASS for simulation/Product demo |
| Replay duplicate/stale/fault/recovery -> runtime/M3 snapshot | Phase 6 telemetry tests | PASS offline |

Telemetry replay proves canonical runtime state change, not telemetry-originated Product notification/reroute.

## 9. Runtime & State Authority Audit

ScenarioProvider creates initial input only. `InMemoryAuthoritativeNetworkState` owns Product runtime state. Only prepared typed runtime transition results commit mutations. Pipeline, benchmark, Agent, and frontend do not directly mutate it. Fault/recovery and rolling verification use `remaining_energy_kwh`, not original demand.

## 10. Optimizer / Verifier Boundary Audit

`optimization/`, `network_offers/`, runtime domain, and Agent do not import ACN schema, OSRM response shape, OCPP, or VinUni raw schema. They use domain objects, `TravelTimeMatrix`, and runtime snapshots. Type2 AC mapping fails explicitly; it is never silently mapped to CCS2. Verdict: GOOD.

## 11. Agent / ActionProposal Audit

```mermaid
sequenceDiagram
  participant Driver
  participant ProductAgent
  participant M3 as M3 + Verifier
  participant Runtime
  Driver->>ProductAgent: request
  ProductAgent->>M3: grounded request + latest state
  M3-->>ProductAgent: verified offers
  Driver->>ProductAgent: explicit acceptance
  ProductAgent->>Runtime: latest-state read
  ProductAgent->>M3: revalidation
  M3-->>ProductAgent: current verified evidence
  ProductAgent-->>Driver: non-binding ActionProposal
  Runtime-->>M3: fault/disruption
  M3-->>ProductAgent: verified reroute alternative
```

Contracts and tests require explicit acceptance and fresh revalidation. ActionProposal requires VERIFIED_FEASIBLE evidence/source version. It is not a reservation, physical commit, or hardware command. Verdict: GOOD.

## 12. Benchmark Readiness

Normal/congestion benchmark generates one config per instance, freezes acceptance decisions, and passes the same config/evidence to all baselines and P-036 optimized. No policy-specific regeneration was found. M3 allocation is the intended capability difference; requests, travel, seeds, constraints, and acceptance stream are shared.

Fault profiles are rejected by `benchmark.py` and `e2e_comparison.py`. Verdict: **READY WITH FIXES** for normal/congestion only.

## 13. Product Demo Readiness

| Demo | Mode/profile | Behavior | Verdict |
|---|---|---|---|
| Normal | legacy or `acn_osrm_smoke` | offers, acceptance, proposal | READY |
| Congestion | controlled scenario | contention and constraints | READY for engineering demo |
| Fault/reroute | legacy fault demo | alternative + fresh acceptance | READY, deterministic fixture |
| Telemetry | `telemetry_replay` | offline fault/recovery state | TEST ONLY |

## 14. Hardcoded / Duplicate Data Audit

`tests/fixtures/scenarios.py` is legitimate test data. Legacy benchmark builders and Product legacy station/travel/tariff/fault construction duplicate provider logic intentionally for regression/demo. `consumer_scenarios.py` uses explicit committed ACN/OSRM demo fixtures. No unexpected production-like hardcode was found in optimizer/runtime.

## 15. Randomness / Reproducibility Audit

Pipeline uses SHA-256-derived named streams for vehicle, session, origin, and travel. Fault generation also derives a stable SHA-256 seed. No Python `hash()` use was found for scenario identity. Legacy fixtures, simulation acceptance, and benchmark use deterministic `Random(seed)` but are not named-stream based. Verdict: GOOD pipeline, ACCEPTABLE legacy debt.

## 16. Telemetry Audit

Replay canonicalizes IDs, timestamps, ordering, and provenance. It handles duplicate, stale, invalid, unknown-resource, conflict, and ignored outcomes. Raw telemetry does not reach M3 or Agent. No OCPP version, listener, endpoint, TLS bypass, or hardware command exists. No approved VinUni snapshot exists. Verdict: ACCEPTABLE replay boundary; live integration intentionally not ready.

## 17. Security / Privacy Boundary

Private raw paths are ignored. VinUni adapter defaults unknown classification and supports keyed HMAC pseudonyms without retaining unmapped PII. However, `.env.example` contains a non-placeholder `AI_LOG_API_KEY` literal. The value is not reproduced here. This violates secret policy and is critical.

## 18. Test Coverage

| Capability | Unit | Integration | E2E | Status |
|---|---|---|---|---|
| Catalog/provenance | yes | simulator/M3 | profile Product | GOOD |
| ACN/templates | yes | simulator/M3 | profile workload | GOOD |
| Travel | yes | simulator/M3 | reroute contract | GOOD |
| Fault/recovery | yes | simulator/runtime | Product reroute | GOOD synthetic |
| Telemetry | yes | runtime owner | M3 snapshot | PARTIAL |
| Benchmark | yes | profile comparison | deterministic matrix | PARTIAL for faults |
| Product | yes | API | normal/fault | GOOD |

Executed: `pytest -q` = 792 passed in 344.93s; `ruff check src tests`, `python -m compileall -q src`, and `git diff --check` passed.

## 19. Issues

### Critical

| ID | Title | Evidence | Why it matters | Recommended fix | Scope |
|---|---|---|---|---|---|
| C-01 | Secret literal in example config | `.env.example` has non-placeholder AI log key | Credential exposure/rotation risk | Revoke/rotate externally; replace with placeholder; scan history/logs | SMALL code + operational |

### High

| ID | Title | Evidence | Why it matters | Recommended fix | Scope |
|---|---|---|---|---|---|
| H-01 | No fair fault benchmark | fault configs rejected in benchmark/comparison | Cannot claim fault-policy comparison | Define shared fault/recovery contract | LARGE |
| H-02 | Telemetry fault stops at runtime | ingestor commits runtime; replay does not call reroute/notifications | Replay is not an operational disruption workflow | Add reviewed application event bridge after approval | MEDIUM |

### Medium

| ID | Title | Evidence | Why it matters | Recommended fix | Scope |
|---|---|---|---|---|---|
| M-01 | Adapter exports overwritten | `adapters/__init__.py` defines `__all__` twice | ACN/VinUni public imports are hidden | Merge exports and add import test | SMALL |
| M-02 | Fault lineage incomplete in manifest | manifest omits category/time/recovery labels | Audit needs external schedule lookup | Preserve field lineage or sidecar ref | MEDIUM |
| M-03 | Legacy scenario duplication | fixtures, benchmark, Product legacy | Drift risk | Consolidate after golden review | LARGE |
| M-04 | Product aliases/presentation hardcoded | `product/demo.py` | Profile demo is not a direct read model | Review presentation adapter/config | MEDIUM |

### Low

| ID | Title | Evidence | Recommended fix | Scope |
|---|---|---|---|---|
| L-01 | Phase 5 report test history conflicts | old timeout text plus later pass update | Consolidate verification section | SMALL |
| L-02 | More telemetry event types than runtime supports | meter/session events are canonical but ignored | Publish supported-event matrix | SMALL |

## 20. Technical Debt

Main debt: legacy scenario duplication, missing fair fault benchmark, incomplete fault lineage at ScenarioManifest, and absent telemetry-to-reroute orchestration. No refactor was performed.

## 21. Documentation Drift

Phase 5 retains an older evaluation timeout statement while a later section records passing evaluation. Source confirms the latter. The fault benchmark limitation and Phase 6 replay-only wording match source.

## 22. Recommended Fix Order

| Priority | Work |
|---|---|
| P0 | Rotate/remove exposed config secret; do not expose it in logs/slides |
| P1 | Define fair fault/recovery benchmark contract |
| P1 | Connect approved telemetry disruptions to Product reroute/notifications |
| P2 | Fix adapter exports, fault lineage, and Phase 5 wording |
| P3 | Consolidate legacy factories and Product presentation mapping |

## 23. Benchmark Readiness Verdict

**READY WITH REQUIRED FIXES.** Normal/congestion comparison is fair and reproducible. Do not claim fault-recovery benchmark coverage until H-01 is resolved.

## 24. Product Demo Readiness Verdict

**READY WITH REQUIRED FIXES.** Normal, congestion-oriented, and simulated-fault demos work deterministically. Resolve C-01 before sharing repository or demo environment. Do not market replay as live OCPP or real telemetry.

## 25. Overall System Readiness Verdict

**READY WITH REQUIRED FIXES.** The offline foundation is green and boundaries are sound. P0 secret remediation is mandatory. H-01 and H-02 are explicit capability gaps, not silent correctness failures.

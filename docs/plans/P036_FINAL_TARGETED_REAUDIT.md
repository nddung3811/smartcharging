---
title: "P-036 Final Targeted Re-Audit"
description: "Xác minh C-01, H-01, H-02 và readiness cho controlled benchmark/demo"
date: 2026-08-22
status: "approved"
weight: 23
---

Audit date: 2026-08-22

## 1. Executive Summary

Re-audit source code, tracked configuration, focused tests, and the current full test suite confirms that all three prior blockers are closed in the repository:

| Issue | Previous | Current | Evidence |
| --- | --- | --- | --- |
| C-01 | Critical | RESOLVED | `.env.example` contains an empty/placeholder `AI_LOG_API_KEY`; scoped tracked-file scan found no non-placeholder credential |
| H-01 | High | RESOLVED | One generated fault/recovery scenario is frozen and executed by four isolated policy runs; focused suite passed |
| H-02 | High | RESOLVED | Applied canonical telemetry transitions commit runtime state before the disruption bridge invokes M3/Verifier and Product notifications; duplicate/stale paths have no workflow side effects |

Final verdict: **READY FOR BENCHMARK + DEMO**.

This means ready for a controlled offline benchmark and an engineering/product demo. It does not mean production-ready, live-OCPP-ready, or hardware-deployment-ready.

## 2. Scope

This audit re-verified only C-01, H-01, and H-02 plus the boundaries that could invalidate their closure. Evidence came from current source, current configuration, remediation tests, full regression, and quality checks. No feature, refactor, optimizer/verifier/runtime behavior change, or Medium/Low remediation was made.

Reviewed primary paths:

- `src/evaluation/benchmark.py`, `src/application/e2e_comparison.py`, `src/simulation/runner.py`
- `src/data_pipeline/telemetry/`, `src/application/runtime_disruption.py`, `src/application/e2e.py`
- `src/runtime/`, `src/network_offers/`, `src/product/demo.py`, `src/agents/`
- `.env.example`, relevant tests, and the three audit/remediation reports

## 3. Previous Blockers

The original audit found a non-placeholder example credential, a guard that rejected fault/recovery benchmark profiles, and a telemetry path that stopped after runtime mutation. The remediation reports claim these were fixed. This re-audit independently confirmed those claims against the current source and test execution rather than accepting the reports as proof.

## 4. C-01 Verification

Repository-side remediation: **RESOLVED**.

- `.env.example` is tracked and `AI_LOG_API_KEY` is empty/a placeholder.
- `.env` exists locally, is ignored and untracked, and contains a non-placeholder operational assignment. Its value was not read into this report or printed.
- Tracked references in `README.md`, `docs/guide/chapter-02.md`, and `scripts/submit_log.py` are variable-name or explicit placeholder examples. The credential-looking documentation example is visibly placeholder-shaped.
- A scoped scan for common OpenAI-like, GitHub, AWS, and private-key patterns found no non-placeholder credential in the current tracked tree.

External credential rotation: **REQUIRES EXTERNAL ACTION**. Source inspection cannot prove that a previously exposed credential was revoked or rotated. Git history was not rewritten or audited for removal in this targeted pass.

## 5. H-01 Fair Fault Benchmark Verification

H-01: **RESOLVED**.

`profile_benchmark_matrix()` creates one generated profile result per profile/seed. `build_benchmark_matrix()` uses that generated object directly; it does not execute the fallback builder as well. The resulting `BenchmarkInstance` freezes:

- profile, seed, dataset snapshot, generator version, and scenario identity;
- request workload, station/charger topology, site caps, and travel matrix;
- failure and recovery events inside `ScenarioConfig`;
- `fault_schedule_identity` from the scenario manifest.

`run_benchmark()` calls the canonical comparison once per instance. `records_from_comparison()` then creates four records from one comparison and rejects evidence mismatches. The former `fault scenario unsupported` guard is absent from the canonical benchmark/comparison path.

Recovery validation requires an existing charger, a matching earlier fault, and a recovery minute after that fault. Canonical benchmark serialization includes both failure and recovery events, so `config_identity` covers the entire physical timeline.

## 6. H-02 Telemetry Product Workflow Verification

H-02: **RESOLVED** for deterministic offline telemetry replay.

The implemented path is:

```text
JSONL replay fixture [PURE_SYNTHETIC TEST DATA]
  -> canonical telemetry event
  -> TelemetryRuntimeIngestor
  -> existing typed runtime transition
  -> authoritative state commit
  -> RuntimeDisruptionBridge
  -> impacted session from committed runtime truth
  -> existing RerouteE2EFlow / M3 / Verifier
  -> Product events and notifications
```

The bridge does not parse raw protocol payloads. It receives `TelemetryIngestionOutcome` carrying a committed typed transition and runtime message. Runtime ingestion has no transport, socket, OCPP parser, or hardware-command surface.

Active-session fault tests demonstrate `CONNECTED_CHARGING -> BLOCKED_BY_FAULT`, a remaining demand of 20 kWh from the committed session, verified alternatives excluding the failed source, Product notification, explicit acceptance, revalidation, and a non-binding ActionProposal.

## 7. Runtime / State Authority

Runtime authority: **PASS**.

`TelemetryRuntimeIngestor` prepares and processes the existing transition, checks `transition.applied`, commits through `InMemoryAuthoritativeNetworkState`, and only then returns `APPLIED`. `RuntimeDisruptionBridge.handle_telemetry()` is invoked after ingestion and refuses every outcome except `APPLIED` with a typed transition/message.

Reroute uses a fresh authoritative network state after the fault commit. It therefore sees the failed charger as `FAULTED`. If reroute or notification handling fails, the committed runtime truth is not rolled back.

The remaining-energy rules are source-agnostic:

- baseline failure replan uses `max(original demand - delivered before failure, 0)`;
- runtime reroute maps `RuntimeSession.remaining_energy_kwh` into the fresh network request;
- no audited path resets a disrupted request to its original demand.

## 8. Benchmark Fairness

Benchmark fairness: **PASS**.

- Same environment: all four policies receive the same `ScenarioConfig`, seed, requests, topology, constraints, travel matrix, fault target/time, recovery target/time, and acceptance semantics.
- Acceptance: one request-ordered decision stream is frozen from the scenario seed; validation rejects differences between baseline outcomes and that stream.
- Isolation: each baseline invocation reconstructs a new mutable `NetworkState`; P-036 creates local obligations and projected station objects. Policy mutation is not carried into a later policy.
- Fault semantics: the physical target and timeline are fixed, while impact may differ legitimately because each policy may have allocated that charger differently.
- Recovery: the same frozen event is projected for every policy; there is no policy-specific recovery time.
- Constraints: baseline simulation and P-036 retain their existing physical/domain validation. No baseline received P-036 rerouting intelligence, and P-036 did not lose optimizer/verifier capabilities.

The focused benchmark test executes `acn_osrm_fault_smoke` through exactly `NEAREST_STATION`, `LEAST_LOADED`, `EARLIEST_COMPLETION`, and `P036_OPTIMIZED`. It verifies shared config identity, fault schedule identity, workload ordering, failure/recovery presence, and deterministic replay. It does not assert that P-036 must win.

## 9. ActionProposal / Acceptance Contract

Acceptance contract: **PASS**.

Telemetry disruption creates verified alternatives or a typed no-alternative result; it does not accept an offer. `RerouteE2EFlow.accept()` requires the exact previously offered identity, calls `recommend()` again against latest runtime state, and only creates an ActionProposal when the accepted offer remains `VERIFIED_FEASIBLE`.

The stale-offer test faults the selected destination after the reroute offer is created. Acceptance then returns `PREVIOUS_OFFER_NOT_VERIFIED` with no proposal. ActionProposal remains non-binding and is not a reservation, physical commit, vehicle movement, or hardware command.

## 10. Telemetry Boundary

Telemetry boundary: **PASS**.

- No telemetry adapter, OCPP action name, raw response schema, or source event payload is imported by `optimization/`, `network_offers/`, or `agents/`.
- Product initiates explicit offline replay but consumes canonical events/outcomes; M3 receives domain/runtime snapshots only.
- Workflow side effects occur only for `APPLIED`. Duplicate and stale replay tests prove no increase in Product events, notifications, or offers.
- An idle charger fault updates authoritative station state and emits an operational notification without inventing an impacted EV or reroute request.
- No-feasible-alternative remains a visible typed disruption with no fabricated offer.
- Recovery commits through the existing runtime transition, updates Product state/notification, and does not auto-move an EV, cancel rerouting, auto-accept, or create an ActionProposal.
- Replay provenance remains `PURE_SYNTHETIC` with `TEST_FIXTURE` quality flags. It is not live or real OCPP telemetry.

## 11. Security / Hardware-Control Boundary

Hardware-control boundary: **PASS** for the audited scope.

No active `RemoteStart`, `RemoteStop`, `SetChargingProfile`, `ReserveNow`, `UnlockConnector`, firmware, remote-power, or physical-commit implementation was found. The only hardware-command text in source states that the telemetry ingestor has no such surface.

There is no live OCPP listener/connector or approved endpoint enabled by Product. `ProductDemoService` defaults to `simulation`, accepts explicit `telemetry_replay`, and rejects `live_telemetry`. The general application host default in `src/config.py` is not an OCPP listener and does not create a hardware-control path.

## 12. Focused Tests

| Command | Result | Duration |
| --- | --- | --- |
| `pytest -q tests/test_evaluation/test_benchmark.py tests/test_simulation/test_runner.py tests/test_data_pipeline/test_phase4_faults.py tests/test_data_pipeline/test_phase5_consumers.py` | 39 passed | 220.41 s |
| `pytest -q tests/test_application/test_telemetry_product_workflow.py tests/test_data_pipeline/test_phase6_vinuni_telemetry.py tests/test_runtime tests/test_network_offers tests/test_product tests/test_application/test_e2e_mvp.py` | 154 passed | 242.09 s |

No focused remediation test contains a skip/skipif/xfail marker. The tracked H-01 test diff adds assertions/tests and deletes none. H-02 tests are additive. No test was skipped, deleted, or weakened during this re-audit.

## 13. Full Regression

| Command | Result |
| --- | --- |
| `pytest -q` | 802 passed in 486.26 s |
| `ruff check src tests` | PASS |
| `python -m compileall -q src` | PASS |
| `git diff --check` | PASS; Git emitted non-failing LF/CRLF working-copy warnings |

The full pytest summary contains no failure, skip, xfail, or timeout.

## 14. Remaining Medium / Low Issues

The targeted remediation did not turn the original Medium issues into correctness blockers:

| Issue | Current classification | Re-audit result |
| --- | --- | --- |
| M-01 adapter exports | Medium | Still present: `adapters/__init__.py` assigns `__all__` twice; no impact on the three blocker flows/tests |
| M-02 fault lineage detail | Medium | Still present: scenario manifest retains schedule identity but not all field-level category/time/recovery labels |
| M-03 legacy scenario duplication | Medium | Still present; deterministic golden/legacy paths continue to pass |
| M-04 Product presentation hardcode | Medium | Still present; does not override authoritative runtime state in the audited telemetry path |

No Medium issue escalated to High/Critical, and no new Critical/High finding was identified.

## 15. Benchmark Readiness Verdict

**READY FOR OFFICIAL BENCHMARK** within the repository's controlled offline evaluation scope.

Normal, congestion, and deterministic single-fault/recovery scenarios can use the canonical four-policy comparison. The verdict covers fairness, reproducibility, common environment, isolated policy execution, and physical constraint validation. It does not constitute publication-level statistical validation or approval of a large experimental campaign.

## 16. Product Demo Readiness Verdict

| Demo | Verdict | Boundary |
| --- | --- | --- |
| Normal | READY | Verified offers, explicit acceptance, revalidation, non-binding proposal |
| Congestion | READY | Deterministic controlled scenario and shared constraints |
| Fault + Reroute | READY | Runtime fault, remaining energy, verified alternatives/typed failure, explicit acceptance |
| Telemetry Replay | READY WITH LIMITATIONS | Deterministic offline synthetic replay only; not live OCPP or real telemetry |

## 17. Production Limitations

The repository is not production-ready. Current limitations include:

- no approved VinUni private-data snapshot validated in this repository;
- no confirmed OCPP version, sandbox/live endpoint, or live protocol validation;
- in-memory Product/runtime/notification state and no production persistence;
- no production authentication/RBAC review in this targeted audit;
- no reservation or physical hardware execution;
- telemetry replay is project-authored synthetic test data;
- external rotation/revocation of any formerly exposed credential is not confirmed.

## 18. Final Verdict

**READY FOR BENCHMARK + DEMO**.

All verdict prerequisites are satisfied on the current workspace snapshot:

- C-01 repository remediation: RESOLVED;
- H-01 fair fault/recovery benchmark: RESOLVED;
- H-02 telemetry-to-Product workflow: RESOLVED for offline replay;
- full regression and quality gates: PASS;
- benchmark fairness, runtime authority, and ActionProposal invariants: PASS;
- no new Critical/High issue found.

This verdict is limited to controlled offline benchmark execution and engineering/product demonstration. External credential rotation still requires operational confirmation, and the system must not be represented as production-ready, live-OCPP-ready, or hardware-deployment-ready.

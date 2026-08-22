---
title: "P-036 Audit Remediation: P0/P1 Fault Benchmark"
description: "Khắc phục example secret và bảo đảm fair fault/recovery benchmark"
date: 2026-08-22
status: "approved"
weight: 21
---

## 1. Scope

This remediation addresses only the two audit findings below:

- `C-01`: remove the non-placeholder `AI_LOG_API_KEY` assignment from the repository example configuration.
- `H-01`: allow the canonical four-policy evaluation to compare a single, deterministic charger fault and recovery timeline fairly.

It does not change Product telemetry orchestration (`H-02`), Product workflows, policy algorithms, optimizer objectives, or hardware control.

## 2. P0 Secret Remediation

Changed `.env.example` so `AI_LOG_API_KEY` is a descriptive placeholder only. The prior non-placeholder literal is not repeated in this report, tests, or logs.

Scoped repository scan results:

| Path category | Result | Action |
| --- | --- | --- |
| `.env.example` | Placeholder verified | Resolved in repository |
| local `.env` | Not tracked by Git; a non-placeholder local assignment exists | Left untouched; operational configuration is outside this change |
| scripts/docs references | Variable-name references only | No repository source change required |

Repository remediation is complete. Credential rotation/revocation cannot be confirmed from a source edit and remains an external operational action. If the earlier credential was valid or the repository was shared, rotate/revoke it externally and consider a separate, approved Git-history cleanup review. No history rewrite was performed.

## 3. Existing Fault Benchmark Limitation

Before this change, two guards rejected every scenario containing `charger_failure_events`:

- `src/evaluation/benchmark.py` rejected a faulted `ScenarioConfig` while building the matrix.
- `src/application/e2e_comparison.py` rejected it before the three baseline runs and P-036 comparison ran.

The guards avoided comparing policies with unspecified recovery behavior, but they also prevented the Phase 4 deterministic fault schedule from being evaluated at all.

## 4. Fairness Contract

A benchmark instance is generated once per profile and seed. All four policy runs use the same immutable scenario content:

- profile, seed, dataset snapshot, generator version, and scenario identity;
- station topology, initial charger state, site caps, and connector constraints;
- ordered request workload and frozen acceptance decisions;
- travel-time matrix;
- failure target, failure minute, and fault schedule identity;
- recovery target and recovery minute.

Each policy receives an isolated runtime/simulation state. Equal environment does not require equal impact: a charger can legitimately be idle for one policy and serve an EV for another when the same physical fault occurs.

## 5. Scenario Freeze / Replay Design

`profile_benchmark_matrix()` calls the existing `ScenarioProvider` once for each profile/seed pair. The resulting `ScenarioConfig` is recorded as canonical benchmark evidence and passed unchanged into every policy run.

`BenchmarkInstance` and each `BenchmarkRunRecord` now carry `fault_schedule_identity`. The canonical serialized config also includes the ordered recovery events, so `config_identity` covers both disruption and recovery assumptions.

## 6. Fault Schedule Freeze

`FaultSchedule` now exposes two domain projections:

- `domain_events`: existing `ChargerFailureEvent` instances;
- `domain_recovery_events`: explicit `ChargerRecoveryEvent` instances only for recoverable faults.

The scenario provider writes both projections into the existing `ScenarioConfig`; it does not regenerate fault timing per policy. Fault category/severity provenance remains in the Phase 4 sidecar schedule, while exact timing and recovery sensitivity retain their existing synthetic provenance labels.

## 7. Recovery Handling

`ScenarioConfig` now accepts validated `charger_recovery_events`. A recovery must reference an existing charger, have a matching prior failure, and occur after that failure.

The existing isolated M1 simulation runner applies failure, then recovery, then arrivals at a given minute. Recovery restores only a currently faulted charger. The M3 comparison snapshot projects the same frozen failure/recovery timeline into cloned station state, keeping the provider/config immutable.

On a baseline disruption replan, the recovery request now uses only energy not already delivered before the failure:

```text
remaining_energy_kwh = max(required_energy_kwh - delivered_energy_before_failure, 0)
```

This corrects the previous full-demand reset in the benchmark/simulation recovery path without changing the decision rule of any policy.

## 8. Runtime Isolation

The baseline runner already creates a fresh `NetworkState` for each policy. P-036 comparison state is rebuilt from the immutable config and its local obligations for each comparison execution. Neither policy path mutates the frozen scenario, travel matrix, fault schedule, or another policy's state.

## 9. Policy Comparison Behavior

The three canonical baseline policies continue to use the existing simulator, transitions, and replan behavior. P-036 continues to use the existing M3 coordinator and verifier. No baseline was given rerouting logic it did not already have, and no P-036 verifier or constraint check was disabled.

The benchmark evaluates comparable outcomes under the same environment, not a requirement that every policy produce the same result or that P-036 always wins.

## 10. Metrics

Existing served, unserved, rejection, wait, feasibility, and hard-constraint metrics are retained. No ambiguous fault-specific KPI was introduced. Fault/recovery comparability is evidenced by the frozen canonical config and `fault_schedule_identity` carried on every run record.

## 11. Tests

Added/updated regression coverage includes:

- all four records share one config identity and fault schedule identity for `acn_osrm_fault_smoke`;
- fault and recovery events are present in every canonical run config;
- fault benchmark replay is deterministic without asserting equal policy outcomes;
- a recovery makes the same charger available for a later arrival;
- disrupted baseline replanning uses the energy remaining after delivered power;
- the former Phase 5 expectation that fault profiles are rejected is replaced with the new supported contract.

Commands run:

| Command | Result |
| --- | --- |
| `pytest -q tests/test_simulation/test_runner.py tests/test_data_pipeline/test_phase4_faults.py tests/test_evaluation/test_benchmark.py -k "recovery_restores or fault_replan or fault_profile_benchmark or phase4_faults"` | `7 passed` |
| `pytest -q tests/test_evaluation/test_benchmark.py` | `15 passed` |
| `pytest -q tests/test_data_pipeline/test_phase5_consumers.py tests/test_evaluation/test_benchmark.py tests/test_simulation/test_runner.py tests/test_data_pipeline/test_phase4_faults.py` | `39 passed` |
| `pytest -q` | `796 passed` |
| `ruff check src tests` | passed |
| `python -m compileall -q src` | passed |
| `git diff --check` | passed |

## 12. Full Regression

The complete test suite passed after replacing the stale rejection expectation. No test was deleted, skipped, or weakened to obtain a green result.

## 13. Remaining Limitations

- The benchmark supports the existing deterministic single-fault/recovery schedule; multi-fault stress expansion is not part of this remediation.
- Fault impact can differ across policies by design because their allocations before the same physical event differ.
- This remains offline evaluation. It does not use telemetry replay and does not address telemetry-to-Product reroute or notification behavior (`H-02`).
- Secret rotation/revocation and any Git-history cleanup require separate external authorization and operational action.

## 14. Audit Issue Status

| Issue | Status | Evidence |
| --- | --- | --- |
| `C-01` repository secret remediation | **RESOLVED** | `.env.example` contains a placeholder; scoped scan did not identify another tracked credential literal |
| `C-01` external credential rotation | **REQUIRES EXTERNAL ACTION** | Source changes cannot revoke or validate an external credential |
| `H-01` fair fault/recovery benchmark | **RESOLVED** | Scenario generated once, frozen fault/recovery timeline, isolated policy execution, focused tests and full regression pass |

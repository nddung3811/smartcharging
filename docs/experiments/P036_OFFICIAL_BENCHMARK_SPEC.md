---
title: "P-036 Official Benchmark Specification"
description: "Đặc tả benchmark chính thức, fairness contract, seed và cấu hình thực nghiệm"
date: 2026-08-22
status: "approved"
weight: 1
---

## 1. Freeze Record

| Field | Frozen value |
| --- | --- |
| Experiment ID | `official-benchmark-v1` |
| Specification freeze time | `2026-08-22T07:33:15+07:00` |
| Git branch | `develop2` |
| Git HEAD | `5521aa7062c9af2c6114d0e91f75178e3cb02dff` |
| Working tree | Dirty: 35 modified/untracked entries at freeze time |
| Python | `3.11.9` |
| Platform | Windows 10 build 26200, Intel64 Family 6 Model 154 |
| Benchmark schema | `src.evaluation.benchmark` schema `1.0` |

The dirty tree is intentional historical implementation state. It is not reverted or committed for this experiment. The exact benchmark-relevant file fingerprints below identify the evaluated snapshot independently of Git HEAD.

| File | SHA-256 |
| --- | --- |
| `src/evaluation/benchmark.py` | `11ae0c6be8e5abfeec83159c3f0f7055aace6c60d6f61ac1572fc2977332819c` |
| `src/application/e2e_comparison.py` | `97dba2cf06ad439150abef8c0863aa0f48ccc713fee90cb954cc0b02c8a500dd` |
| `src/simulation/runner.py` | `5f3d829ad7be5122738a4ae742b205d6da9e761c2eb6c61035605b99c5aefa59` |
| `src/recommendation/baselines.py` | `8a18e349793c3003d4414ba2ec8087d5224be81f5ee95b8c6a4c77d5523b7f19` |
| `data/manifests/profiles.json` | `42c44d57e5edbaa210acbb9de982a580e5a42accf93079db8653b5098486a7f1` |
| `data/manifests/fault_profiles.json` | `f25814d323dd145a171b9bfd5c3005c65e71675ce7c3f3ff20561c8046252302` |
| `data/demo/acn/minimal_sessions.jsonl` | `b8f6d34314a25522545089c2d8ad45ce492771144fec12ff257ed3a8a0779d8f` |
| `data/demo/osrm/table_response.json` | `246b0c8ee9abaf60c350a826abdb62b69553884011d0cf2ac4cf5ab35f39d8e1` |

After this specification is frozen, optimizer, baseline, generator, metrics, profiles, seeds, constraints, fault timing, recovery timing, and travel inputs must not be changed for `official-benchmark-v1`.

## 2. Evaluation Objective

Evaluate how the current P-036 multi-station optimized policy behaves relative to the three existing baselines when every policy receives the same frozen physical/scenario environment. The objective is comparison, not proving that P-036 wins.

## 3. Compared Policies

| Policy | Source | Frozen decision rule | Type |
| --- | --- | --- | --- |
| `NEAREST_STATION` | `src/recommendation/baselines.py` | Rank feasible candidates by travel minutes, then station ID | Baseline |
| `LEAST_LOADED` | `src/recommendation/baselines.py` | Rank feasible candidates by count of relevant committed plans, then station ID | Baseline |
| `EARLIEST_COMPLETION` | `src/recommendation/baselines.py` | Rank feasible candidates by estimated finish minute, then station ID | Baseline |
| `P036_OPTIMIZED` | `src/application/e2e_comparison.py` and M3 coordinator | Evaluate the network with existing station optimizer and verifier, selecting the first current verified feasible offer under the shared acceptance stream | P-036 |

No policy will be added, renamed in calculation, or modified.

## 4. Scenario Families

| Family | Existing path | Purpose | Instances |
| --- | --- | --- | ---: |
| NORMAL | Profile `acn_osrm_smoke` | Calibrated request behavior and derived travel without infrastructure fault | 10 |
| CONGESTION | Legacy canonical family `uneven-demand` | All requests share `origin-001`, producing uneven station preference/load pressure | 10 |
| FAULT_RECOVERY | Profile `acn_osrm_fault_smoke` | Same deterministic single charger fault and matching recovery timeline for all policies | 10 |

Each existing scenario contains 3 stations and 6 requests. The experiment therefore evaluates 30 scenario instances, 180 request instances per policy, and 120 policy-runs. This is larger than a one-seed smoke verification but remains an MVP-scale benchmark because the repository has no reviewed official-scale profile. No profile or request count is changed for this experiment.

## 5. Seeds and Settings

Seeds are frozen before observing results:

```text
1, 2, 3, 4, 5, 6, 7, 8, 9, 10
```

Ten seeds per family balance cross-seed evidence with the current M3 solve cost. Frozen settings are the existing CLI defaults:

| Setting | Value |
| --- | ---: |
| `k` | 1 |
| Acceptance probability | 0.5 |
| Recommendation Top-K | 1 |
| Per-station solve limit | 1.0 second |
| Slot length | 15 minutes |
| Planning horizon | 120 minutes |

## 6. Fairness and Isolation Contract

For each family/seed pair, the ScenarioProvider or canonical legacy builder runs once. The resulting `ScenarioConfig`, fault/recovery schedule, travel matrix, workload, constraints, seed, scenario identity, and acceptance stream are frozen. All four policies receive that same evidence.

Each baseline reconstructs an independent mutable `NetworkState`; P-036 uses independent local obligations and projected station states. A common physical fault may affect different sessions because prior policy allocations differ. That outcome is valid and is not an environment mismatch.

Integrity requirements:

- exactly one row per `family x seed x policy`;
- exactly four policies and ten seeds per family;
- same `config_identity`, `scenario_identity`, acceptance identity, and request order within an instance;
- same non-null `fault_schedule_identity` within every fault instance;
- no missing or duplicate successful row;
- hard-constraint violations reported separately and never averaged away.

## 7. Data Provenance

| Field/domain | NORMAL | CONGESTION | FAULT_RECOVERY |
| --- | --- | --- | --- |
| Vehicle/charger facts | Curated catalog, REAL | Legacy synthetic fixture | Curated catalog, REAL |
| Charging behavior | ACN empirical resampling, CALIBRATED_SYNTHETIC | PURE_SYNTHETIC | ACN empirical resampling, CALIBRATED_SYNTHETIC |
| Origin | PURE_SYNTHETIC | PURE_SYNTHETIC | PURE_SYNTHETIC |
| Travel | OSM/OSRM fixture computation, DERIVED static duration | PURE_SYNTHETIC | OSM/OSRM fixture computation, DERIVED static duration |
| Site cap | PURE_SYNTHETIC profile control | PURE_SYNTHETIC | PURE_SYNTHETIC profile control |
| Fault category/severity | Not applicable | Not applicable | CALIBRATED_SYNTHETIC |
| Fault timing/count | Not applicable | Not applicable | PURE_SYNTHETIC |
| Recovery duration | Not applicable | Not applicable | PURE_SYNTHETIC |
| Telemetry | Not used | Not used | Not used |

The experiment must not be described as a real-world or VinUni deployment benchmark.

## 8. Metrics

Only existing benchmark metrics are used.

| KPI | Definition | Unit | Direction |
| --- | --- | --- | --- |
| Served/verified-feasible count | `SERVED + VERIFIED_FEASIBLE` | requests | Higher is better |
| Served rate | Served/verified-feasible count divided by denominator | ratio | Higher is better |
| Rejected count | Requests rejected by shared acceptance decision | requests | Context, not policy quality alone |
| Unserved count | Baseline `UNSERVED` outcomes | requests | Lower is better |
| Max-wait-exceeded count | P-036 offers outside request max wait | requests | Lower is better |
| Proven-infeasible count | Verifier-proven infeasible outcomes | requests | Lower is better |
| Unresolved count | Solver/verifier could not prove a result | requests | Lower is better |
| Average wait | Existing canonical average among served/verified requests | minutes | Lower is better when both paired runs served at least one request |
| Unserved/rejected rate | Existing canonical non-served fraction | ratio | Lower is better |
| Hard-constraint violations | Existing validation violation count | violations | Must be zero |

Completion time, deadline-satisfaction rate, per-policy runtime, solver runtime, and recommendation latency are marked unavailable by the current benchmark contract. They will not be invented. Family command wall-clock time may be reported only as environment-specific execution cost, not algorithm latency.

## 9. Aggregation and Paired Analysis

Results are aggregated by family, by policy, and overall. For numeric per-instance metrics report `N`, mean, median/p50, sample standard deviation, minimum, maximum, and nearest-rank p90. Rates also report numerator and denominator.

Paired comparison uses the same `family + seed` instance. For higher-is-better served rate, P-036 is a win/tie/loss using exact count comparison. For lower-is-better wait, comparison includes only pairs where both policies served at least one request; exact equality is a tie. Relative improvement is:

- higher-is-better: `(P036 - baseline) / baseline`;
- lower-is-better: `(baseline - P036) / baseline`.

No percentage is calculated when the baseline denominator is zero. Best baseline is selected separately for each KPI; no single baseline is declared best for every KPI.

No confidence interval is required because the repository has no statistics dependency and the experiment has ten paired seeds per family. Cross-seed variation and paired win/tie/loss will be reported instead.

## 10. Exclusion and Failure Rules

Only corrupted evidence, invalid scenarios, duplicate/missing identity, implementation crashes, or physical constraint violations can invalidate/exclude a run. Poor P-036 performance or unexpectedly good baseline performance is never an exclusion reason.

Any crash remains recorded. If fairness, metric correctness, policy isolation, or hard constraints expose an implementation bug, execution stops and `P036_OFFICIAL_BENCHMARK_BLOCKER.md` is created. No source fix is allowed inside this experiment version.

## 11. Commands and Output Paths

Pre-run validation:

```powershell
pytest -q tests/test_evaluation/test_benchmark.py tests/test_simulation/test_runner.py tests/test_data_pipeline/test_phase4_faults.py tests/test_data_pipeline/test_phase5_consumers.py
```

Official raw runs:

```powershell
python -m src.evaluation.benchmark --profile acn_osrm_smoke --seeds 1 2 3 4 5 6 7 8 9 10 --output-dir data/generated/benchmark/official_benchmark_v1/raw/normal --format both
python -m src.evaluation.benchmark --profile legacy --scenario-filter uneven-demand --seeds 1 2 3 4 5 6 7 8 9 10 --output-dir data/generated/benchmark/official_benchmark_v1/raw/congestion --format both
python -m src.evaluation.benchmark --profile acn_osrm_fault_smoke --seeds 1 2 3 4 5 6 7 8 9 10 --output-dir data/generated/benchmark/official_benchmark_v1/raw/fault_recovery --format both
```

Frozen output root:

```text
data/generated/benchmark/official_benchmark_v1/
  manifest.json
  execution_status.json
  runs.csv
  summary.csv
  family_summary.csv
  paired_comparison.csv
  raw/
    normal/{benchmark.json,benchmark.csv}
    congestion/{benchmark.json,benchmark.csv}
    fault_recovery/{benchmark.json,benchmark.csv}
```

The output root did not exist at freeze time. Existing official output must never be overwritten silently.

## 12. Expected Report

The official result report is `docs/experiments/P036_OFFICIAL_BENCHMARK_RESULTS.md`. Its executive summary must be written only after all integrity checks and analysis are complete. Raw CSV/JSON artifacts remain the numerical authority.

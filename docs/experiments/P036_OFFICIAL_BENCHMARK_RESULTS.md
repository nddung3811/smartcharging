---
title: "P-036 Official Benchmark Results"
description: "Kết quả, phân tích và giới hạn của official offline benchmark"
date: 2026-08-22
status: "approved"
weight: 2
---

## 1. Executive Summary

`official-benchmark-v1` completed all 30 frozen scenario instances and 120 policy-runs without failure, exclusion, or selective rerun. All integrity checks passed and every policy recorded zero hard-constraint violations.

The results do **not** show that P-036 is uniformly better than the baselines. Across 180 request instances per policy:

- each baseline served 96/180 requests, or 53.33%;
- P-036 produced accepted `VERIFIED_FEASIBLE` outcomes for 89/180, or 49.44%;
- P-036 therefore trailed the baselines by 3.89 percentage points overall, a 7.29% relative reduction against 53.33%;
- P-036 recorded zero waiting minutes for its verified/served subset, versus weighted averages of 4.13, 1.49, and 1.43 minutes for Nearest, Least Loaded, and Earliest Completion;
- that wait advantage must be interpreted with survivor-set caution: P-036 served fewer requests and classified 15 outcomes as `PROVEN_INFEASIBLE`.

Across paired family/seed instances, P-036 had no served-rate wins, 24 ties, and 6 losses against every baseline. Its throughput gap was smallest in Normal demand and largest in Fault + Recovery. Among the 27 pairs where both compared policies served at least one request, P-036 wait was never worse, but this does not compensate automatically for lower served rate.

**OFFICIAL BENCHMARK: VALID WITH LIMITATIONS**.

The evidence supports controlled offline statements about this exact 3-station, 6-request, 10-seed-per-family benchmark. It does not establish real VinUni deployment performance, production latency, live fault behavior, or universal optimizer superiority.

## 2. Research / Evaluation Questions

| Question | Evidence-based answer |
| --- | --- |
| Q1. Does P-036 improve served rate? | No. P-036 was 49.44% overall versus 53.33% for each baseline. |
| Q2. Does P-036 reduce waiting/unserved under congestion? | It reduced measured wait among served requests to 0, but served 30/60 versus 32/60; it did not improve throughput. |
| Q3. Does P-036 keep hard violations at zero? | Yes. All four policies had zero recorded violations in all families. |
| Q4. How does P-036 behave under fault/recovery? | It kept zero wait for 28 verified/served requests but served fewer: 28/60 versus 32/60 for each baseline. |
| Q5. Is the benefit stable across seeds? | The wait result was consistent among eligible pairs; throughput was 24 ties and 6 P-036 losses, with no P-036 wins. |
| Q6. What is P-036's latency cost? | Not measurable from the current contract. Only combined four-policy family wall-clock is available. |
| Q7. Where is there no clear benefit? | Served rate in every family; representative median Normal/Congestion seeds tied throughput and wait. |

## 3. Experiment Scope

The experiment compares four existing policies over three frozen families:

- NORMAL: `acn_osrm_smoke`;
- CONGESTION: canonical `uneven-demand`;
- FAULT_RECOVERY: `acn_osrm_fault_smoke`.

Seeds were frozen as `1..10` before results were observed. Every instance has 3 stations and 6 requests. Total scale is 30 instances, 180 request instances per policy, and 120 policy-runs.

Telemetry replay, Agent/LLM behavior, Product UX, economics ranking, and live external services are outside the main policy comparison.

## 4. System Version

| Field | Value |
| --- | --- |
| Experiment ID | `official-benchmark-v1` |
| Date | 2026-08-22 |
| Branch | `develop2` |
| Git HEAD | `5521aa7062c9af2c6114d0e91f75178e3cb02dff` |
| Working tree | Dirty at freeze time; 35 modified/untracked entries |
| Python | 3.11.9 |
| Platform | Windows 10 build 26200, Intel64 Family 6 Model 154 |
| Benchmark schema | 1.0 |

Because the working tree was dirty, the frozen specification and manifest preserve SHA-256 fingerprints for benchmark code, profiles, and fixtures. Post-execution checks confirmed those frozen files did not drift.

## 5. Data Provenance

| Data | NORMAL | CONGESTION | FAULT_RECOVERY |
| --- | --- | --- | --- |
| Vehicle/charger | Curated catalog, REAL | Legacy PURE_SYNTHETIC fixture | Curated catalog, REAL |
| Charging behavior | ACN-resampled CALIBRATED_SYNTHETIC | PURE_SYNTHETIC | ACN-resampled CALIBRATED_SYNTHETIC |
| Origin | PURE_SYNTHETIC | PURE_SYNTHETIC | PURE_SYNTHETIC |
| Travel | OSRM route-derived, DERIVED | PURE_SYNTHETIC | OSRM route-derived, DERIVED |
| Site cap | PURE_SYNTHETIC control | PURE_SYNTHETIC | PURE_SYNTHETIC control |
| Fault category/severity | N/A | N/A | CALIBRATED_SYNTHETIC |
| Fault time/count | N/A | N/A | PURE_SYNTHETIC |
| Recovery duration | N/A | N/A | PURE_SYNTHETIC |
| Telemetry | Not used | Not used | Not used |

ACN behavior is resampled rather than real session replay. OSRM duration is static route-derived travel, not observed traffic. No approved VinUni data or live OCPP telemetry was used.

## 6. Compared Policies

| Policy | Decision rule | Type |
| --- | --- | --- |
| `NEAREST_STATION` | Rank feasible candidates by travel time | Baseline |
| `LEAST_LOADED` | Rank feasible candidates by current committed-plan count | Baseline |
| `EARLIEST_COMPLETION` | Rank feasible candidates by estimated finish time | Baseline |
| `P036_OPTIMIZED` | Use existing M3 station optimization, network coordination, and verifier; take the first current verified offer | P-036 |

Baseline logic and P-036 logic were not modified for the experiment.

## 7. Scenario Families

### NORMAL

Three stations, calibrated synthetic charging behavior, derived static travel, and no fault. This family evaluates ordinary operation with modest contention.

### CONGESTION

The canonical `uneven-demand` family places every request at `origin-001`, concentrating travel preference and station pressure. It remains a 6-request synthetic fixture, so it is congestion-oriented rather than a large-load stress test.

### FAULT + RECOVERY

The profile generates one deterministic charger fault and one matching recovery per seed. All policies receive the same target, fault minute, recovery minute, travel, workload, and acceptance stream. Different impact after policy allocation is valid.

## 8. Seeds / Sample Size

Ten predeclared seeds were used for every family. Each family therefore has:

- 10 scenario instances;
- 40 policy-runs;
- 60 request instances per policy.

Overall each policy has 30 runs and 180 request instances. No seed was changed, removed, or rerun after observing performance.

## 9. Fairness Contract

Integrity validation confirmed:

- one frozen config per family/seed;
- four exact policies per instance;
- equal scenario, config, workload order, denominator, and acceptance identities per instance;
- equal, non-null fault schedule identity for each Fault + Recovery instance;
- matching charger recovery after its prior fault;
- isolated mutable state for each policy;
- no duplicate `(family, seed, policy)` row.

All 120 records have status `COMPLETED`. Invalid, failed, excluded, and rerun counts are all zero.

## 10. Metrics

The current benchmark supports served/verified count, rejected, unserved, max-wait exceeded, proven infeasible, unresolved, wait, non-served rate, and hard violations.

`SERVED` for baselines and accepted `VERIFIED_FEASIBLE` for P-036 are combined as the comparable served/verified KPI. Average wait is measured only for the served/verified subset.

The benchmark does not expose completion time, deadline-satisfaction rate, per-policy runtime, solver runtime, or recommendation latency. No substitute metric was invented.

## 11. Execution Status

| Family | Instances | Policy-runs | Failed | Wall-clock |
| --- | ---: | ---: | ---: | ---: |
| NORMAL | 10 | 40 | 0 | 159.332 s |
| CONGESTION | 10 | 40 | 0 | 155.003 s |
| FAULT_RECOVERY | 10 | 40 | 0 | 136.554 s |
| Total | 30 | 120 | 0 | 450.889 s |

Wall-clock includes all four policies and framework overhead. It is not per-policy latency and must not be presented as P-036 response time.

Invalid / Failed Runs: **0**.

Post-processing note: the first combined `runs.csv` write contained a duplicate derived `served_rate` header. It was regenerated once from the unchanged raw family CSV files; no benchmark run, seed, outcome, or metric was rerun or altered. The corrected checksum is recorded in `execution_status.json`.

## 12. Overall Results

| Policy | Served / 180 | Served rate | Rejected | Unserved | Proven infeasible | Weighted avg wait | Violations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Nearest Station | 96 | 53.33% | 82 | 2 | 0 | 4.13 min | 0 |
| Least Loaded | 96 | 53.33% | 82 | 2 | 0 | 1.49 min | 0 |
| Earliest Completion | 96 | 53.33% | 82 | 2 | 0 | 1.43 min | 0 |
| P-036 Optimized | 89 | 49.44% | 76 | 0 | 15 | 0.00 min | 0 |

The baseline served totals are identical. P-036 serves seven fewer requests overall, while returning typed infeasibility evidence instead of baseline `UNSERVED` for its non-accepted feasible gap. This is safer evidence but is not a throughput improvement.

## 13. Normal Demand Results

| Policy | Served / 60 | Rate | Rejected | Proven infeasible | Weighted avg wait | Violations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Nearest Station | 32 | 53.33% | 28 | 0 | 4.06 min | 0 |
| Least Loaded | 32 | 53.33% | 28 | 0 | 0.31 min | 0 |
| Earliest Completion | 32 | 53.33% | 28 | 0 | 0.28 min | 0 |
| P-036 Optimized | 31 | 51.67% | 26 | 3 | 0.00 min | 0 |

P-036 trails the common baseline rate by 1.67 percentage points, or 3.13% relative. Paired served comparison is 0 wins, 9 ties, 1 loss. The median representative, seed 3, is a complete tie: all policies serve 3/6 with zero wait.

## 14. Congestion Results

| Policy | Served / 60 | Rate | Rejected | Proven infeasible | Weighted avg wait | Violations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Nearest Station | 32 | 53.33% | 28 | 0 | 4.59 min | 0 |
| Least Loaded | 32 | 53.33% | 28 | 0 | 1.63 min | 0 |
| Earliest Completion | 32 | 53.33% | 28 | 0 | 1.25 min | 0 |
| P-036 Optimized | 30 | 50.00% | 27 | 3 | 0.00 min | 0 |

P-036 trails by 3.33 percentage points, or 6.25% relative. Paired served comparison is 0 wins, 9 ties, 1 loss. The benchmark therefore does not support a claim that multi-station optimization improved congestion throughput at this scale. It does support lower observed wait for the subset P-036 verified.

Seed 3 is the declared median representative: every policy serves 3/6 and reports zero wait, showing no measurable P-036 benefit in that instance.

## 15. Fault + Recovery Results

| Policy | Served / 60 | Rate | Rejected | Unserved | Proven infeasible | Weighted avg wait | Violations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Nearest Station | 32 | 53.33% | 26 | 2 | 0 | 3.72 min | 0 |
| Least Loaded | 32 | 53.33% | 26 | 2 | 0 | 2.53 min | 0 |
| Earliest Completion | 32 | 53.33% | 26 | 2 | 0 | 2.75 min | 0 |
| P-036 Optimized | 28 | 46.67% | 23 | 0 | 9 | 0.00 min | 0 |

P-036 trails by 6.67 percentage points, or 12.50% relative. Paired served comparison is 0 wins, 6 ties, 4 losses. This is the largest throughput gap of the three families.

Representative seed 1 uses the same fault for all policies:

```text
station-001 / station-001-DC_60
fault minute: 522
recovery minute: 582
fault schedule: 52b5abe1d4c2...5644ca0
```

On that frozen instance, each baseline serves 4/6 with 4.75 minutes average wait. P-036 verifies 3/6 with zero wait and returns `PROVEN_INFEASIBLE` for the additional request. This trace demonstrates the measured safety/throughput/wait trade-off; it does not demonstrate superior recovery rate.

The current raw contract does not expose `disrupted_sessions` or reroute-success count, so fault impact is analyzed through final request outcomes only.

## 16. Constraint Safety Results

| Family | Nearest | Least Loaded | Earliest Completion | P-036 |
| --- | ---: | ---: | ---: | ---: |
| NORMAL | 0 | 0 | 0 | 0 |
| CONGESTION | 0 | 0 | 0 | 0 |
| FAULT_RECOVERY | 0 | 0 | 0 | 0 |

No site-power, connector, charger-conflict, or other recorded hard constraint violation was observed. No unsafe row was averaged into summary metrics.

## 17. Runtime / Latency Results

Per-policy runtime and solver latency are unavailable by explicit benchmark contract. The total 450.889-second execution was measured on one developer Windows machine and covers scenario setup, three baselines, P-036, serialization, and process overhead.

It is invalid to infer P-036 latency by dividing family wall-clock by four because policy cost is not evenly distributed. Q6 remains unanswered and requires a separately frozen instrumentation experiment, not post-hoc estimation.

## 18. Paired Comparison

### Served Rate: P-036 vs Each Baseline

Because all three baselines have equal served counts per instance, paired results are identical for each baseline.

| Family | Wins | Ties | Losses | Mean rate delta |
| --- | ---: | ---: | ---: | ---: |
| NORMAL | 0 | 9 | 1 | -1.67 pp |
| CONGESTION | 0 | 9 | 1 | -3.33 pp |
| FAULT_RECOVERY | 0 | 6 | 4 | -6.67 pp |
| Overall | 0 | 24 | 6 | -3.89 pp |

### Wait: P-036 vs Baselines

Wait comparison includes only the 27 family/seed pairs where both policies served at least one request.

| Baseline | P-036 wait wins | Ties | Losses | Mean reduction on eligible pairs |
| --- | ---: | ---: | ---: | ---: |
| Nearest Station | 15 | 12 | 0 | 3.66 min |
| Least Loaded | 7 | 20 | 0 | 1.17 min |
| Earliest Completion | 7 | 20 | 0 | 1.20 min |

The wait result is consistent but conditional. P-036's lower served set excludes infeasible requests from wait, so wait cannot be interpreted independently of served rate.

## 19. Where P-036 Performs Better

Within the served/verified subset, P-036 reports zero wait in every run. It is never worse on paired wait where both policies serve at least one request. The largest absolute difference is against Nearest Station, particularly under congestion and fault.

P-036 also produces explicit `PROVEN_INFEASIBLE` outcomes with zero unresolved results. This improves evidence quality compared with a generic unserved outcome, but it is not itself a served-rate gain.

## 20. Where P-036 Underperforms

P-036 underperforms every baseline on aggregate served rate:

- Normal: 31 versus 32;
- Congestion: 30 versus 32;
- Fault + Recovery: 28 versus 32;
- Overall: 89 versus 96.

Seed 4 is a P-036 served-rate loss in both Normal and Congestion. Fault seeds 1, 4, 6, and 7 are losses. No seed is a P-036 throughput win.

The strongest negative result is fault resilience: P-036's stricter verified path produces nine proven-infeasible outcomes and a 46.67% served rate. The benchmark does not support a claim that P-036 recovers more requests than the baselines.

## 21. Trade-offs

The observed trade-off is lower queue wait and stronger typed feasibility evidence versus lower throughput. The best waiting baseline varies by family: Earliest Completion in Normal/Congestion and Least Loaded in Fault + Recovery. P-036 reduces their weighted wait from 0.28, 1.25, and 2.53 minutes to zero, while serving 1, 2, and 4 fewer requests respectively.

No runtime trade-off can be quantified because per-policy timing was not collected. No deadline or completion-time trade-off can be quantified because those metrics are absent.

## 22. Limitations

- Each scenario contains only 3 stations and 6 requests; ten seeds improve repetition but not scenario scale.
- The profile names include `smoke`; this experiment expands seed coverage rather than creating an unreviewed larger generator profile.
- Normal/Fault behavior is ACN-calibrated synthetic, not local VinUni behavior.
- Congestion uses a legacy purely synthetic fixture.
- OSRM travel is derived static routing, not observed traffic.
- Fault time and recovery duration are synthetic scenario controls.
- No approved VinUni dataset or live OCPP telemetry is present.
- Shared acceptance probability 0.5 strongly influences served totals; it is frozen fairly but is not an empirical driver acceptance model.
- P-036 and baselines use different outcome vocabularies (`VERIFIED_FEASIBLE`/`PROVEN_INFEASIBLE` versus `SERVED`/`UNSERVED`). The served KPI maps accepted verified outcomes for comparability.
- Wait is conditional on served requests and is therefore vulnerable to survivor-set bias.
- Ten paired seeds are insufficient for strong population claims; no confidence interval was calculated.
- No plotting package was present; no dependency was added. CSV and Markdown tables are the presentation artifacts.

## 23. Reproducibility

Frozen methodology: `docs/experiments/P036_OFFICIAL_BENCHMARK_SPEC.md`.

Raw authority and checksums:

```text
data/generated/benchmark/official_benchmark_v1/
  manifest.json
  execution_status.json
  runs.csv
  summary.csv
  family_summary.csv
  paired_comparison.csv
  representative_scenarios.json
  raw/normal/{benchmark.json,benchmark.csv}
  raw/congestion/{benchmark.json,benchmark.csv}
  raw/fault_recovery/{benchmark.json,benchmark.csv}
```

Exact raw commands:

```powershell
python -m src.evaluation.benchmark --profile acn_osrm_smoke --seeds 1 2 3 4 5 6 7 8 9 10 --output-dir data/generated/benchmark/official_benchmark_v1/raw/normal --format both
python -m src.evaluation.benchmark --profile legacy --scenario-filter uneven-demand --seeds 1 2 3 4 5 6 7 8 9 10 --output-dir data/generated/benchmark/official_benchmark_v1/raw/congestion --format both
python -m src.evaluation.benchmark --profile acn_osrm_fault_smoke --seeds 1 2 3 4 5 6 7 8 9 10 --output-dir data/generated/benchmark/official_benchmark_v1/raw/fault_recovery --format both
```

Validation evidence:

- focused benchmark/recovery suite: 39 passed in 221.16 seconds;
- full repository suite: 802 passed in 486.55 seconds;
- Ruff, compileall, and diff checks are recorded after report generation.

## 24. Final Findings

Claims supported for the evaluated offline distribution:

1. P-036 maintained zero recorded hard-constraint violations and zero unresolved outcomes.
2. P-036 eliminated measured queue wait for requests it verified and served.
3. P-036 did not improve served rate; it served fewer requests in every family aggregate.
4. The throughput gap widened under the deterministic fault/recovery family.
5. Results are reproducible and fair at the scenario/seed level: shared environment, acceptance, fault/recovery, and isolated policy state were validated.

Claims not supported:

- P-036 is universally better than the baselines;
- P-036 improves congestion throughput or fault recovery rate;
- P-036 has acceptable production latency;
- these percentages will hold at VinUni or in real deployment;
- the benchmark represents live traffic, live telemetry, or production charger behavior.

**OFFICIAL BENCHMARK: VALID WITH LIMITATIONS**.

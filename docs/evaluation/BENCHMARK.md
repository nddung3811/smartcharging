# P-036 benchmark/evidence harness

## Scope

The harness runs the unchanged canonical
`src.application.e2e_comparison.compare_scenario` path and records evidence for
exactly these policies, in canonical order:

1. `NEAREST_STATION`
2. `LEAST_LOADED`
3. `EARLIEST_COMPLETION`
4. `P036_OPTIMIZED`

It measures only evidence exposed by the canonical comparison result:

- served or verified-feasible, rejected, unserved, max-wait-exceeded,
  proven-infeasible, and unresolved request counts;
- total/average waiting time from per-request/canonical waiting evidence;
- canonical unserved/rejected rate and hard-constraint violation count;
- the exact request statuses, waits, denominator, acceptance decisions, and
  canonical `ScenarioConfig` values behind each run.

Completion KPI and runtime/solver timing are reported as unavailable because
the canonical comparison API does not expose them. The harness does not
calculate revenue, profit, tariffs, CO2, satisfaction, or a new utilization
formula.

## Scenario and seed methodology

The default seed set is deterministic: `1 2 3 4 5`. The synthetic harness uses
an explicit acceptance probability of `0.5`; this is a reproducibility
convention already exercised by the canonical E2E comparison test, not an
estimate of real driver behavior. Each station evaluation uses an explicit
15-second solve limit. This is an offline evidence setting, not the production
runtime SLA. It gives these small canonical fixtures enough budget to finish
the canonical solve stages instead of publishing timing-dependent incumbents.
The setting is stored in every run and included in the stable run identity.
Runtime and solver timing remain unavailable metrics.

The repository currently
has two canonical synthetic scenario families that the four-policy congestion
comparison can consume unchanged:

- `normal-demand`
- `uneven-demand`

Both use the existing synthetic fixture contract and default scale: three
stations, two chargers per station, and six requests. Tests prove that the
materialized configs remain equal to `tests.fixtures` for the same seed.

This gives the largest currently valid canonical default matrix:

```text
2 scenario configurations x 5 seeds = 10 instances
10 instances x 4 policies = 40 policy-runs
```

The target 11-configuration/55-instance/220-policy-run matrix is not yet
available. `CHARGER_FAILURE` is canonical, but `compare_scenario` explicitly
rejects fault-recovery configs because this comparison covers congestion. The
harness does not invent nine additional domain families to fill the gap.

Every scenario and record is labeled `PURE_SYNTHETIC`. These results are not
VinUni, V-Green, or other real operational data and are not operational
calibration.

## Fairness and status interpretation

One benchmark instance invokes `compare_scenario` once. That canonical call
freezes one request-ordered acceptance stream and applies all four policies to
the same `ScenarioConfig`, workload, travel-time matrix, constraints,
`max_wait_minutes`, request IDs, and denominator. Each run record repeats the
config identity, acceptance-stream identity/seed, decisions, and denominator
so this invariant is machine-checkable.

`REJECTED`, `PROVEN_INFEASIBLE`, and `UNRESOLVED` remain separate exact status
values. In particular, `UNRESOLVED` means that no verified conclusion is
available; it is never counted or described as infeasible.

## Usage

Run the complete current matrix and write stable JSON plus CSV:

```bash
python -m src.evaluation.benchmark --output-dir artifacts/benchmark --format both
```

Use selected seeds or scenario families:

```bash
python -m src.evaluation.benchmark \
  --seeds 7 11 42 \
  --scenario-filter normal-demand \
  --output-dir artifacts/benchmark \
  --format json
```

Repeat `--scenario-filter` to select more than one family. The CLI also exposes
the explicit synthetic harness settings (`--k`, acceptance probability,
recommendation top-k, solver limit, slot size, and planning horizon). All are
included in JSON metadata. Generated files under `artifacts/benchmark/` are
ignored by Git.

JSON is serialized with sorted keys and stable list ordering. CSV contains one
row per policy-run; nested canonical evidence is encoded as compact JSON
columns. No wall-clock timestamp is inserted, so repeated identical runs have
byte-stable JSON output. Reproducibility tests compare repeated representative
instances and the complete 40-policy-run default matrix.

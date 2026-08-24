"""Deterministic evidence harness over the canonical four-policy comparison API."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from enum import StrEnum
from pathlib import Path
from random import Random
from typing import Any, Final

from src.verified_charging.agents.m4.recommendation import RecommendationSettings
from src.verified_charging.application.e2e_comparison import (
    ComparisonPolicy,
    ComparisonReport,
    compare_scenario,
)
from src.verified_charging.data_pipeline.consumer_scenarios import build_profile_scenario
from src.verified_charging.domain import (
    Charger,
    ChargerStatus,
    ConnectorType,
    EVRequest,
    ScenarioConfig,
    ScenarioKind,
    Station,
    TravelTimeMatrix,
)
from src.verified_charging.evaluation.models import ScenarioMetrics
from src.verified_charging.runtime.models import RollingOptimizationConfig

SCHEMA_VERSION: Final = "1.0"
DEFAULT_SEEDS: Final = (1, 2, 3, 4, 5)
# The benchmark is an offline regression harness, not a production request path.
# Keep a bounded default so a single unresolved station model cannot make the
# deterministic matrix take minutes per policy run. Callers can still raise it
# explicitly through BenchmarkSettings or the CLI for an offline study.
DEFAULT_OFFLINE_SOLVE_LIMIT_SECONDS: Final = 1.0
BENCHMARK_POLICIES: Final = tuple(ComparisonPolicy)
UNAVAILABLE_METRICS: Final = (
    "completion_kpi",
    "runtime_seconds",
    "solver_runtime_seconds",
)

# Benchmark comparison is pure for a ScenarioConfig and BenchmarkSettings pair.
# Keep this process-local cache to avoid repeatedly solving the same offline
# regression scenario while still materializing a report for every requested run.
_COMPARISON_CACHE: dict[str, ComparisonReport] = {}


class BenchmarkProvenance(StrEnum):
    PURE_SYNTHETIC = "PURE_SYNTHETIC"
    PROFILE_BACKED = "PROFILE_BACKED"


class BenchmarkResultStatus(StrEnum):
    COMPLETED = "COMPLETED"


@dataclass(frozen=True, slots=True)
class BenchmarkSettings:
    """Explicit comparison settings; these are not operational calibration."""

    k: int
    acceptance_probability: float
    recommendation_top_k: int
    per_station_solve_limit_seconds: float
    slot_minutes: int
    planning_horizon_minutes: int

    def __post_init__(self) -> None:
        if self.k <= 0:
            raise ValueError("benchmark k must be positive")
        if not 0.0 <= self.acceptance_probability <= 1.0:
            raise ValueError("benchmark acceptance_probability must be within [0.0, 1.0]")
        RecommendationSettings(self.recommendation_top_k, self.per_station_solve_limit_seconds)
        RollingOptimizationConfig(self.slot_minutes, self.planning_horizon_minutes)


@dataclass(frozen=True, slots=True)
class ScenarioFamily:
    scenario_id: str
    build: Callable[[int], ScenarioConfig]
    provenance: BenchmarkProvenance = BenchmarkProvenance.PURE_SYNTHETIC
    build_generated: Callable[[int], object] | None = None

    def __post_init__(self) -> None:
        if not self.scenario_id:
            raise ValueError("benchmark scenario_id must not be empty")


@dataclass(frozen=True, slots=True)
class BenchmarkInstance:
    scenario_id: str
    seed: int
    provenance: BenchmarkProvenance
    config: ScenarioConfig
    profile_id: str = "legacy"
    dataset_snapshot_id: str | None = None
    generator_version: str | None = None
    scenario_identity: str | None = None
    fault_schedule_identity: str | None = None

    def __post_init__(self) -> None:
        if self.seed != self.config.seed:
            raise ValueError("benchmark instance seed must match ScenarioConfig.seed")


@dataclass(frozen=True, slots=True)
class BenchmarkMetrics:
    served_or_verified_feasible_count: int
    rejected_count: int
    unserved_count: int
    max_wait_exceeded_count: int
    proven_infeasible_count: int
    unresolved_count: int
    total_wait_minutes: int
    average_wait_minutes: float
    unserved_rejected_rate: float
    hard_constraint_violations: int


@dataclass(frozen=True, slots=True)
class BenchmarkRunRecord:
    scenario_id: str
    scenario_identity: str
    seed: int
    policy: ComparisonPolicy
    provenance: BenchmarkProvenance
    settings: BenchmarkSettings
    run_identity: str
    config_identity: str
    canonical_config: Mapping[str, Any]
    acceptance_stream_seed: int
    acceptance_stream_identity: str
    acceptance_decisions: tuple[tuple[str, bool], ...]
    denominator: int
    request_statuses: tuple[tuple[str, str], ...]
    wait_minutes_by_request: tuple[tuple[str, int | None], ...]
    metrics: BenchmarkMetrics
    result_status: BenchmarkResultStatus = BenchmarkResultStatus.COMPLETED
    profile_id: str = "legacy"
    dataset_snapshot_id: str | None = None
    generator_version: str | None = None
    fault_schedule_identity: str | None = None


@dataclass(frozen=True, slots=True)
class PolicyAggregate:
    policy: ComparisonPolicy
    run_count: int
    denominator_total: int
    served_or_verified_feasible_count: int
    rejected_count: int
    unserved_count: int
    max_wait_exceeded_count: int
    proven_infeasible_count: int
    unresolved_count: int
    total_wait_minutes: int
    average_wait_minutes: float
    unserved_rejected_rate: float
    hard_constraint_violations: int


@dataclass(frozen=True, slots=True)
class BenchmarkAggregate:
    scenario_count: int
    instance_count: int
    policy_run_count: int
    by_policy: tuple[PolicyAggregate, ...]


@dataclass(frozen=True, slots=True)
class BenchmarkReport:
    settings: BenchmarkSettings
    scenario_ids: tuple[str, ...]
    seeds: tuple[int, ...]
    runs: tuple[BenchmarkRunRecord, ...]
    aggregate: BenchmarkAggregate
    schema_version: str = SCHEMA_VERSION
    provenance: BenchmarkProvenance = BenchmarkProvenance.PURE_SYNTHETIC
    canonical_api: str = "src.application.e2e_comparison.compare_scenario"
    unavailable_metrics: tuple[str, ...] = UNAVAILABLE_METRICS


def default_benchmark_settings() -> BenchmarkSettings:
    """Return explicit synthetic-harness settings used by the CLI."""
    return BenchmarkSettings(
        k=1,
        acceptance_probability=0.5,
        recommendation_top_k=1,
        per_station_solve_limit_seconds=DEFAULT_OFFLINE_SOLVE_LIMIT_SECONDS,
        slot_minutes=15,
        planning_horizon_minutes=120,
    )


def default_scenario_families() -> tuple[ScenarioFamily, ...]:
    """Return the canonical synthetic families used by the default quick matrix."""
    return (
        ScenarioFamily("normal-demand", _build_normal_demand),
        ScenarioFamily("uneven-demand", _build_uneven_demand),
    )


def build_benchmark_matrix(
    seeds: Sequence[int] = DEFAULT_SEEDS,
    *,
    scenario_filter: Iterable[str] | None = None,
    families: Sequence[ScenarioFamily] | None = None,
) -> tuple[BenchmarkInstance, ...]:
    """Materialize the deterministic scenario × seed matrix."""
    selected_families = tuple(families if families is not None else default_scenario_families())
    requested_ids = None if scenario_filter is None else frozenset(scenario_filter)
    if requested_ids is not None:
        known_ids = {family.scenario_id for family in selected_families}
        unknown_ids = requested_ids - known_ids
        if unknown_ids:
            raise ValueError(f"unknown scenario filters: {', '.join(sorted(unknown_ids))}")
        selected_families = tuple(family for family in selected_families if family.scenario_id in requested_ids)
    if not selected_families:
        raise ValueError("benchmark matrix must contain at least one scenario family")
    normalized_seeds = tuple(seeds)
    if not normalized_seeds or len(normalized_seeds) != len(set(normalized_seeds)):
        raise ValueError("benchmark seeds must be non-empty and unique")
    if len({family.scenario_id for family in selected_families}) != len(selected_families):
        raise ValueError("benchmark scenario family ids must be unique")

    instances = []
    for family in selected_families:
        for seed in normalized_seeds:
            generated = family.build_generated(seed) if family.build_generated is not None else None
            config = generated.config if generated is not None else family.build(seed)
            instances.append(
                BenchmarkInstance(
                    family.scenario_id,
                    seed,
                    family.provenance,
                    config,
                    profile_id=family.scenario_id if family.build_generated is not None else "legacy",
                    dataset_snapshot_id=generated.manifest.dataset_snapshot_id if generated is not None else None,
                    generator_version=generated.manifest.generator_version if generated is not None else None,
                    scenario_identity=generated.manifest.scenario_identity if generated is not None else None,
                    fault_schedule_identity=(
                        generated.manifest.fault_schedule_id if generated is not None else None
                    ),
                )
            )
    return tuple(instances)


def profile_benchmark_matrix(profile_id: str, seeds: Sequence[int] = DEFAULT_SEEDS) -> tuple[BenchmarkInstance, ...]:
    """Materialize one prepared profile once per seed for fair policy comparison."""
    if not profile_id or profile_id == "legacy":
        raise ValueError("profile_benchmark_matrix requires a non-legacy profile")
    family = ScenarioFamily(
        profile_id,
        lambda seed: build_profile_scenario(profile_id, seed).config,
        BenchmarkProvenance.PROFILE_BACKED,
        build_generated=lambda seed: build_profile_scenario(profile_id, seed),
    )
    return build_benchmark_matrix(seeds, families=(family,))


def run_benchmark(
    instances: Sequence[BenchmarkInstance],
    settings: BenchmarkSettings,
) -> BenchmarkReport:
    """Run every instance through the unchanged canonical comparison path."""
    if not instances:
        raise ValueError("benchmark requires at least one instance")
    records: list[BenchmarkRunRecord] = []
    for instance in instances:
        comparison = _comparison_for(instance.config, settings)
        records.extend(records_from_comparison(instance, comparison, settings))
    frozen_records = tuple(records)
    scenario_ids = tuple(dict.fromkeys(instance.scenario_id for instance in instances))
    seeds = tuple(dict.fromkeys(instance.seed for instance in instances))
    return BenchmarkReport(
        settings=settings,
        scenario_ids=scenario_ids,
        seeds=seeds,
        runs=frozen_records,
        aggregate=aggregate_records(frozen_records),
        provenance=instances[0].provenance,
    )


def _comparison_for(config: ScenarioConfig, settings: BenchmarkSettings) -> ComparisonReport:
    """Return deterministic comparison evidence, memoized within this process."""
    cache_key = _stable_identity(
        {
            "scenario_config": scenario_config_to_dict(config),
            "settings": asdict(settings),
        }
    )
    cached = _COMPARISON_CACHE.get(cache_key)
    if cached is not None:
        return cached
    comparison = compare_scenario(
        config,
        k=settings.k,
        acceptance_probability=settings.acceptance_probability,
        recommendation_settings=RecommendationSettings(
            settings.recommendation_top_k,
            settings.per_station_solve_limit_seconds,
        ),
        rolling_config=RollingOptimizationConfig(
            settings.slot_minutes,
            settings.planning_horizon_minutes,
        ),
    )
    _COMPARISON_CACHE[cache_key] = comparison
    return comparison


def records_from_comparison(
    instance: BenchmarkInstance,
    comparison: ComparisonReport,
    settings: BenchmarkSettings,
) -> tuple[BenchmarkRunRecord, ...]:
    """Convert canonical evidence without changing or widening its statuses."""
    if comparison.scenario_identity != comparison.results[0].evidence.scenario_identity:
        raise ValueError("comparison report and evidence identities differ")
    evidence = comparison.results[0].evidence
    if any(result.evidence != evidence for result in comparison.results):
        raise ValueError("all four policies must share exact comparison evidence")
    if evidence.seed != instance.seed:
        raise ValueError("comparison evidence seed differs from benchmark instance")
    if tuple(result.policy for result in comparison.results) != BENCHMARK_POLICIES:
        raise ValueError("comparison did not return the canonical four-policy set")
    expected_request_ids = tuple(
        request.id for request in sorted(instance.config.workload, key=lambda item: (item.arrival_minute, item.id))
    )
    if evidence.request_ids != expected_request_ids or evidence.denominator != len(expected_request_ids):
        raise ValueError("comparison evidence must use the exact workload and denominator")
    if tuple(request_id for request_id, _accepted in evidence.acceptance_by_request) != expected_request_ids:
        raise ValueError("comparison acceptance stream must use the exact workload order")
    if any(
        tuple(request_id for request_id, _status in result.request_statuses) != expected_request_ids
        or tuple(request_id for request_id, _wait in result.wait_minutes_by_request) != expected_request_ids
        for result in comparison.results
    ):
        raise ValueError("comparison results must use the exact workload order")

    canonical_config = scenario_config_to_dict(instance.config)
    config_identity = _stable_identity(canonical_config)
    acceptance_payload = {
        "seed": evidence.seed,
        "acceptance_probability": settings.acceptance_probability,
        "decisions": evidence.acceptance_by_request,
    }
    acceptance_stream_identity = _stable_identity(acceptance_payload)
    run_identity = _stable_identity(
        {
            "acceptance_stream_identity": acceptance_stream_identity,
            "config_identity": config_identity,
            "settings": asdict(settings),
        }
    )
    benchmark_scenario_identity = instance.scenario_identity or comparison.scenario_identity
    return tuple(
        BenchmarkRunRecord(
            scenario_id=instance.scenario_id,
            scenario_identity=benchmark_scenario_identity,
            seed=instance.seed,
            policy=result.policy,
            provenance=instance.provenance,
            settings=settings,
            run_identity=run_identity,
            config_identity=config_identity,
            canonical_config=canonical_config,
            acceptance_stream_seed=evidence.seed,
            acceptance_stream_identity=acceptance_stream_identity,
            acceptance_decisions=evidence.acceptance_by_request,
            denominator=evidence.denominator,
            request_statuses=result.request_statuses,
            wait_minutes_by_request=result.wait_minutes_by_request,
            metrics=_metrics_from_result(result.request_statuses, result.wait_minutes_by_request, result.metrics),
            profile_id=instance.profile_id,
            dataset_snapshot_id=instance.dataset_snapshot_id,
            generator_version=instance.generator_version,
            fault_schedule_identity=instance.fault_schedule_identity,
        )
        for result in comparison.results
    )


def aggregate_records(records: Sequence[BenchmarkRunRecord]) -> BenchmarkAggregate:
    """Aggregate only fields present in underlying canonical run evidence."""
    aggregates = []
    for policy in BENCHMARK_POLICIES:
        policy_records = tuple(record for record in records if record.policy is policy)
        denominator_total = sum(record.denominator for record in policy_records)
        served = sum(record.metrics.served_or_verified_feasible_count for record in policy_records)
        total_wait = sum(record.metrics.total_wait_minutes for record in policy_records)
        weighted_unserved_rate = (
            sum(record.metrics.unserved_rejected_rate * record.denominator for record in policy_records)
            / denominator_total
            if denominator_total
            else 0.0
        )
        aggregates.append(
            PolicyAggregate(
                policy=policy,
                run_count=len(policy_records),
                denominator_total=denominator_total,
                served_or_verified_feasible_count=served,
                rejected_count=sum(record.metrics.rejected_count for record in policy_records),
                unserved_count=sum(record.metrics.unserved_count for record in policy_records),
                max_wait_exceeded_count=sum(record.metrics.max_wait_exceeded_count for record in policy_records),
                proven_infeasible_count=sum(record.metrics.proven_infeasible_count for record in policy_records),
                unresolved_count=sum(record.metrics.unresolved_count for record in policy_records),
                total_wait_minutes=total_wait,
                average_wait_minutes=total_wait / served if served else 0.0,
                unserved_rejected_rate=weighted_unserved_rate,
                hard_constraint_violations=sum(record.metrics.hard_constraint_violations for record in policy_records),
            )
        )
    return BenchmarkAggregate(
        scenario_count=len({record.scenario_id for record in records}),
        instance_count=len({(record.scenario_id, record.seed) for record in records}),
        policy_run_count=len(records),
        by_policy=tuple(aggregates),
    )


def report_to_json(report: BenchmarkReport) -> str:
    """Serialize a report with stable key and list ordering."""
    return json.dumps(_jsonable(asdict(report)), indent=2, sort_keys=True) + "\n"


def write_json(report: BenchmarkReport, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report_to_json(report), encoding="utf-8", newline="\n")


def write_csv(report: BenchmarkReport, output_path: Path) -> None:
    """Write one dependency-free, machine-readable row per policy-run."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = (
        "scenario_id",
        "profile_id",
        "dataset_snapshot_id",
        "generator_version",
        "fault_schedule_identity",
        "scenario_identity",
        "seed",
        "policy",
        "provenance",
        "benchmark_settings_json",
        "run_identity",
        "config_identity",
        "canonical_config_json",
        "acceptance_stream_seed",
        "acceptance_stream_identity",
        "acceptance_decisions_json",
        "denominator",
        "request_statuses_json",
        "wait_minutes_by_request_json",
        "served_or_verified_feasible_count",
        "rejected_count",
        "unserved_count",
        "max_wait_exceeded_count",
        "proven_infeasible_count",
        "unresolved_count",
        "total_wait_minutes",
        "average_wait_minutes",
        "unserved_rejected_rate",
        "hard_constraint_violations",
        "result_status",
    )
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for record in report.runs:
            writer.writerow(
                {
                    "scenario_id": record.scenario_id,
                    "profile_id": record.profile_id,
                    "dataset_snapshot_id": record.dataset_snapshot_id,
                    "generator_version": record.generator_version,
                    "fault_schedule_identity": record.fault_schedule_identity,
                    "scenario_identity": record.scenario_identity,
                    "seed": record.seed,
                    "policy": record.policy.value,
                    "provenance": record.provenance.value,
                    "benchmark_settings_json": _compact_json(asdict(record.settings)),
                    "run_identity": record.run_identity,
                    "config_identity": record.config_identity,
                    "canonical_config_json": _compact_json(record.canonical_config),
                    "acceptance_stream_seed": record.acceptance_stream_seed,
                    "acceptance_stream_identity": record.acceptance_stream_identity,
                    "acceptance_decisions_json": _compact_json(record.acceptance_decisions),
                    "denominator": record.denominator,
                    "request_statuses_json": _compact_json(record.request_statuses),
                    "wait_minutes_by_request_json": _compact_json(record.wait_minutes_by_request),
                    **asdict(record.metrics),
                    "result_status": record.result_status.value,
                }
            )


def scenario_config_to_dict(config: ScenarioConfig) -> dict[str, Any]:
    """Encode all canonical ScenarioConfig values in a stable JSON-compatible form."""
    return {
        "kind": config.kind.value,
        "seed": config.seed,
        "stations": [
            {
                "id": station.id,
                "site_power_cap_kw": station.site_power_cap_kw,
                "chargers": [
                    {
                        "id": charger.id,
                        "connector_type": charger.connector_type.value,
                        "max_power_kw": charger.max_power_kw,
                        "status": charger.status.value,
                    }
                    for charger in station.chargers
                ],
            }
            for station in config.stations
        ],
        "travel_time_matrix": {
            origin_id: dict(sorted(minutes.items()))
            for origin_id, minutes in sorted(config.travel_time_matrix.minutes_by_origin.items())
        },
        "workload": [
            {
                "id": request.id,
                "origin_id": request.origin_id,
                "required_connector_type": request.required_connector_type.value,
                "required_energy_kwh": request.required_energy_kwh,
                "max_charge_power_kw": request.max_charge_power_kw,
                "arrival_minute": request.arrival_minute,
                "deadline_minute": request.deadline_minute,
                "max_wait_minutes": request.max_wait_minutes,
            }
            for request in config.workload
        ],
        "charger_failure_events": [
            {
                "station_id": event.station_id,
                "charger_id": event.charger_id,
                "occurred_minute": event.occurred_minute,
            }
            for event in config.charger_failure_events
        ],
        "charger_recovery_events": [
            {
                "station_id": event.station_id,
                "charger_id": event.charger_id,
                "occurred_minute": event.occurred_minute,
            }
            for event in config.charger_recovery_events
        ],
    }


def _metrics_from_result(
    request_statuses: tuple[tuple[str, str], ...],
    wait_minutes_by_request: tuple[tuple[str, int | None], ...],
    canonical_metrics: ScenarioMetrics,
) -> BenchmarkMetrics:
    counts = Counter(status for _request_id, status in request_statuses)
    waits = tuple(wait for _request_id, wait in wait_minutes_by_request if wait is not None)
    return BenchmarkMetrics(
        served_or_verified_feasible_count=counts["SERVED"] + counts["VERIFIED_FEASIBLE"],
        rejected_count=counts["REJECTED"],
        unserved_count=counts["UNSERVED"],
        max_wait_exceeded_count=counts["MAX_WAIT_EXCEEDED"],
        proven_infeasible_count=counts["PROVEN_INFEASIBLE"],
        unresolved_count=counts["UNRESOLVED"],
        total_wait_minutes=sum(waits),
        average_wait_minutes=canonical_metrics.average_wait_minutes,
        unserved_rejected_rate=canonical_metrics.unserved_rejected_rate,
        hard_constraint_violations=canonical_metrics.hard_constraint_violations,
    )


def _build_normal_demand(seed: int) -> ScenarioConfig:
    stations = _build_fixture_network(seed)
    return ScenarioConfig(
        kind=ScenarioKind.NORMAL_DEMAND,
        seed=seed,
        stations=stations,
        travel_time_matrix=_build_fixture_travel_times(seed, stations),
        workload=_build_fixture_workload(seed),
    )


def _build_uneven_demand(seed: int) -> ScenarioConfig:
    normal = _build_normal_demand(seed)
    workload = tuple(replace(request, origin_id="origin-001") for request in normal.workload)
    return ScenarioConfig(
        kind=ScenarioKind.UNEVEN_DEMAND,
        seed=seed,
        stations=normal.stations,
        travel_time_matrix=normal.travel_time_matrix,
        workload=workload,
    )


def _build_fixture_network(seed: int) -> tuple[Station, ...]:
    """Mirror the existing canonical synthetic fixture's default network scale."""
    rng = Random(seed)
    connectors = tuple(ConnectorType)
    return tuple(
        Station(
            id=f"station-{station_number:03d}",
            site_power_cap_kw=100.0,
            chargers=[
                Charger(
                    id=f"charger-{station_number:03d}-{charger_number:02d}",
                    connector_type=connectors[rng.randrange(len(connectors))],
                    max_power_kw=50.0,
                    status=ChargerStatus.AVAILABLE,
                )
                for charger_number in range(1, 3)
            ],
        )
        for station_number in range(1, 4)
    )


def _build_fixture_travel_times(seed: int, stations: tuple[Station, ...]) -> TravelTimeMatrix:
    rng = Random(seed)
    return TravelTimeMatrix(
        {
            f"origin-{origin_number:03d}": {station.id: rng.randint(5, 30) for station in stations}
            for origin_number in range(1, 4)
        }
    )


def _build_fixture_workload(seed: int) -> tuple[EVRequest, ...]:
    rng = Random(seed)
    connectors = tuple(ConnectorType)
    workload = []
    for request_number in range(1, 7):
        arrival_minute = rng.randint(0, 60)
        workload.append(
            EVRequest(
                id=f"request-{request_number:03d}",
                origin_id=f"origin-{rng.randint(1, 3):03d}",
                required_connector_type=connectors[rng.randrange(len(connectors))],
                required_energy_kwh=round(rng.uniform(10.0, 40.0), 2),
                max_charge_power_kw=50.0,
                arrival_minute=arrival_minute,
                deadline_minute=arrival_minute + 150,
                max_wait_minutes=30,
            )
        )
    return tuple(workload)


def _stable_identity(value: object) -> str:
    return hashlib.sha256(_compact_json(value).encode("utf-8")).hexdigest()


def _compact_json(value: object) -> str:
    return json.dumps(_jsonable(value), separators=(",", ":"), sort_keys=True)


def _jsonable(value: object) -> object:
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, tuple | list):
        return [_jsonable(item) for item in value]
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", nargs="+", type=int, default=list(DEFAULT_SEEDS))
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/benchmark"))
    parser.add_argument("--format", choices=("json", "csv", "both"), default="both")
    parser.add_argument("--scenario-filter", action="append")
    parser.add_argument("--profile", default="legacy")
    parser.add_argument("--k", type=int, default=1)
    parser.add_argument("--acceptance-probability", type=float, default=0.5)
    parser.add_argument("--recommendation-top-k", type=int, default=1)
    parser.add_argument(
        "--per-station-solve-limit-seconds",
        type=float,
        default=DEFAULT_OFFLINE_SOLVE_LIMIT_SECONDS,
    )
    parser.add_argument("--slot-minutes", type=int, default=15)
    parser.add_argument("--planning-horizon-minutes", type=int, default=120)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = BenchmarkSettings(
        k=args.k,
        acceptance_probability=args.acceptance_probability,
        recommendation_top_k=args.recommendation_top_k,
        per_station_solve_limit_seconds=args.per_station_solve_limit_seconds,
        slot_minutes=args.slot_minutes,
        planning_horizon_minutes=args.planning_horizon_minutes,
    )
    instances = (
        build_benchmark_matrix(args.seeds, scenario_filter=args.scenario_filter)
        if args.profile == "legacy"
        else profile_benchmark_matrix(args.profile, args.seeds)
    )
    report = run_benchmark(instances, settings)
    if args.format in ("json", "both"):
        write_json(report, args.output_dir / "benchmark.json")
    if args.format in ("csv", "both"):
        write_csv(report, args.output_dir / "benchmark.csv")
    print(
        f"completed {report.aggregate.instance_count} instances / "
        f"{report.aggregate.policy_run_count} policy-runs in {args.output_dir}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

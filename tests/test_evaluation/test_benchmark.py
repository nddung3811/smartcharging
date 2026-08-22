from __future__ import annotations

import csv
from dataclasses import replace

import pytest

from src.application.e2e_comparison import (
    ComparisonEvidence,
    ComparisonPolicy,
    ComparisonReport,
    ComparisonResult,
    _Obligation,
    _station_state,
)
from src.evaluation import ScenarioMetrics
from src.evaluation.benchmark import (
    BENCHMARK_POLICIES,
    DEFAULT_SEEDS,
    BenchmarkInstance,
    BenchmarkProvenance,
    aggregate_records,
    build_benchmark_matrix,
    default_benchmark_settings,
    profile_benchmark_matrix,
    records_from_comparison,
    report_to_json,
    run_benchmark,
    write_csv,
    write_json,
)
from src.optimization.contracts import ENERGY_TOLERANCE_KWH, ChargingSlice
from src.runtime.models import RollingOptimizationConfig
from tests.fixtures import make_normal_demand_bundle, make_uneven_demand_bundle


@pytest.fixture(scope="module")
def representative_reports():
    instances = build_benchmark_matrix((1,), scenario_filter=("normal-demand",))
    settings = default_benchmark_settings()
    return tuple(run_benchmark(instances, settings) for _ in range(10))


@pytest.fixture(scope="module")
def repeated_default_matrix_reports():
    instances = build_benchmark_matrix(DEFAULT_SEEDS)
    settings = default_benchmark_settings()
    return run_benchmark(instances, settings), run_benchmark(instances, settings)


def _project_residual(residual_energy_kwh: float):
    instance = build_benchmark_matrix((29,), scenario_filter=("normal-demand",))[0]
    config = instance.config
    station = config.stations[0]
    request = config.workload[0]
    current_minute = request.arrival_minute
    charging_slice = ChargingSlice(
        request.id,
        station.id,
        station.chargers[0].id,
        current_minute,
        current_minute + 1,
        residual_energy_kwh * 60.0,
    )
    projected_residual = (
        charging_slice.allocated_power_kw
        * (charging_slice.end_minute - max(current_minute, charging_slice.start_minute))
        / 60.0
    )
    state = _station_state(
        station.id,
        config,
        current_minute,
        (_Obligation(request, station.id, (charging_slice,)),),
        RollingOptimizationConfig(15, 120),
    )
    return projected_residual, state


def test_policy_set_is_exactly_the_canonical_four() -> None:
    assert BENCHMARK_POLICIES == (
        ComparisonPolicy.NEAREST_STATION,
        ComparisonPolicy.LEAST_LOADED,
        ComparisonPolicy.EARLIEST_COMPLETION,
        ComparisonPolicy.P036_OPTIMIZED,
    )


def test_comparison_projection_drops_positive_residual_below_energy_tolerance() -> None:
    residual, state = _project_residual(ENERGY_TOLERANCE_KWH / 2.0)

    assert 0 < residual < ENERGY_TOLERANCE_KWH
    assert state.sessions == ()


def test_comparison_projection_drops_residual_exactly_at_energy_tolerance() -> None:
    residual, state = _project_residual(ENERGY_TOLERANCE_KWH)

    assert residual == ENERGY_TOLERANCE_KWH
    assert state.sessions == ()


def test_comparison_projection_preserves_residual_above_energy_tolerance() -> None:
    residual, state = _project_residual(ENERGY_TOLERANCE_KWH * 2.0)

    assert residual > ENERGY_TOLERANCE_KWH
    assert len(state.sessions) == 1
    assert state.sessions[0].remaining_energy_kwh == pytest.approx(residual)
    state.validate()


def test_default_matrix_matches_existing_canonical_synthetic_fixtures() -> None:
    instances = build_benchmark_matrix((19,))
    by_id = {instance.scenario_id: instance for instance in instances}

    assert by_id["normal-demand"].config == make_normal_demand_bundle(seed=19).scenario_config
    assert by_id["uneven-demand"].config == make_uneven_demand_bundle(seed=19).scenario_config


def test_all_policies_share_exact_config_workload_acceptance_and_denominator(representative_reports) -> None:
    report = representative_reports[0]
    records = report.runs

    assert len(records) == 4
    assert len({record.config_identity for record in records}) == 1
    assert all(record.canonical_config is records[0].canonical_config for record in records)
    assert len({record.acceptance_stream_identity for record in records}) == 1
    assert len({record.acceptance_stream_seed for record in records}) == 1
    assert len({record.acceptance_decisions for record in records}) == 1
    assert len({record.denominator for record in records}) == 1
    expected_request_ids = tuple(request_id for request_id, _accepted in records[0].acceptance_decisions)
    assert all(
        tuple(request_id for request_id, _status in record.request_statuses) == expected_request_ids
        for record in records
    )
    assert records[0].denominator == len(expected_request_ids)


def test_fault_profile_benchmark_freezes_one_physical_timeline_for_all_policies() -> None:
    instance = profile_benchmark_matrix("acn_osrm_fault_smoke", (1,))[0]
    report = run_benchmark((instance,), default_benchmark_settings())

    assert instance.fault_schedule_identity is not None
    assert len(report.runs) == len(BENCHMARK_POLICIES)
    assert {record.config_identity for record in report.runs} == {report.runs[0].config_identity}
    assert {record.fault_schedule_identity for record in report.runs} == {instance.fault_schedule_identity}
    assert all(record.canonical_config is report.runs[0].canonical_config for record in report.runs)
    assert all(record.canonical_config["charger_failure_events"] for record in report.runs)
    assert all(record.canonical_config["charger_recovery_events"] for record in report.runs)

    expected_request_ids = tuple(
        request.id for request in sorted(instance.config.workload, key=lambda item: (item.arrival_minute, item.id))
    )
    assert all(
        tuple(request_id for request_id, _status in record.request_statuses) == expected_request_ids
        for record in report.runs
    )


def test_fault_profile_benchmark_is_deterministic_without_requiring_equal_policy_impacts() -> None:
    instance = profile_benchmark_matrix("acn_osrm_fault_smoke", (2,))[0]

    first = run_benchmark((instance,), default_benchmark_settings())
    repeated = run_benchmark((instance,), default_benchmark_settings())

    assert first == repeated
    assert {record.fault_schedule_identity for record in first.runs} == {instance.fault_schedule_identity}
    # Policies may legitimately produce different outcomes because the same failed charger
    # can be idle for one allocation and active for another. Fairness requires one timeline,
    # not equal policy metrics.
    assert tuple(record.policy for record in first.runs) == BENCHMARK_POLICIES


def test_representative_normal_demand_seed_one_is_stable_across_ten_runs(representative_reports) -> None:
    first = representative_reports[0]
    first_json = report_to_json(first)
    first_request_evidence = tuple(
        (
            record.request_statuses,
            record.wait_minutes_by_request,
            record.acceptance_decisions,
            record.denominator,
        )
        for record in first.runs
    )

    # Deliberately slow offline-evidence regression: no retry, sleep, or filtering.
    assert len(representative_reports) == 10
    for report in representative_reports:
        assert report == first
        assert report_to_json(report) == first_json
        assert (
            tuple(
                (
                    record.request_statuses,
                    record.wait_minutes_by_request,
                    record.acceptance_decisions,
                    record.denominator,
                )
                for record in report.runs
            )
            == first_request_evidence
        )


def test_complete_default_matrix_is_reproducible(repeated_default_matrix_reports, tmp_path) -> None:
    first, repeated = repeated_default_matrix_reports

    assert first.aggregate.instance_count == 10
    assert first.aggregate.policy_run_count == 40
    assert first == repeated
    assert report_to_json(first) == report_to_json(repeated)

    first_path = tmp_path / "first" / "benchmark.json"
    repeated_path = tmp_path / "repeated" / "benchmark.json"
    write_json(first, first_path)
    write_json(repeated, repeated_path)
    assert first_path.read_bytes() == repeated_path.read_bytes()


def test_unresolved_stays_distinct_from_proven_infeasible() -> None:
    base = build_benchmark_matrix((23,), scenario_filter=("normal-demand",))[0]
    config = replace(base.config, workload=base.config.workload[:2])
    instance = BenchmarkInstance(base.scenario_id, base.seed, base.provenance, config)
    request_ids = tuple(
        request.id for request in sorted(config.workload, key=lambda item: (item.arrival_minute, item.id))
    )
    evidence = ComparisonEvidence(
        scenario_identity="synthetic-unresolved-proof",
        seed=instance.seed,
        request_ids=request_ids,
        denominator=2,
        source="canonical typed comparison evidence",
        acceptance_by_request=tuple((request_id, True) for request_id in request_ids),
    )
    statuses = ((request_ids[0], "UNRESOLVED"), (request_ids[1], "PROVEN_INFEASIBLE"))
    results = tuple(
        ComparisonResult(
            policy=policy,
            metrics=ScenarioMetrics(0.0, 1.0, 0),
            request_statuses=statuses,
            wait_minutes_by_request=tuple((request_id, None) for request_id in request_ids),
            evidence=evidence,
        )
        for policy in ComparisonPolicy
    )
    report = ComparisonReport(evidence.scenario_identity, results)

    records = records_from_comparison(instance, report, default_benchmark_settings())

    assert all(record.metrics.unresolved_count == 1 for record in records)
    assert all(record.metrics.proven_infeasible_count == 1 for record in records)


def test_provenance_is_pure_synthetic(representative_reports) -> None:
    report = representative_reports[0]

    assert report.provenance is BenchmarkProvenance.PURE_SYNTHETIC
    assert {record.provenance for record in report.runs} == {BenchmarkProvenance.PURE_SYNTHETIC}


def test_aggregate_counts_equal_underlying_runs(representative_reports) -> None:
    report = representative_reports[0]
    aggregate = aggregate_records(report.runs)

    assert aggregate == report.aggregate
    assert aggregate.policy_run_count == len(report.runs)
    assert sum(item.run_count for item in aggregate.by_policy) == len(report.runs)
    for item in aggregate.by_policy:
        underlying = tuple(record for record in report.runs if record.policy is item.policy)
        assert item.denominator_total == sum(record.denominator for record in underlying)
        assert item.unresolved_count == sum(record.metrics.unresolved_count for record in underlying)
        assert item.proven_infeasible_count == sum(record.metrics.proven_infeasible_count for record in underlying)


def test_five_seed_matrix_has_expected_instances_and_policy_runs() -> None:
    matrix = build_benchmark_matrix(DEFAULT_SEEDS)
    configured_scenarios = {instance.scenario_id for instance in matrix}

    assert len(configured_scenarios) == 2
    assert len(matrix) == len(configured_scenarios) * 5 == 10
    assert len(matrix) * len(BENCHMARK_POLICIES) == 40


def test_csv_has_one_row_per_underlying_policy_run(representative_reports, tmp_path) -> None:
    report = representative_reports[0]
    output = tmp_path / "benchmark.csv"

    write_csv(report, output)

    with output.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == len(report.runs)
    assert [row["policy"] for row in rows] == [record.policy.value for record in report.runs]

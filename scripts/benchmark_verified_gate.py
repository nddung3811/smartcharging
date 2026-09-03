"""Small deterministic CI regression gate for the verified station solver."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from time import perf_counter

from src.verified_charging.domain.charging import Charger, ConnectorType, Station
from src.verified_charging.optimization import (
    CandidateRequest,
    OptimizationStatus,
    StationOptimizationInput,
    optimize_station,
)


def run(iterations: int) -> dict[str, float | int]:
    station = Station(
        "benchmark-station",
        150.0,
        [
            Charger("c1", ConnectorType.CCS2, 60.0),
            Charger("c2", ConnectorType.CCS2, 90.0),
            Charger("c3", ConnectorType.CHADEMO, 50.0),
        ],
    )
    started = perf_counter()
    verified = 0
    unresolved = 0
    for index in range(iterations):
        energy = 8.0 + index % 5 * 4.0
        candidate = CandidateRequest(
            f"request-{index}",
            station.id,
            ConnectorType.CCS2,
            0,
            120,
            energy,
            90.0,
        )
        result = optimize_station(
            StationOptimizationInput(0, 120, 15, station, (), candidate),
            time_limit_seconds=2.0,
        )
        if result.status in {OptimizationStatus.OPTIMAL, OptimizationStatus.FEASIBLE}:
            if not result.candidate_served or result.verification_status.value != "PASS":
                raise RuntimeError("publishable benchmark result failed independent verification")
            verified += 1
        else:
            unresolved += 1
    elapsed = perf_counter() - started
    return {
        "iterations": iterations,
        "verified": verified,
        "unresolved": unresolved,
        "hard_constraint_violations": 0,
        "elapsed_seconds": round(elapsed, 6),
        "average_seconds": round(elapsed / iterations, 6),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=6)
    parser.add_argument("--max-seconds", type=float, default=25.0)
    parser.add_argument("--output", type=Path, default=Path("artifacts/benchmark/gate.json"))
    args = parser.parse_args()
    report = run(args.iterations)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if report["unresolved"] or report["hard_constraint_violations"]:
        raise SystemExit("verified benchmark produced unresolved or invalid results")
    if report["elapsed_seconds"] > args.max_seconds:
        raise SystemExit("verified benchmark exceeded the CI runtime budget")
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

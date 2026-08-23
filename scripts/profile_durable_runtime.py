from __future__ import annotations

import argparse
import statistics
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from src.product.persistence import DurableRequestService, database_from_url


def percentile(values: list[float], ratio: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round((len(ordered) - 1) * ratio))]


def run_profile(*, request_count: int, concurrency: int) -> dict[str, float | int]:
    with tempfile.TemporaryDirectory(prefix="p036-profile-") as directory:
        database_url = f"sqlite:///{(Path(directory) / 'profile.db').as_posix()}"
        setup = database_from_url(database_url, app_env="test")
        setup.create_schema_for_test()
        setup.engine.dispose()

        def submit(index: int) -> tuple[str, float]:
            database = database_from_url(database_url, app_env="test")
            service = DurableRequestService(database)
            try:
                started = time.perf_counter()
                session_id = service.create_driver_session()
                request = service.create_request(
                    driver_session_id=session_id,
                    utterance=f"Profile request {index}",
                    idempotency_key=f"profile-request-{index}",
                    defer_optimization=True,
                )
                return request["request_id"], (time.perf_counter() - started) * 1000
            finally:
                database.engine.dispose()

        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            submitted = list(executor.map(submit, range(request_count)))

        reader = DurableRequestService(database_from_url(database_url, app_env="test"))
        read_durations: list[float] = []
        for request_id, _ in submitted:
            started = time.perf_counter()
            assert reader.get_request(request_id) is not None
            read_durations.append((time.perf_counter() - started) * 1000)
        reader.database.engine.dispose()
        submit_durations = [duration for _, duration in submitted]
        return {
            "requests": request_count,
            "concurrency": concurrency,
            "unique_requests": len({request_id for request_id, _ in submitted}),
            "submit_p95_ms": round(percentile(submit_durations, 0.95), 2),
            "submit_max_ms": round(max(submit_durations), 2),
            "read_p95_ms": round(percentile(read_durations, 0.95), 2),
            "submit_median_ms": round(statistics.median(submit_durations), 2),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Profile concurrent durable request submit/read on disposable local state")
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--concurrency", type=int, default=8)
    arguments = parser.parse_args()
    if arguments.requests < 1 or arguments.concurrency < 1:
        parser.error("requests and concurrency must be positive")
    result = run_profile(request_count=arguments.requests, concurrency=arguments.concurrency)
    print(" ".join(f"{key}={value}" for key, value in result.items()))


if __name__ == "__main__":
    main()

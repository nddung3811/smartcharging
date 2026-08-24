from __future__ import annotations

import argparse
import logging
import os
import socket
import time
from datetime import timedelta

from src.product.optimization_executor import LocationOptimizationExecutor
from src.product.persistence import OptimizationWorker, database_from_url, record_service_heartbeat

LOGGER = logging.getLogger("p036.optimization_worker")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the durable P-036 optimization worker")
    parser.add_argument("--once", action="store_true", help="Claim at most one job and exit")
    parser.add_argument("--poll-seconds", type=float, default=0.5)
    return parser


def main() -> None:
    logging.basicConfig(level=os.getenv("P036_LOG_LEVEL", "INFO"))
    arguments = build_parser().parse_args()
    database = database_from_url(
        os.getenv("DATABASE_URL", "sqlite:///./data/app.db"),
        app_env=os.getenv("APP_ENV", "development"),
    )
    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    worker = OptimizationWorker(
        database,
        LocationOptimizationExecutor(),
        worker_id=worker_id,
        claim_lease=timedelta(
            seconds=max(10.0, float(os.getenv("P036_OPTIMIZATION_CLAIM_LEASE_SECONDS", "120")))
        ),
    )
    while True:
        record_service_heartbeat(database, service_id=worker_id, service_kind="optimization_worker")
        processed = worker.run_once()
        if processed is not None:
            LOGGER.info("optimization_job_processed job_id=%s", processed)
        if arguments.once:
            return
        if processed is None:
            time.sleep(max(0.05, arguments.poll_seconds))


if __name__ == "__main__":
    main()

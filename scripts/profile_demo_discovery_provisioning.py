"""Measure SQL round-trips and phase timings for demo provisioning.

The target database must already contain a completed discovery snapshot.  This
tool does not import data, migrate schema, or contact an external provider.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
import tracemalloc
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable
from contextlib import ExitStack
from pathlib import Path
from typing import Any, TypeVar
from unittest.mock import patch

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.asyncio_compat import configure_windows_selector_event_loop
from src.core.database import AsyncSessionLocal, engine
from src.repositories.catalog import ChargerTypeRepository
from src.repositories.station import StationRepository
from src.services import demo_discovery_provisioning as provisioning
from src.services.station import StationService

ResultT = TypeVar("ResultT")


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-name", default="vgreen-clean-supply")
    parser.add_argument("--dataset-version", required=True)
    parser.add_argument("--batch-size", type=int, default=250)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


class TimingCollector:
    def __init__(self) -> None:
        self.seconds: dict[str, float] = defaultdict(float)
        self.calls: Counter[str] = Counter()
        self.batch_elapsed_seconds: list[float] = []
        self._last_commit_finished = time.perf_counter()

    def wrap_async(
        self,
        name: str,
        function: Callable[..., Awaitable[ResultT]],
        *,
        record_batch: bool = False,
    ) -> Callable[..., Awaitable[ResultT]]:
        async def measured(*args: Any, **kwargs: Any) -> ResultT:
            started = time.perf_counter()
            try:
                return await function(*args, **kwargs)
            finally:
                finished = time.perf_counter()
                self.seconds[name] += finished - started
                self.calls[name] += 1
                if record_batch:
                    self.batch_elapsed_seconds.append(finished - self._last_commit_finished)
                    self._last_commit_finished = finished

        return measured


class SQLCollector:
    def __init__(self) -> None:
        self.statements = 0
        self.statement_bytes = 0
        self.seconds = 0.0
        self.kinds: Counter[str] = Counter()
        self._started: list[float] = []

    def before(self, conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        del conn, cursor, context, many
        self.statements += 1
        self.statement_bytes += len(statement.encode("utf-8")) + _parameter_size(parameters)
        self.kinds[statement.lstrip().split(None, 1)[0].upper()] += 1
        self._started.append(time.perf_counter())

    def after(self, conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        del conn, cursor, statement, parameters, context, many
        self.seconds += time.perf_counter() - self._started.pop()


def _parameter_size(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, dict):
        return sum(len(str(key)) + _parameter_size(item) for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return sum(_parameter_size(item) for item in value)
    return len(str(value).encode("utf-8"))


async def _run(args: argparse.Namespace) -> dict[str, Any]:
    sql = SQLCollector()
    timings = TimingCollector()
    event.listen(engine.sync_engine, "before_cursor_execute", sql.before)
    event.listen(engine.sync_engine, "after_cursor_execute", sql.after)
    try:
        with ExitStack() as stack:
            stack.enter_context(
                patch.object(
                    provisioning,
                    "_load_and_validate_templates",
                    timings.wrap_async("validate_templates", provisioning._load_and_validate_templates),
                )
            )
            stack.enter_context(
                patch.object(
                    StationService,
                    "provision",
                    timings.wrap_async("station_provision", StationService.provision),
                )
            )
            stack.enter_context(
                patch.object(
                    StationRepository,
                    "get_by_code",
                    timings.wrap_async("lookup_station_code", StationRepository.get_by_code),
                )
            )
            stack.enter_context(
                patch.object(
                    ChargerTypeRepository,
                    "get_published",
                    timings.wrap_async("lookup_template", ChargerTypeRepository.get_published),
                )
            )
            stack.enter_context(
                patch.object(
                    StationRepository,
                    "create",
                    timings.wrap_async("flush_station", StationRepository.create),
                )
            )
            stack.enter_context(
                patch.object(
                    StationRepository,
                    "get_design",
                    timings.wrap_async("reload_design", StationRepository.get_design),
                )
            )
            stack.enter_context(
                patch.object(
                    AsyncSession,
                    "flush",
                    timings.wrap_async("flush_total", AsyncSession.flush),
                )
            )
            stack.enter_context(
                patch.object(
                    AsyncSession,
                    "commit",
                    timings.wrap_async("commit", AsyncSession.commit, record_batch=True),
                )
            )
            tracemalloc.start()
            started = time.perf_counter()
            async with AsyncSessionLocal() as session:
                report = await provisioning.provision_demo_discovery_network(
                    session,
                    dataset_name=args.dataset_name,
                    dataset_version=args.dataset_version,
                    environment="testing",
                    batch_size=args.batch_size,
                )
            elapsed = time.perf_counter() - started
            _, peak_memory = tracemalloc.get_traced_memory()
            tracemalloc.stop()
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", sql.before)
        event.remove(engine.sync_engine, "after_cursor_execute", sql.after)

    selected = report.selected
    nested = sum(
        timings.seconds[name] for name in ("lookup_station_code", "lookup_template", "flush_station", "reload_design")
    )
    return {
        "dataset_name": args.dataset_name,
        "dataset_version": args.dataset_version,
        "batch_size": args.batch_size,
        "elapsed_seconds": round(elapsed, 6),
        "report": report.as_dict(),
        "sql": {
            "statements": sql.statements,
            "statement_kinds": dict(sorted(sql.kinds.items())),
            "statement_bytes": sql.statement_bytes,
            "database_seconds": round(sql.seconds, 6),
            "statements_per_100_selected": round(sql.statements * 100 / selected, 3) if selected else 0,
            "statements_per_1000_selected": round(sql.statements * 1000 / selected, 3) if selected else 0,
        },
        "timings": {
            "seconds": {key: round(value, 6) for key, value in sorted(timings.seconds.items())},
            "calls": dict(sorted(timings.calls.items())),
            "station_provision_unattributed_seconds": round(max(0.0, timings.seconds["station_provision"] - nested), 6),
            "batch_elapsed_seconds": [round(value, 6) for value in timings.batch_elapsed_seconds],
        },
        "peak_tracemalloc_bytes": peak_memory,
    }


def main() -> int:
    configure_windows_selector_event_loop()
    args = _arguments()
    report = asyncio.run(_run(args))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "output": str(args.output),
                "elapsed_seconds": report["elapsed_seconds"],
                "sql_statements": report["sql"]["statements"],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

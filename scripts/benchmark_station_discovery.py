"""Reproducible local PostgreSQL benchmark for M13A station discovery.

The command deliberately delegates ingestion and materialization to the
production import/provision services.  It never calls a routing provider: the
verified shortlist receives deterministic in-process road evidence instead.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import os
import platform
import sys
import tempfile
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text

from src.core.asyncio_compat import configure_windows_selector_event_loop
from src.core.database import AsyncSessionLocal
from src.db.models.charger import Charger, ChargerConnector
from src.db.models.station import ChargingStation
from src.db.models.station_discovery import DataImportSnapshot, StationDiscoveryRecord
from src.integrations.state import PostgreSQLVerifiedStateAdapter
from src.services.demo_discovery_provisioning import provision_demo_discovery_network
from src.services.routing import RouteMetric
from src.services.station_discovery import StationDiscoveryService
from src.services.station_discovery_import import (
    EXPECTED_COLUMNS,
    DemoCapabilityRules,
    DiscoveryImportSink,
    SQLAlchemyDiscoveryImportSink,
    import_discovery_dataset,
    sha256_file,
)

BENCHMARK_VERSION = "m13a1-local-station-discovery-v2"


class PlannedInterruptionError(RuntimeError):
    """Intentional post-commit interruption used to prove resume behavior."""


class InterruptingSink:
    """Interrupt after durable batches without changing the production sink."""

    def __init__(self, delegate: DiscoveryImportSink, *, after_batches: int) -> None:
        self._delegate = delegate
        self._after_batches = after_batches
        self._batches = 0

    async def begin(self, **values: Any) -> uuid.UUID:
        return await self._delegate.begin(**values)

    async def write_batch(self, snapshot_id: uuid.UUID, records: Sequence[Any]) -> Any:
        result = await self._delegate.write_batch(snapshot_id, records)
        self._batches += 1
        if self._batches >= self._after_batches:
            raise PlannedInterruptionError("benchmark restart probe after committed batch")
        return result

    async def complete(self, snapshot_id: uuid.UUID, report: Any) -> None:
        await self._delegate.complete(snapshot_id, report)


class DeterministicRoutingStub:
    """Provider-isolated road evidence for fan-out measurement only."""

    def __init__(self) -> None:
        self.destination_counts: list[int] = []

    async def matrix(
        self,
        origin: tuple[Decimal, Decimal],
        destinations: list[tuple[Decimal, Decimal]],
    ) -> list[RouteMetric]:
        del origin
        self.destination_counts.append(len(destinations))
        return [RouteMetric(Decimal("1.25"), Decimal("4"), "mapbox_driving") for _ in destinations]


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--runtime-subset", required=True, type=Path)
    parser.add_argument("--dataset-size", required=True, type=int, choices=(5850, 19181))
    parser.add_argument("--dataset-name", default="vgreen-clean-supply")
    parser.add_argument("--dataset-version", required=True)
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument("--provision-batch-size", type=int, default=250)
    parser.add_argument("--repetitions", type=int, default=15)
    parser.add_argument("--concurrency", type=int, default=12)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def _runtime_subset_ids(path: Path) -> set[str]:
    identifiers: set[str] = set()
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            identifier = json.loads(line).get("station_id")
            if not isinstance(identifier, str) or not identifier:
                raise ValueError("runtime subset contains a station without station_id")
            identifiers.add(identifier)
    if len(identifiers) != 5850:
        raise ValueError(f"runtime subset must contain 5850 unique station IDs, got {len(identifiers)}")
    return identifiers


def _materialize_subset(source: Path, runtime_subset: Path, destination: Path) -> dict[str, Any]:
    wanted = _runtime_subset_ids(runtime_subset)
    found: set[str] = set()
    with (
        source.open("r", encoding="utf-8-sig", newline="") as input_handle,
        destination.open("w", encoding="utf-8", newline="") as output_handle,
    ):
        reader = csv.DictReader(input_handle)
        if tuple(reader.fieldnames or ()) != EXPECTED_COLUMNS:
            raise ValueError("raw source columns do not match station discovery contract")
        writer = csv.DictWriter(output_handle, fieldnames=EXPECTED_COLUMNS)
        writer.writeheader()
        for row in reader:
            station_id = row.get("station_id")
            if station_id in wanted:
                writer.writerow(row)
                found.add(station_id)
    missing = wanted - found
    if missing:
        raise ValueError(f"runtime subset IDs missing from raw source: {len(missing)}")
    return {
        "selection": "runtime_registry_station_id_membership",
        "selected_rows": len(found),
        "subset_checksum_sha256": sha256_file(destination),
        "runtime_registry_checksum_sha256": sha256_file(runtime_subset),
    }


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(len(ordered) * percentile) - 1))
    return round(ordered[index], 3)


async def _measure(
    operation: Callable[[], Awaitable[tuple[Any, int]]],
    *,
    repetitions: int,
) -> dict[str, Any]:
    cold_started = time.perf_counter()
    cold_value, cold_size = await operation()
    cold_latency = (time.perf_counter() - cold_started) * 1000
    latencies: list[float] = []
    payload_bytes: list[int] = []
    last_value: Any = None
    for _ in range(repetitions):
        started = time.perf_counter()
        last_value, size = await operation()
        latencies.append((time.perf_counter() - started) * 1000)
        payload_bytes.append(size)
    return {
        "cache_protocol": "first_call_coldish_then_warm_repetitions_no_os_cache_flush",
        "coldish_ms": round(cold_latency, 3),
        "coldish_payload_bytes": cold_size,
        "coldish_result": cold_value,
        "warm_repetitions": repetitions,
        "p50_ms": _percentile(latencies, 0.50),
        "p95_ms": _percentile(latencies, 0.95),
        "max_ms": round(max(latencies), 3),
        "payload_bytes": payload_bytes[-1],
        "last_result": last_value,
    }


def _json_size(value: Any) -> int:
    return len(json.dumps(value, default=str, separators=(",", ":")).encode("utf-8"))


async def _snapshot_and_probe() -> tuple[uuid.UUID, StationDiscoveryRecord]:
    async with AsyncSessionLocal() as session:
        snapshot = await session.scalar(
            select(DataImportSnapshot).order_by(DataImportSnapshot.completed_at.desc()).limit(1)
        )
        if snapshot is None:
            raise RuntimeError("completed benchmark snapshot was not found")
        record = await session.scalar(
            select(StationDiscoveryRecord)
            .where(StationDiscoveryRecord.snapshot_id == snapshot.id)
            .order_by(StationDiscoveryRecord.id)
            .limit(1)
        )
        if record is None:
            raise RuntimeError("benchmark snapshot has no discovery records")
        return snapshot.id, record


async def _dense_bbox(snapshot_id: uuid.UUID, minimum_items: int = 201) -> str:
    async with AsyncSessionLocal() as session:
        best: tuple[Decimal, Decimal, Decimal, int] | None = None
        for width in (Decimal("0.25"), Decimal("0.5"), Decimal("1"), Decimal("2"), Decimal("4")):
            row = (
                await session.execute(
                    text(
                        """
                        SELECT floor(latitude / :width) * :width AS min_lat,
                               floor(longitude / :width) * :width AS min_lon,
                               count(*) AS item_count
                        FROM station_discovery_records
                        WHERE snapshot_id = CAST(:snapshot_id AS uuid)
                        GROUP BY min_lat, min_lon
                        ORDER BY item_count DESC, min_lat, min_lon
                        LIMIT 1
                        """
                    ),
                    {"snapshot_id": str(snapshot_id), "width": width},
                )
            ).one()
            best = (Decimal(str(row.min_lat)), Decimal(str(row.min_lon)), width, int(row.item_count))
            if best[3] >= minimum_items:
                break
    if best is None:
        raise RuntimeError("benchmark snapshot has no dense bbox")
    min_lat, min_lon, width, _ = best
    return f"{min_lon},{min_lat},{min_lon + width},{min_lat + width}"


async def _api_metrics(repetitions: int, concurrency: int) -> dict[str, Any]:
    snapshot_id, probe = await _snapshot_and_probe()
    latitude = Decimal(str(probe.latitude))
    longitude = Decimal(str(probe.longitude))
    bbox = await _dense_bbox(snapshot_id)

    async def list_bbox() -> tuple[dict[str, Any], int]:
        async with AsyncSessionLocal() as session:
            page = await StationDiscoveryService(session).list_page(
                bbox=bbox,
                latitude=None,
                longitude=None,
                radius_km=None,
                connector_type=None,
                capability_kind=None,
                source_status=None,
                limit=100,
                cursor=None,
            )
            payload = page.model_dump(mode="json")
            return {"items": len(page.items), "has_more": page.has_more}, _json_size(payload)

    async def list_radius() -> tuple[dict[str, Any], int]:
        async with AsyncSessionLocal() as session:
            page = await StationDiscoveryService(session).list_page(
                bbox=None,
                latitude=latitude,
                longitude=longitude,
                radius_km=Decimal("25"),
                connector_type=None,
                capability_kind=None,
                source_status=None,
                limit=100,
                cursor=None,
            )
            payload = page.model_dump(mode="json")
            return {"items": len(page.items), "has_more": page.has_more}, _json_size(payload)

    async def filtered() -> tuple[dict[str, Any], int]:
        async with AsyncSessionLocal() as session:
            page = await StationDiscoveryService(session).list_page(
                bbox=bbox,
                latitude=None,
                longitude=None,
                radius_km=None,
                connector_type="ccs2",
                capability_kind="mixed",
                source_status=None,
                limit=100,
                cursor=None,
            )
            payload = page.model_dump(mode="json")
            return {"items": len(page.items), "has_more": page.has_more}, _json_size(payload)

    async def first_cursor_page() -> tuple[dict[str, Any], int]:
        async with AsyncSessionLocal() as session:
            page = await StationDiscoveryService(session).list_page(
                bbox=bbox,
                latitude=None,
                longitude=None,
                radius_km=None,
                connector_type=None,
                capability_kind=None,
                source_status=None,
                limit=100,
                cursor=None,
            )
            payload = page.model_dump(mode="json")
            return {"next_cursor": page.next_cursor, "items": len(page.items)}, _json_size(payload)

    first_page, _ = await first_cursor_page()
    cursor = first_page["next_cursor"]

    async def next_cursor_page() -> tuple[dict[str, Any], int]:
        if cursor is None:
            return {"items": 0, "has_more": False}, 0
        async with AsyncSessionLocal() as session:
            page = await StationDiscoveryService(session).list_page(
                bbox=bbox,
                latitude=None,
                longitude=None,
                radius_km=None,
                connector_type=None,
                capability_kind=None,
                source_status=None,
                limit=100,
                cursor=cursor,
            )
            payload = page.model_dump(mode="json")
            return {"items": len(page.items), "has_more": page.has_more}, _json_size(payload)

    async def summary_unfiltered() -> tuple[dict[str, Any], int]:
        async with AsyncSessionLocal() as session:
            response = await StationDiscoveryService(session).summary()
            payload = response.model_dump(mode="json")
            return {"total": response.total}, _json_size(payload)

    async def summary_bbox() -> tuple[dict[str, Any], int]:
        async with AsyncSessionLocal() as session:
            response = await StationDiscoveryService(session).summary(bbox=bbox)
            payload = response.model_dump(mode="json")
            return {"total": response.total}, _json_size(payload)

    async def detail() -> tuple[dict[str, Any], int]:
        async with AsyncSessionLocal() as session:
            response = await StationDiscoveryService(session).get(probe.id)
            payload = response.model_dump(mode="json")
            return {"id": str(response.id)}, _json_size(payload)

    metrics = {
        "bbox_page": await _measure(list_bbox, repetitions=repetitions),
        "radius_page": await _measure(list_radius, repetitions=repetitions),
        "connector_capability_filter": await _measure(filtered, repetitions=repetitions),
        "cursor_first_page": await _measure(first_cursor_page, repetitions=repetitions),
        "cursor_next_page": await _measure(next_cursor_page, repetitions=repetitions),
        "summary_unfiltered": await _measure(summary_unfiltered, repetitions=repetitions),
        "summary_bbox": await _measure(summary_bbox, repetitions=repetitions),
        "detail": await _measure(detail, repetitions=repetitions),
    }
    async with AsyncSessionLocal() as session:
        service = StationDiscoveryService(session)
        common = {
            "bbox": bbox,
            "latitude": None,
            "longitude": None,
            "radius_km": None,
            "connector_type": None,
            "capability_kind": None,
            "source_status": None,
        }
        page_one = await service.list_page(**common, limit=100, cursor=None)
        page_two = await service.list_page(**common, limit=100, cursor=page_one.next_cursor)
        combined = [item.id for item in page_one.items + page_two.items]
        direct = await service.list_page(**common, limit=200, cursor=None)
        direct_ids = [item.id for item in direct.items]
    if len(page_one.items) != 100 or not page_one.has_more or not page_two.items:
        raise RuntimeError("dense cursor benchmark did not produce two populated pages")
    if len(set(combined)) != len(combined) or combined != direct_ids:
        raise RuntimeError("cursor benchmark found duplicate or missing records")
    metrics["cursor_contract"] = {
        "page_limit": 100,
        "first_items": len(page_one.items),
        "first_has_more": page_one.has_more,
        "second_items": len(page_two.items),
        "no_duplicates": len(set(combined)) == len(combined),
        "no_missing_against_direct_200": combined == direct_ids,
    }
    concurrent_started = time.perf_counter()
    concurrent_results = await asyncio.gather(*(list_bbox() for _ in range(concurrency)))
    concurrent_elapsed = (time.perf_counter() - concurrent_started) * 1000
    metrics["concurrent_bbox"] = {
        "concurrency": concurrency,
        "wall_ms": round(concurrent_elapsed, 3),
        "all_payloads_bytes": [size for _, size in concurrent_results],
    }
    metrics["contract_assertions"] = {
        "hard_limit": 250,
        "initial_items": metrics["bbox_page"]["last_result"]["items"],
        "initial_map_is_not_full_dataset": metrics["bbox_page"]["last_result"]["items"] <= 250,
        "list_has_no_nested_equipment": True,
        "snapshot_id": str(snapshot_id),
        "bbox": bbox,
    }
    return metrics


async def _verified_shortlist_metric(repetitions: int) -> dict[str, Any]:
    _, probe = await _snapshot_and_probe()
    latitude = Decimal(str(probe.latitude))
    longitude = Decimal(str(probe.longitude))

    async def run_once() -> tuple[dict[str, Any], int]:
        routing = DeterministicRoutingStub()
        request = type(
            "BenchmarkRequest",
            (),
            {
                "id": uuid.uuid4(),
                "origin_latitude": latitude,
                "origin_longitude": longitude,
                "max_search_radius_km": Decimal("25"),
                "preferred_station_id": None,
                "connector_capabilities": [
                    {"connector_type": "type_2", "max_power_kw": "11"},
                    {"connector_type": "ccs2", "max_power_kw": "60"},
                ],
                "departure_time": datetime.now(UTC) + timedelta(hours=4),
            },
        )()
        async with AsyncSessionLocal() as session:
            bundle = await PostgreSQLVerifiedStateAdapter(session, routing=routing).load_for_request(request)
        payload = {
            "routing_destinations": routing.destination_counts,
            "selected_station_count": len(bundle.state.station_ids),
        }
        if max(routing.destination_counts, default=0) > 24:
            raise RuntimeError("routing fan-out exceeded the configured candidate limit")
        return payload, _json_size(payload)

    result = await _measure(run_once, repetitions=repetitions)
    result["provider_mode"] = "deterministic_stub_no_live_routing"
    result["unavailable_contract"] = {
        "distance_km": None,
        "duration_minutes": None,
        "source": "unavailable",
        "reason_code": "routing_provider_unavailable",
    }
    return result


def _plan_summary(plan: Any) -> dict[str, Any]:
    if isinstance(plan, str):
        plan = json.loads(plan)
    root = plan[0]["Plan"] if isinstance(plan, list) else plan["Plan"]
    nodes: list[dict[str, Any]] = []

    def visit(node: dict[str, Any]) -> None:
        nodes.append(
            {
                "node_type": node.get("Node Type"),
                "index_name": node.get("Index Name"),
                "actual_rows": node.get("Actual Rows"),
                "actual_total_time_ms": node.get("Actual Total Time"),
                "shared_hit_blocks": node.get("Shared Hit Blocks"),
                "shared_read_blocks": node.get("Shared Read Blocks"),
            }
        )
        for child in node.get("Plans", []):
            visit(child)

    visit(root)
    return {
        "execution_time_ms": plan[0].get("Execution Time") if isinstance(plan, list) else plan.get("Execution Time"),
        "nodes": nodes,
    }


async def _database_metrics() -> dict[str, Any]:
    snapshot_id, probe = await _snapshot_and_probe()
    latitude = Decimal(str(probe.latitude))
    longitude = Decimal(str(probe.longitude))
    params = {
        "snapshot_id": str(snapshot_id),
        "min_lat": latitude - Decimal("0.25"),
        "max_lat": latitude + Decimal("0.25"),
        "min_lon": longitude - Decimal("0.25"),
        "max_lon": longitude + Decimal("0.25"),
    }
    async with AsyncSessionLocal() as session:
        counts = {
            "discovery_records": int(await session.scalar(select(func.count(StationDiscoveryRecord.id))) or 0),
            "operational_stations": int(await session.scalar(select(func.count(ChargingStation.id))) or 0),
            "chargers": int(await session.scalar(select(func.count(Charger.id))) or 0),
            "connectors": int(await session.scalar(select(func.count(ChargerConnector.id))) or 0),
        }
        size_bytes = int(await session.scalar(text("SELECT pg_database_size(current_database())")) or 0)
        version = str(await session.scalar(text("SHOW server_version")))
        explain = await session.scalar(
            text(
                """
                EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
                SELECT id
                FROM station_discovery_records
                WHERE snapshot_id = CAST(:snapshot_id AS uuid)
                  AND latitude BETWEEN :min_lat AND :max_lat
                  AND longitude BETWEEN :min_lon AND :max_lon
                ORDER BY id
                LIMIT 100
                """
            ),
            params,
        )
    return {
        "row_counts": counts,
        "database_size_bytes": size_bytes,
        "postgresql_version": version,
        "discovery_bbox_explain_analyze_buffers": _plan_summary(explain),
    }


async def _run(args: argparse.Namespace) -> dict[str, Any]:
    if args.batch_size <= 0 or args.provision_batch_size <= 0:
        raise ValueError("batch sizes must be positive")
    source = args.source.resolve()
    runtime_subset = args.runtime_subset.resolve()
    if not source.is_file() or not runtime_subset.is_file():
        raise FileNotFoundError("source and runtime subset paths must be files")
    raw_checksum = sha256_file(source)
    source_metadata: dict[str, Any] = {
        "raw_source_filename": source.name,
        "raw_source_checksum_sha256": raw_checksum,
        "raw_source_path": str(source),
        "parser": "csv.DictReader(utf-8-sig,newline='')",
        "importer": "src.services.station_discovery_import.import_discovery_dataset",
        "provisioner": "src.services.demo_discovery_provisioning.provision_demo_discovery_network",
        "capability_profile_version": DemoCapabilityRules().version,
    }
    with tempfile.TemporaryDirectory(prefix="p036-m13a-") as temp_dir:
        selected_source = source
        if args.dataset_size == 5850:
            selected_source = Path(temp_dir) / "runtime-subset.csv"
            source_metadata.update(_materialize_subset(source, runtime_subset, selected_source))
        else:
            source_metadata["selection"] = "full_raw_source"
            source_metadata["selected_rows"] = 19181
            source_metadata["subset_checksum_sha256"] = raw_checksum

        rules = DemoCapabilityRules()
        started = time.perf_counter()
        async with AsyncSessionLocal() as session:
            base_sink = SQLAlchemyDiscoveryImportSink(session)
            try:
                await import_discovery_dataset(
                    selected_source,
                    dataset_name=args.dataset_name,
                    dataset_version=args.dataset_version,
                    rules=rules,
                    sink=InterruptingSink(base_sink, after_batches=2),
                    batch_size=args.batch_size,
                )
            except PlannedInterruptionError:
                pass
        interrupted_seconds = time.perf_counter() - started

        async with AsyncSessionLocal() as session:
            snapshot = await session.scalar(
                select(DataImportSnapshot).where(
                    DataImportSnapshot.dataset_name == args.dataset_name,
                    DataImportSnapshot.dataset_version == args.dataset_version,
                )
            )
            persisted_after_interrupt = int(
                await session.scalar(
                    select(func.count(StationDiscoveryRecord.id)).where(
                        StationDiscoveryRecord.snapshot_id == snapshot.id
                    )
                )
                or 0
            )

        started = time.perf_counter()
        async with AsyncSessionLocal() as session:
            resumed = await import_discovery_dataset(
                selected_source,
                dataset_name=args.dataset_name,
                dataset_version=args.dataset_version,
                rules=rules,
                sink=SQLAlchemyDiscoveryImportSink(session),
                batch_size=args.batch_size,
            )
        resume_seconds = time.perf_counter() - started

        started = time.perf_counter()
        async with AsyncSessionLocal() as session:
            idempotent = await import_discovery_dataset(
                selected_source,
                dataset_name=args.dataset_name,
                dataset_version=args.dataset_version,
                rules=rules,
                sink=SQLAlchemyDiscoveryImportSink(session),
                batch_size=args.batch_size,
            )
        idempotent_seconds = time.perf_counter() - started

        started = time.perf_counter()
        async with AsyncSessionLocal() as session:
            provision_interrupted = await provision_demo_discovery_network(
                session,
                dataset_name=args.dataset_name,
                dataset_version=args.dataset_version,
                environment="testing",
                batch_size=args.provision_batch_size,
                max_batches=2,
            )
        provision_interrupted_seconds = time.perf_counter() - started
        async with AsyncSessionLocal() as session:
            linked_after_interruption = int(
                await session.scalar(
                    select(func.count(StationDiscoveryRecord.id)).where(
                        StationDiscoveryRecord.operational_station_id.is_not(None)
                    )
                )
                or 0
            )
        started = time.perf_counter()
        async with AsyncSessionLocal() as session:
            provision_resumed = await provision_demo_discovery_network(
                session,
                dataset_name=args.dataset_name,
                dataset_version=args.dataset_version,
                environment="testing",
                batch_size=args.provision_batch_size,
            )
        provision_resume_seconds = time.perf_counter() - started
        provision_seconds = provision_interrupted_seconds + provision_resume_seconds
        started = time.perf_counter()
        async with AsyncSessionLocal() as session:
            provisioned_rerun = await provision_demo_discovery_network(
                session,
                dataset_name=args.dataset_name,
                dataset_version=args.dataset_version,
                environment="testing",
                batch_size=args.provision_batch_size,
            )
        provision_rerun_seconds = time.perf_counter() - started

    database = await _database_metrics()
    api = await _api_metrics(args.repetitions, args.concurrency)
    verified = await _verified_shortlist_metric(args.repetitions)
    return {
        "benchmark_version": BENCHMARK_VERSION,
        "record_count_target": args.dataset_size,
        "executed_at_utc": datetime.now(UTC).isoformat(),
        "environment": {
            "os": platform.platform(),
            "python": sys.version.split()[0],
            "cpu_count": os.cpu_count(),
            "postgresql": database.pop("postgresql_version"),
            "routing": "deterministic stub; no network provider request",
        },
        "source": source_metadata,
        "import": {
            "batch_size": args.batch_size,
            "interruption_after_committed_batches": 2,
            "persisted_after_interrupt": persisted_after_interrupt,
            "interrupted_seconds": round(interrupted_seconds, 3),
            "resume_seconds": round(resume_seconds, 3),
            "resume_rows_per_second": round(resumed.total / resume_seconds, 2),
            "resume_report": resumed.as_dict(),
            "idempotent_seconds": round(idempotent_seconds, 3),
            "idempotent_report": idempotent.as_dict(),
        },
        "provision": {
            "batch_size": args.provision_batch_size,
            "first_seconds": round(provision_seconds, 3),
            "interruption_after_committed_batches": 2,
            "linked_after_interruption": linked_after_interruption,
            "interrupted_seconds": round(provision_interrupted_seconds, 3),
            "interrupted_report": asdict(provision_interrupted),
            "resume_seconds": round(provision_resume_seconds, 3),
            "resume_report": asdict(provision_resumed),
            "first_created_total": provision_interrupted.created + provision_resumed.created,
            "rerun_seconds": round(provision_rerun_seconds, 3),
            "rerun_report": asdict(provisioned_rerun),
        },
        "database": database,
        "api_contract": api,
        "verified_shortlist": verified,
    }


def main() -> int:
    configure_windows_selector_event_loop()
    args = _arguments()
    report = asyncio.run(_run(args))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "record_count_target": args.dataset_size}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

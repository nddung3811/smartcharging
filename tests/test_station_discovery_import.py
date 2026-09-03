from __future__ import annotations

import csv
import uuid
from pathlib import Path

import pytest

from src.core.connectors import ConnectorType
from src.services.station_discovery_import import (
    BatchImportResult,
    DemoCapabilityRules,
    DiscoveryImportSink,
    ImportReport,
    ParsedDiscoveryRecord,
    build_demo_capability,
    import_discovery_dataset,
)


class _MemorySink(DiscoveryImportSink):
    def __init__(self) -> None:
        self.snapshot_id = uuid.uuid4()
        self.identity: tuple[str, str, str, str] | None = None
        self.records: dict[str, ParsedDiscoveryRecord] = {}
        self.completed: list[ImportReport] = []

    async def begin(
        self,
        *,
        dataset_name: str,
        dataset_version: str,
        checksum_sha256: str,
        source_identity: dict[str, object],
        capability_profile_version: str,
    ) -> uuid.UUID:
        del source_identity
        identity = (
            dataset_name,
            dataset_version,
            checksum_sha256,
            capability_profile_version,
        )
        if self.identity is None:
            self.identity = identity
        assert self.identity == identity
        return self.snapshot_id

    async def write_batch(
        self,
        snapshot_id: uuid.UUID,
        records: list[ParsedDiscoveryRecord],
    ) -> BatchImportResult:
        assert snapshot_id == self.snapshot_id
        created = unchanged = 0
        for record in records:
            current = self.records.get(record.source_record_id)
            if current is None:
                self.records[record.source_record_id] = record
                created += 1
            else:
                assert current == record
                unchanged += 1
        return BatchImportResult(created=created, unchanged=unchanged)

    async def complete(self, snapshot_id: uuid.UUID, report: ImportReport) -> None:
        assert snapshot_id == self.snapshot_id
        self.completed.append(report)


def _write_source(path: Path) -> None:
    fieldnames = [
        "station_id",
        "station_code",
        "name",
        "operator",
        "province_code",
        "lat",
        "lng",
        "h3_r8",
        "current_type",
        "max_power_kw",
        "num_connectors",
        "connector_types",
        "vehicle_class",
        "op_status",
    ]
    rows = [
        ("ac", "AC-1", "AC\u2028Station", "AC", "11", "1", "['AC-11kW']"),
        ("dc", "DC-1", "DC Station", "DC", "60", "2", "['DC-60kW']"),
        ("mixed", "MX-1", "Mixed Station", "MIXED", "60", "4", "['AC-11kW', 'DC-60kW']"),
        ("missing", "NA-1", "Fallback Station", "", "", "0", "[]"),
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for source_id, code, name, current, power, count, connector_types in rows:
            writer.writerow(
                {
                    "station_id": source_id,
                    "station_code": code,
                    "name": name,
                    "operator": "VinFast",
                    "province_code": "HN",
                    "lat": "21.028511",
                    "lng": "105.804817",
                    "h3_r8": "88415d6cd1fffff",
                    "current_type": current,
                    "max_power_kw": power,
                    "num_connectors": count,
                    "connector_types": connector_types,
                    "vehicle_class": "CAR",
                    "op_status": "OPERATIONAL",
                }
            )


@pytest.mark.parametrize(
    ("raw", "kind", "connectors", "site_power"),
    [
        ("AC", "ac_only", (ConnectorType.TYPE_2,), "22"),
        ("DC", "dc", (ConnectorType.CCS2,), "120"),
        ("MIXED", "mixed", (ConnectorType.TYPE_2, ConnectorType.CCS2), "142"),
        (None, "missing_power_fallback", (ConnectorType.TYPE_2,), "22"),
    ],
)
def test_demo_capability_profiles_are_deterministic(
    raw: str | None,
    kind: str,
    connectors: tuple[ConnectorType, ...],
    site_power: str,
) -> None:
    profile = build_demo_capability(raw, DemoCapabilityRules())

    assert profile.kind == kind
    assert profile.connector_types == connectors
    assert str(profile.site_power_kw) == site_power
    assert profile.provenance["external_equipment_verified"] is False
    assert profile.provenance["raw_equipment_overwritten"] is False


@pytest.mark.asyncio
async def test_streaming_import_is_unicode_safe_and_idempotent(tmp_path: Path) -> None:
    source = tmp_path / "clean_supply.csv"
    _write_source(source)
    sink = _MemorySink()

    first = await import_discovery_dataset(
        source,
        dataset_name="vgreen-clean-supply",
        dataset_version="fixture-v1",
        rules=DemoCapabilityRules(),
        sink=sink,
        batch_size=2,
    )
    second = await import_discovery_dataset(
        source,
        dataset_name="vgreen-clean-supply",
        dataset_version="fixture-v1",
        rules=DemoCapabilityRules(),
        sink=sink,
        batch_size=3,
    )

    assert (first.total, first.valid, first.rejected, first.created) == (4, 4, 0, 4)
    assert (second.created, second.updated, second.unchanged, second.conflicted) == (0, 0, 4, 0)
    assert sink.records["ac"].name == "AC\u2028Station"
    assert len(sink.records) == 4


@pytest.mark.asyncio
async def test_dry_run_does_not_require_a_sink(tmp_path: Path) -> None:
    source = tmp_path / "clean_supply.csv"
    _write_source(source)

    report = await import_discovery_dataset(
        source,
        dataset_name="vgreen-clean-supply",
        dataset_version="fixture-v1",
        rules=DemoCapabilityRules(),
        dry_run=True,
    )

    assert (report.total, report.valid, report.rejected) == (4, 4, 0)
    assert (report.created, report.updated, report.unchanged, report.conflicted) == (0, 0, 0, 0)

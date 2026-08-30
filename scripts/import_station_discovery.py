"""Explicit station-discovery CSV import command."""

from __future__ import annotations

import argparse
import asyncio
import json
from decimal import Decimal
from pathlib import Path

from src.core.asyncio_compat import configure_windows_selector_event_loop
from src.core.config import settings
from src.core.connectors import ConnectorType
from src.core.database import AsyncSessionLocal
from src.services.station_discovery_import import (
    DemoCapabilityRules,
    DemoEquipmentRule,
    SQLAlchemyDiscoveryImportSink,
    import_discovery_dataset,
)


def _rules() -> DemoCapabilityRules:
    return DemoCapabilityRules(
        version=settings.demo_capability_profile_version,
        ac=DemoEquipmentRule(
            settings.demo_ac_charger_type_code,
            ConnectorType.TYPE_2,
            2,
            Decimal("11"),
        ),
        dc=DemoEquipmentRule(
            settings.demo_dc_charger_type_code,
            ConnectorType.CCS2,
            2,
            Decimal("60"),
        ),
        missing_power=DemoEquipmentRule(
            settings.demo_missing_power_charger_type_code,
            ConnectorType.TYPE_2,
            2,
            Decimal("11"),
        ),
    )


async def _run(args: argparse.Namespace) -> dict[str, object]:
    if args.dry_run:
        report = await import_discovery_dataset(
            args.path,
            dataset_name=args.dataset_name,
            dataset_version=args.dataset_version,
            rules=_rules(),
            expected_checksum=args.expected_checksum,
            dry_run=True,
            batch_size=args.batch_size,
        )
        return report.as_dict()
    async with AsyncSessionLocal() as session:
        report = await import_discovery_dataset(
            args.path,
            dataset_name=args.dataset_name,
            dataset_version=args.dataset_version,
            rules=_rules(),
            sink=SQLAlchemyDiscoveryImportSink(session),
            expected_checksum=args.expected_checksum,
            batch_size=args.batch_size,
        )
        return report.as_dict()


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--dataset-name", default="vgreen-clean-supply")
    parser.add_argument("--dataset-version", required=True)
    parser.add_argument("--expected-checksum")
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def main() -> int:
    configure_windows_selector_event_loop()
    report = asyncio.run(_run(_arguments()))
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

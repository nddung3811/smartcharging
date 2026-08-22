"""Build the ignored compact registry from downloaded VGreen source layers."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data_pipeline.station_registry import build_registry, write_registry
from src.domain.charging import ConnectorType


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--supply-csv", type=Path, required=True)
    parser.add_argument("--canonical-glob", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--simulated-connector", choices=[item.value for item in ConnectorType])
    args = parser.parse_args()
    rows = []
    for path in sorted(Path().glob(args.canonical_glob)):
        rows.extend(pq.read_table(path).to_pylist())
    registry, report = build_registry(args.supply_csv, rows, simulated_connector=ConnectorType(args.simulated_connector) if args.simulated_connector else None)
    write_registry(args.output, registry)
    print(json.dumps({name: getattr(report, name) for name in report.__dataclass_fields__}, sort_keys=True))


if __name__ == "__main__":
    main()

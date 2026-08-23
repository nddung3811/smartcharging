from __future__ import annotations

import argparse
import os
from pathlib import Path

from src.data_pipeline.station_registry import DEFAULT_MVP_STATION_REGISTRY_PATH
from src.product.persistence import database_from_url
from src.product.persistence.station_catalog import StationCatalogRepository


def main() -> None:
    parser = argparse.ArgumentParser(description="Import a versioned P-036 station registry snapshot")
    parser.add_argument("--source", type=Path, default=DEFAULT_MVP_STATION_REGISTRY_PATH)
    parser.add_argument("--database-url", default=os.getenv("DATABASE_URL", "sqlite:///./data/app.db"))
    parser.add_argument("--app-env", default=os.getenv("APP_ENV", "development"))
    args = parser.parse_args()

    database = database_from_url(args.database_url, app_env=args.app_env)
    with database.transaction() as session:
        result = StationCatalogRepository(session).replace_snapshot(args.source.resolve())
    print(f"Imported {result['station_count']} stations as {result['snapshot_version']}.")


if __name__ == "__main__":
    main()

from __future__ import annotations

import os
from pathlib import Path

import uvicorn

from src.product.persistence import database_from_url


def main() -> None:
    database_url = os.environ["DATABASE_URL"]
    if not database_url.startswith("sqlite:///"):
        raise RuntimeError("E2E launcher requires an isolated SQLite database")
    database_path = Path(database_url.removeprefix("sqlite:///")).resolve()
    expected_root = (Path.cwd() / "frontend" / "test-results").resolve()
    if expected_root not in database_path.parents:
        raise RuntimeError("E2E database must stay under frontend/test-results")
    database_path.parent.mkdir(parents=True, exist_ok=True)
    if database_path.exists():
        database_path.unlink()
    database_from_url(database_url, app_env="test").create_schema_for_test()
    uvicorn.run(
        "src.product.main:app",
        host="127.0.0.1",
        port=int(os.getenv("P036_E2E_API_PORT", "8100")),
    )


if __name__ == "__main__":
    main()

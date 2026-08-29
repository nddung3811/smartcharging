"""Explicitly materialize an imported discovery snapshot for demo operation."""

from __future__ import annotations

import argparse
import asyncio
import json

from src.core.asyncio_compat import configure_windows_selector_event_loop
from src.core.database import AsyncSessionLocal
from src.services.demo_discovery_provisioning import provision_demo_discovery_network


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-name", default="vgreen-clean-supply")
    parser.add_argument("--dataset-version")
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument(
        "--max-batches",
        type=int,
        help="Stop after this many committed batches so a later invocation can resume.",
    )
    return parser.parse_args()


async def _run(args: argparse.Namespace) -> dict[str, object]:
    async with AsyncSessionLocal() as session:
        report = await provision_demo_discovery_network(
            session,
            dataset_name=args.dataset_name,
            dataset_version=args.dataset_version,
            batch_size=args.batch_size,
            max_batches=args.max_batches,
        )
        return report.as_dict()


def main() -> int:
    configure_windows_selector_event_loop()
    print(json.dumps(asyncio.run(_run(_arguments())), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

from sqlalchemy.engine import URL, make_url


def _postgres_connection(database_url: str) -> tuple[list[str], dict[str, str]]:
    url: URL = make_url(database_url)
    if not url.drivername.startswith("postgresql") or not url.database:
        raise ValueError("DATABASE_URL must be a PostgreSQL URL")
    args = [
        f"--host={url.host or 'localhost'}",
        f"--port={url.port or 5432}",
        f"--username={url.username or 'postgres'}",
        f"--dbname={url.database}",
    ]
    environment = os.environ.copy()
    if url.password:
        environment["PGPASSWORD"] = url.password
    return args, environment


def backup(database_url: str, output: Path, *, overwrite: bool = False) -> None:
    target = output.resolve()
    if target.exists() and not overwrite:
        raise FileExistsError(f"backup already exists: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    connection, environment = _postgres_connection(database_url)
    subprocess.run(
        ["pg_dump", *connection, "--format=custom", "--no-owner", "--no-acl", f"--file={target}"],
        check=True,
        env=environment,
    )


def verify(backup_file: Path) -> None:
    source = backup_file.resolve(strict=True)
    subprocess.run(["pg_restore", "--list", str(source)], check=True, stdout=subprocess.DEVNULL)


def restore(database_url: str, backup_file: Path, *, confirmed: bool) -> None:
    if not confirmed:
        raise ValueError("restore requires --confirm-empty-target")
    source = backup_file.resolve(strict=True)
    connection, environment = _postgres_connection(database_url)
    subprocess.run(
        ["pg_restore", *connection, "--exit-on-error", "--no-owner", "--no-acl", str(source)],
        check=True,
        env=environment,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Back up or restore durable P-036 PostgreSQL state")
    subparsers = parser.add_subparsers(dest="action", required=True)
    backup_parser = subparsers.add_parser("backup")
    backup_parser.add_argument("output", type=Path)
    backup_parser.add_argument("--overwrite", action="store_true")
    verify_parser = subparsers.add_parser("verify")
    verify_parser.add_argument("backup_file", type=Path)
    restore_parser = subparsers.add_parser("restore")
    restore_parser.add_argument("backup_file", type=Path)
    restore_parser.add_argument("--confirm-empty-target", action="store_true")
    return parser


def main() -> None:
    arguments = build_parser().parse_args()
    if arguments.action == "verify":
        verify(arguments.backup_file)
        return
    database_url = os.getenv("DATABASE_URL", "")
    if not database_url:
        raise RuntimeError("DATABASE_URL is required")
    if arguments.action == "backup":
        backup(database_url, arguments.output, overwrite=arguments.overwrite)
    else:
        restore(database_url, arguments.backup_file, confirmed=arguments.confirm_empty_target)


if __name__ == "__main__":
    main()

from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts.manage_product_backup import backup, restore, verify

DATABASE_URL = "postgresql+psycopg://p036:portfolio-user-2@example.invalid:5433/p036"


def test_backup_keeps_password_out_of_process_arguments(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = Mock()
    monkeypatch.setattr("scripts.manage_product_backup.subprocess.run", run)
    output = tmp_path / "backup.dump"

    backup(DATABASE_URL, output)

    command = run.call_args.args[0]
    environment = run.call_args.kwargs["env"]
    assert "super-secret" not in " ".join(command)
    assert environment["PGPASSWORD"] == "super-secret"
    assert "--format=custom" in command
    assert f"--file={output.resolve()}" in command


def test_backup_refuses_implicit_overwrite(tmp_path: Path) -> None:
    output = tmp_path / "existing.dump"
    output.write_bytes(b"existing")

    with pytest.raises(FileExistsError):
        backup(DATABASE_URL, output)


def test_restore_requires_explicit_empty_target_confirmation(tmp_path: Path) -> None:
    source = tmp_path / "backup.dump"
    source.write_bytes(b"fixture")

    with pytest.raises(ValueError, match="confirm-empty-target"):
        restore(DATABASE_URL, source, confirmed=False)


def test_verify_uses_pg_restore_catalog_without_printing_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "backup.dump"
    source.write_bytes(b"fixture")
    run = Mock()
    monkeypatch.setattr("scripts.manage_product_backup.subprocess.run", run)

    verify(source)

    assert run.call_args.args[0] == ["pg_restore", "--list", str(source.resolve())]

"""Offline OSM snapshot boundary; raw PBF acquisition stays outside tests."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from src.data_pipeline.geography import OSMSnapshotManifest


def record_osm_snapshot(source_path: str | Path, output_directory: str | Path, manifest: OSMSnapshotManifest) -> Path:
    """Copy one frozen PBF into an immutable local snapshot directory.

    Downloading is intentionally external to the business application. Existing
    output snapshots are never overwritten implicitly.
    """
    source = Path(source_path)
    if not source.is_file():
        raise FileNotFoundError(source)
    actual_sha = hashlib.sha256(source.read_bytes()).hexdigest()
    if actual_sha != manifest.sha256 or source.stat().st_size != manifest.file_size:
        raise ValueError("OSM source does not match its snapshot manifest")
    target_directory = Path(output_directory)
    if target_directory.exists() and any(target_directory.iterdir()):
        raise FileExistsError(f"OSM snapshot directory is not empty: {target_directory}")
    target_directory.mkdir(parents=True, exist_ok=True)
    target = target_directory / "source.pbf"
    shutil.copyfile(source, target)
    (target_directory / "manifest.json").write_text(
        json.dumps(manifest.as_dict(), indent=2, sort_keys=True), encoding="utf-8"
    )
    return target

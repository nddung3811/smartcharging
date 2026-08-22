"""ACN snapshot download and normalization boundary.

The adapter is source-facing only. Runtime and business modules consume
CanonicalChargingSession records and never call this module directly.
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.request
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.data_pipeline.contracts import (
    CanonicalChargingSession,
    ProvenanceRecord,
    ProvenanceType,
)


@dataclass(frozen=True, slots=True)
class ACNSnapshotManifest:
    dataset_snapshot_id: str
    source_name: str
    retrieved_at: str
    query: dict[str, Any]
    source_version: str | None
    raw_record_count: int
    sha256: str
    schema_version: str = "phase2.0"

    def __post_init__(self) -> None:
        if not self.dataset_snapshot_id or not self.source_name or not self.retrieved_at:
            raise ValueError("ACN snapshot identity fields must not be empty")
        datetime.fromisoformat(self.retrieved_at.replace("Z", "+00:00"))
        if self.raw_record_count < 0 or len(self.sha256) != 64:
            raise ValueError("ACN snapshot metadata is invalid")

    def as_dict(self) -> dict[str, Any]:
        return {
            "dataset_snapshot_id": self.dataset_snapshot_id,
            "source_name": self.source_name,
            "retrieved_at": self.retrieved_at,
            "query": self.query,
            "source_version": self.source_version,
            "raw_record_count": self.raw_record_count,
            "sha256": self.sha256,
            "schema_version": self.schema_version,
        }


@dataclass(frozen=True, slots=True)
class ACNQualityReport:
    total_sessions: int
    missing_kwh_requested: int
    missing_kwh_delivered: int
    missing_requested_departure: int
    missing_minutes_available: int
    missing_done_charging_time: int
    invalid_timestamp_order: int
    non_positive_energy: int
    duplicate_session_ids: int
    missing_connection_time: int
    usable_for_arrival: int
    usable_for_dwell: int
    usable_for_energy: int
    usable_for_deadline: int
    usable_for_joint_template: int

    def as_dict(self) -> dict[str, int]:
        return {field: getattr(self, field) for field in self.__dataclass_fields__}

    def as_markdown(self) -> str:
        rows = ["| Metric | Count |", "|---|---:|"]
        rows.extend(f"| {key} | {value} |" for key, value in self.as_dict().items())
        return "# ACN Data Quality Report\n\n" + "\n".join(rows) + "\n"


@dataclass(frozen=True, slots=True)
class ACNNormalizationResult:
    sessions: tuple[CanonicalChargingSession, ...]
    quality_report: ACNQualityReport
    rejected_records: int
    rejection_flags: tuple[str, ...] = ()


def _first(raw: dict[str, Any], *names: str) -> Any:
    for name in names:
        if name in raw:
            return raw[name]
    return None


def _parse_timestamp(value: Any) -> tuple[datetime | None, str | None]:
    if value is None or value == "":
        return None, None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=UTC), str(value)
    if not isinstance(value, str):
        raise ValueError("timestamp must be an ISO string or epoch number")
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include timezone")
    return parsed, value


def _optional_non_negative(value: Any, field_name: str) -> float | None:
    if value is None or value == "":
        return None
    number = float(value)
    if number < 0:
        raise ValueError(f"{field_name} must not be negative")
    return number


def normalize_acn_record(
    raw: dict[str, Any],
    *,
    snapshot: ACNSnapshotManifest,
) -> CanonicalChargingSession:
    session_id = _first(raw, "sessionID", "session_id", "id")
    if not session_id:
        raise ValueError("missing session id")
    connection, connection_raw = _parse_timestamp(_first(raw, "connectionTime", "connection_time"))
    if connection is None:
        raise ValueError("missing connection time")
    disconnect, disconnect_raw = _parse_timestamp(_first(raw, "disconnectTime", "disconnect_time"))
    done, done_raw = _parse_timestamp(_first(raw, "doneChargingTime", "done_charging_time"))
    departure, departure_raw = _parse_timestamp(_first(raw, "requestedDeparture", "requested_departure"))
    kwh_requested = _optional_non_negative(
        _first(raw, "kWhRequested", "kwhRequested", "kwh_requested"),
        "kWhRequested",
    )
    kwh_delivered = _optional_non_negative(
        _first(raw, "kWhDelivered", "kwhDelivered", "kwh_delivered"),
        "kWhDelivered",
    )
    minutes_available = _optional_non_negative(
        _first(raw, "minutesAvailable", "minutes_available"),
        "minutesAvailable",
    )
    quality_flags: list[str] = []
    timestamps = {
        "connectionTime": connection_raw,
        "disconnectTime": disconnect_raw,
        "doneChargingTime": done_raw,
        "requestedDeparture": departure_raw,
    }
    session = CanonicalChargingSession(
        session_id=str(session_id),
        site_id=None if _first(raw, "siteID", "site_id") is None else str(_first(raw, "siteID", "site_id")),
        station_id=None
        if _first(raw, "stationID", "station_id") is None
        else str(_first(raw, "stationID", "station_id")),
        connection_time=connection,
        disconnect_time=disconnect,
        done_charging_time=done,
        kwh_requested=kwh_requested,
        kwh_delivered=kwh_delivered,
        requested_departure=departure,
        minutes_available=minutes_available,
        provenance=ProvenanceRecord(
            ProvenanceType.REAL,
            "ACN",
            snapshot.source_name,
            snapshot.dataset_snapshot_id,
            snapshot.source_version,
            snapshot.sha256,
            transformation="acn_field_normalization",
            transformation_version="phase2.0",
            synthetic_flag=False,
        ),
        quality_flags=tuple(quality_flags),
        original_timestamps=timestamps,
    )
    if session.disconnect_time is None:
        quality_flags.append("MISSING_DISCONNECT_TIME")
    if session.done_charging_time is None:
        quality_flags.append("MISSING_DONE_CHARGING_TIME")
    if session.kwh_requested is None:
        quality_flags.append("MISSING_KWH_REQUESTED")
    if session.kwh_delivered is None:
        quality_flags.append("MISSING_KWH_DELIVERED")
    if session.requested_departure is None:
        quality_flags.append("MISSING_REQUESTED_DEPARTURE")
    if session.minutes_available is None:
        quality_flags.append("MISSING_MINUTES_AVAILABLE")
    if not session.has_valid_time_order:
        quality_flags.append("INVALID_TIMESTAMP_ORDER")
    if (session.kwh_requested is not None and session.kwh_requested <= 0) or (
        session.kwh_delivered is not None and session.kwh_delivered <= 0
    ):
        quality_flags.append("NON_POSITIVE_ENERGY")
    return CanonicalChargingSession(
        session.session_id,
        session.site_id,
        session.station_id,
        session.connection_time,
        session.disconnect_time,
        session.done_charging_time,
        session.kwh_requested,
        session.kwh_delivered,
        session.requested_departure,
        session.minutes_available,
        session.provenance,
        tuple(quality_flags),
        session.original_timestamps,
    )


def normalize_acn_records(
    records: Iterable[dict[str, Any]],
    *,
    snapshot: ACNSnapshotManifest,
) -> ACNNormalizationResult:
    raw_records = tuple(records)
    seen: set[str] = set()
    duplicate_count = 0
    rejected = 0
    rejection_flags: Counter[str] = Counter()
    sessions: list[CanonicalChargingSession] = []
    for raw in raw_records:
        try:
            session = normalize_acn_record(raw, snapshot=snapshot)
        except (TypeError, ValueError) as error:
            rejected += 1
            rejection_flags[type(error).__name__] += 1
            continue
        if session.session_id in seen:
            duplicate_count += 1
            continue
        seen.add(session.session_id)
        sessions.append(session)
    report = _quality_report(raw_records, tuple(sessions), duplicate_count)
    return ACNNormalizationResult(
        tuple(sessions),
        report,
        rejected,
        tuple(f"{key}:{value}" for key, value in sorted(rejection_flags.items())),
    )


def _quality_report(
    raw_records: tuple[dict[str, Any], ...],
    sessions: tuple[CanonicalChargingSession, ...],
    duplicate_count: int,
) -> ACNQualityReport:
    def count_flag(flag: str) -> int:
        return sum(flag in session.quality_flags for session in sessions)

    return ACNQualityReport(
        total_sessions=len(raw_records),
        missing_kwh_requested=count_flag("MISSING_KWH_REQUESTED"),
        missing_kwh_delivered=count_flag("MISSING_KWH_DELIVERED"),
        missing_requested_departure=count_flag("MISSING_REQUESTED_DEPARTURE"),
        missing_minutes_available=count_flag("MISSING_MINUTES_AVAILABLE"),
        missing_done_charging_time=count_flag("MISSING_DONE_CHARGING_TIME"),
        invalid_timestamp_order=count_flag("INVALID_TIMESTAMP_ORDER"),
        non_positive_energy=count_flag("NON_POSITIVE_ENERGY"),
        duplicate_session_ids=duplicate_count,
        missing_connection_time=sum(
            1 for raw in raw_records if _first(raw, "connectionTime", "connection_time") in (None, "")
        ),
        usable_for_arrival=sum(1 for session in sessions if session.connection_time is not None),
        usable_for_dwell=sum(
            1 for session in sessions if session.disconnect_time is not None and session.has_valid_time_order
        ),
        usable_for_energy=sum(
            1
            for session in sessions
            if session.kwh_requested is not None
            and session.kwh_requested > 0
            and "INVALID_TIMESTAMP_ORDER" not in session.quality_flags
        ),
        usable_for_deadline=sum(
            1
            for session in sessions
            if (session.requested_departure is not None or session.minutes_available is not None)
            and "INVALID_TIMESTAMP_ORDER" not in session.quality_flags
        ),
        usable_for_joint_template=sum(1 for session in sessions if _is_joint_template_usable(session)),
    )


def _is_joint_template_usable(session: CanonicalChargingSession) -> bool:
    return (
        session.disconnect_time is not None
        and session.has_valid_time_order
        and session.kwh_requested is not None
        and session.kwh_requested > 0
        and (session.requested_departure is not None or session.minutes_available is not None)
    )


def load_raw_records(path: str | Path) -> tuple[dict[str, Any], ...]:
    location = Path(path)
    if location.suffix.lower() == ".jsonl":
        return tuple(json.loads(line) for line in location.read_text(encoding="utf-8").splitlines() if line.strip())
    payload = json.loads(location.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("ACN raw JSON must contain a list of records")
    return tuple(payload)


def write_normalized_sessions_jsonl(
    sessions: Iterable[CanonicalChargingSession],
    path: str | Path,
) -> None:
    location = Path(path)
    location.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for session in sessions:
        lines.append(
            json.dumps(
                {
                    "session_id": session.session_id,
                    "site_id": session.site_id,
                    "station_id": session.station_id,
                    "connection_time": session.connection_time.isoformat(),
                    "disconnect_time": session.disconnect_time.isoformat() if session.disconnect_time else None,
                    "done_charging_time": session.done_charging_time.isoformat()
                    if session.done_charging_time
                    else None,
                    "kwh_requested": session.kwh_requested,
                    "kwh_delivered": session.kwh_delivered,
                    "requested_departure": session.requested_departure.isoformat()
                    if session.requested_departure
                    else None,
                    "minutes_available": session.minutes_available,
                    "quality_flags": list(session.quality_flags),
                },
                sort_keys=True,
            )
        )
    location.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def write_quality_report(report: ACNQualityReport, output_dir: str | Path) -> None:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "quality.json").write_text(
        json.dumps(report.as_dict(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (directory / "quality.md").write_text(report.as_markdown(), encoding="utf-8")


def download_acn_snapshot(
    *,
    url: str,
    dataset_snapshot_id: str,
    source_name: str,
    output_root: str | Path,
    query: dict[str, Any] | None = None,
    source_version: str | None = None,
    token_env: str = "ACN_API_TOKEN",
) -> ACNSnapshotManifest:
    """Download one immutable snapshot using an optional bearer token.

    The URL is caller-supplied because ACN endpoint/query details are not
    frozen by this repository. Existing snapshot directories are never
    overwritten.
    """

    root = Path(output_root) / dataset_snapshot_id
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f"ACN snapshot already exists: {root}")
    root.mkdir(parents=True, exist_ok=False)
    request = urllib.request.Request(url)
    token = os.getenv(token_env)
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read()
    raw_path = root / "records.json"
    raw_path.write_bytes(body)
    records = json.loads(body)
    if not isinstance(records, list):
        raise ValueError("ACN download must return a JSON list")
    digest = hashlib.sha256(body).hexdigest()
    manifest = ACNSnapshotManifest(
        dataset_snapshot_id,
        source_name,
        datetime.now(UTC).isoformat(),
        query or {},
        source_version,
        len(records),
        digest,
    )
    (root / "snapshot_manifest.json").write_text(
        json.dumps(manifest.as_dict(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest

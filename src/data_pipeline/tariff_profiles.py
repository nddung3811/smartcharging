"""Immutable operator electricity-procurement tariff profiles and station resolution."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType

from src.data_pipeline.reference_data import ReferenceProvenance
from src.economics import EconomicInputProvenance, TariffSchedule, TariffWindow

ROOT = Path(__file__).parents[2]
DEFAULT_TARIFF_PROFILES_PATH = ROOT / "data" / "reference" / "operator_tariff_profiles.json"
DEFAULT_TARIFF_ASSIGNMENTS_PATH = ROOT / "data" / "reference" / "station_tariff_assignments.json"
MINUTES_PER_DAY = 1440


@dataclass(frozen=True, slots=True)
class TariffPeriod:
    period: str
    start_minute: int
    end_minute: int
    procurement_cost_per_kwh: Decimal
    provenance: ReferenceProvenance


@dataclass(frozen=True, slots=True)
class TariffProfile:
    profile_id: str
    profile_version: str
    display_name: str | None
    currency: str
    timezone: str
    effective_from: str
    provenance: ReferenceProvenance
    periods: tuple[TariffPeriod, ...]


@dataclass(frozen=True, slots=True)
class ActiveTariff:
    profile_id: str
    dataset_version: str
    profile_version: str
    currency: str
    period: str
    procurement_cost_per_kwh: Decimal
    provenance: ReferenceProvenance


class TariffProvider:
    """Load profiles and assignments once and provide O(1) indexed resolution."""

    def __init__(
        self,
        profiles_path: Path = DEFAULT_TARIFF_PROFILES_PATH,
        assignments_path: Path = DEFAULT_TARIFF_ASSIGNMENTS_PATH,
    ) -> None:
        profiles_payload = _read_strict_json(profiles_path, "tariff profiles")
        if profiles_payload.get("schema_version") != "1.0":
            raise ValueError("tariff profiles schema_version must be 1.0")
        self.dataset_version = _non_empty(profiles_payload.get("dataset_version"), "dataset_version")
        self.effective_from = _non_empty(profiles_payload.get("effective_from"), "effective_from")
        self.market = _non_empty(profiles_payload.get("market"), "market")
        self.provenance = _provenance(profiles_payload.get("provenance"), "dataset provenance")
        raw_profiles = profiles_payload.get("profiles")
        if not isinstance(raw_profiles, list) or not raw_profiles:
            raise ValueError("tariff profiles must be a non-empty list")
        profiles = tuple(sorted((_parse_profile(item) for item in raw_profiles), key=lambda item: item.profile_id))
        profile_ids = [item.profile_id for item in profiles]
        if len(profile_ids) != len(set(profile_ids)):
            raise ValueError("tariff profile_id values must be unique")
        self._profiles = profiles
        self._by_id: Mapping[str, TariffProfile] = MappingProxyType({item.profile_id: item for item in profiles})

        assignments = _read_strict_json(assignments_path, "station tariff assignments")
        if assignments.get("schema_version") != "1.0":
            raise ValueError("station tariff assignments schema_version must be 1.0")
        self.assignment_dataset_version = _non_empty(assignments.get("dataset_version"), "assignment dataset_version")
        self.assignment_effective_from = _non_empty(assignments.get("effective_from"), "assignment effective_from")
        self.assignment_market = _non_empty(assignments.get("market"), "assignment market")
        self.assignment_provenance = _provenance(
            assignments.get("provenance"), "assignment dataset provenance"
        )
        self.default_profile_id = _non_empty(
            assignments.get("default_tariff_profile_id"), "default_tariff_profile_id"
        )
        raw_overrides = assignments.get("station_overrides", {})
        if not isinstance(raw_overrides, dict):
            raise ValueError("station_overrides must be an object")
        overrides: dict[str, str] = {}
        for station_id, profile_id in raw_overrides.items():
            station = _non_empty(station_id, "override station_id")
            profile = _non_empty(profile_id, "override profile_id")
            overrides[station] = profile
        missing = {self.default_profile_id, *overrides.values()}.difference(self._by_id)
        if missing:
            raise ValueError(f"station tariff assignments reference unknown profiles: {sorted(missing)}")
        self._overrides: Mapping[str, str] = MappingProxyType(overrides)

    def list_profiles(self) -> tuple[TariffProfile, ...]:
        return self._profiles

    def get_profile(self, profile_id: str) -> TariffProfile:
        try:
            return self._by_id[profile_id]
        except KeyError as error:
            raise KeyError(f"unknown tariff profile_id: {profile_id}") from error

    def profile_for_station(self, station_id: str) -> TariffProfile:
        return self.get_profile(self._overrides.get(station_id, self.default_profile_id))

    def active_tariff(self, station_id: str, minute: int) -> ActiveTariff:
        return self.active_for_profile(self.profile_for_station(station_id), minute)

    def active_for_profile(self, profile: TariffProfile, minute: int) -> ActiveTariff:
        if isinstance(minute, bool) or not isinstance(minute, int) or minute < 0:
            raise ValueError("minute must be a non-negative integer")
        minute_of_day = minute % MINUTES_PER_DAY
        period = next(item for item in profile.periods if item.start_minute <= minute_of_day < item.end_minute)
        return ActiveTariff(
            profile.profile_id,
            self.dataset_version,
            profile.profile_version,
            profile.currency,
            period.period,
            period.procurement_cost_per_kwh,
            period.provenance,
        )

    def schedule_for_station(self, station_id: str, start_minute: int, end_minute: int) -> TariffSchedule:
        return self.schedule_for_profile(self.profile_for_station(station_id), start_minute, end_minute)

    def schedule_for_profile(
        self, profile: TariffProfile, start_minute: int, end_minute: int
    ) -> TariffSchedule:
        if start_minute < 0 or end_minute <= start_minute:
            raise ValueError("tariff schedule bounds must be a non-empty non-negative interval")
        first_day = start_minute // MINUTES_PER_DAY
        last_day = (end_minute - 1) // MINUTES_PER_DAY
        windows = []
        for day in range(first_day, last_day + 1):
            offset = day * MINUTES_PER_DAY
            for period in profile.periods:
                absolute_start = offset + period.start_minute
                absolute_end = offset + period.end_minute
                if absolute_end > start_minute and absolute_start < end_minute:
                    windows.append(TariffWindow(absolute_start, absolute_end, period.procurement_cost_per_kwh))
        return TariffSchedule(profile.currency, tuple(windows), _economic_provenance(profile.provenance))


def _parse_profile(raw: object) -> TariffProfile:
    if not isinstance(raw, dict):
        raise ValueError("tariff profile must be an object")
    currency = _non_empty(raw.get("currency"), "currency")
    if currency != "VND":
        raise ValueError("MVP tariff currency must be VND")
    timezone = _non_empty(raw.get("timezone"), "timezone")
    if timezone != "Asia/Ho_Chi_Minh":
        raise ValueError("MVP tariff timezone must be Asia/Ho_Chi_Minh")
    provenance = _provenance(raw.get("provenance"), "profile provenance")
    raw_periods = raw.get("periods")
    if not isinstance(raw_periods, list) or not raw_periods:
        raise ValueError("tariff periods must be a non-empty list")
    periods = tuple(sorted((_parse_period(item, provenance) for item in raw_periods), key=lambda item: item.start_minute))
    cursor = 0
    for period in periods:
        if period.start_minute != cursor:
            relation = "overlap" if period.start_minute < cursor else "gap"
            raise ValueError(f"tariff periods contain a {relation} at minute {cursor}")
        cursor = period.end_minute
    if cursor != MINUTES_PER_DAY:
        raise ValueError("tariff periods must exactly cover [0,1440)")
    return TariffProfile(
        _non_empty(raw.get("profile_id"), "profile_id"),
        _non_empty(raw.get("profile_version"), "profile_version"),
        _optional_text(raw.get("display_name")),
        currency,
        timezone,
        _non_empty(raw.get("effective_from"), "effective_from"),
        provenance,
        periods,
    )


def _parse_period(raw: object, default_provenance: ReferenceProvenance) -> TariffPeriod:
    if not isinstance(raw, dict):
        raise ValueError("tariff period must be an object")
    start = _minute(raw.get("start_minute"), "start_minute")
    end = _minute(raw.get("end_minute"), "end_minute", allow_1440=True)
    if end <= start:
        raise ValueError("tariff period must be a non-empty interval")
    value = raw.get("procurement_cost_per_kwh")
    if isinstance(value, bool):
        raise ValueError("procurement cost must be a non-negative finite number")
    try:
        number = float(value)  # type: ignore[arg-type]
        cost = Decimal(str(value))
    except (TypeError, ValueError) as error:
        raise ValueError("procurement cost must be a non-negative finite number") from error
    if not math.isfinite(number) or number < 0 or not cost.is_finite():
        raise ValueError("procurement cost must be a non-negative finite number")
    period_provenance = raw.get("provenance")
    return TariffPeriod(
        _non_empty(raw.get("period"), "period"),
        start,
        end,
        cost,
        default_provenance if period_provenance is None else _provenance(period_provenance, "period provenance"),
    )


def _read_strict_json(path: Path, label: str) -> dict[str, object]:
    def reject_constant(value: str) -> None:
        raise ValueError(f"non-finite JSON number is invalid: {value}")

    try:
        payload = json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"cannot load {label}: {path}") from error
    if not isinstance(payload, dict):
        raise ValueError(f"{label} root must be an object")
    return payload


def _minute(value: object, field: str, *, allow_1440: bool = False) -> int:
    upper = MINUTES_PER_DAY if allow_1440 else MINUTES_PER_DAY - 1
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= upper:
        raise ValueError(f"{field} must be an integer in [0,{upper}]")
    return value


def _non_empty(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError("optional text must be null or a non-empty string")
    return value


def _provenance(value: object, field: str) -> ReferenceProvenance:
    try:
        return ReferenceProvenance(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field} is invalid") from error


def _economic_provenance(value: ReferenceProvenance) -> EconomicInputProvenance:
    return {
        ReferenceProvenance.PUBLIC_SOURCE: EconomicInputProvenance.REAL,
        ReferenceProvenance.P036_SIMULATED: EconomicInputProvenance.PURE_SYNTHETIC,
        ReferenceProvenance.UNKNOWN: EconomicInputProvenance.PURE_SYNTHETIC,
        ReferenceProvenance.ENTERPRISE_SOURCE: EconomicInputProvenance.REAL,
    }[value]

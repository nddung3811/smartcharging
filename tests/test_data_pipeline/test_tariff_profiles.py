import json
from pathlib import Path

import pytest

from src.data_pipeline.reference_data import ReferenceProvenance
from src.data_pipeline.tariff_profiles import TariffProvider


def _payload(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _provider(tmp_path: Path, profiles: dict, assignments: dict | None = None) -> TariffProvider:
    profile_path = tmp_path / "profiles.json"
    assignment_path = tmp_path / "assignments.json"
    profile_path.write_text(json.dumps(profiles), encoding="utf-8")
    assignment_path.write_text(
        json.dumps(assignments or _payload("data/reference/station_tariff_assignments.json")), encoding="utf-8"
    )
    return TariffProvider(profile_path, assignment_path)


def test_tariff_files_load_with_unique_versions_and_complete_ordered_days() -> None:
    provider = TariffProvider()
    assert provider.dataset_version == "p036-demo-v1"
    assert provider.assignment_dataset_version == "p036-demo-v1"
    profiles = provider.list_profiles()
    assert [item.profile_id for item in profiles] == sorted(item.profile_id for item in profiles)
    assert len({item.profile_id for item in profiles}) == len(profiles) == 3
    for profile in profiles:
        assert profile.currency == "VND"
        assert profile.profile_version == "p036-demo-v1"
        assert profile.periods[0].start_minute == 0
        assert profile.periods[-1].end_minute == 1440
        assert all(left.end_minute == right.start_minute for left, right in zip(profile.periods, profile.periods[1:]))
        assert all(item.procurement_cost_per_kwh.is_finite() and item.procurement_cost_per_kwh >= 0 for item in profile.periods)


def test_active_tariff_boundaries_are_half_open_and_repeat_daily() -> None:
    provider = TariffProvider()
    before = provider.active_tariff("unassigned-station", 569)
    boundary = provider.active_tariff("unassigned-station", 570)
    next_day = provider.active_tariff("unassigned-station", 1440 + 570)
    assert before.period == "NORMAL"
    assert boundary.period == next_day.period == "PEAK"
    assert boundary.currency == "VND"
    assert boundary.provenance is ReferenceProvenance.P036_SIMULATED
    assert boundary.dataset_version == boundary.profile_version == "p036-demo-v1"


def test_default_and_station_override_resolution() -> None:
    provider = TariffProvider()
    assert provider.profile_for_station("new-station").profile_id == "vn-demo-tou-standard"
    assert provider.profile_for_station("station-b").profile_id == "vn-demo-tou-economy"
    assert provider.profile_for_station("station-a").profile_id == "vn-demo-tou-premium"
    with pytest.raises(KeyError, match="unknown tariff"):
        provider.get_profile("missing")


@pytest.mark.parametrize("mutation", ["gap", "overlap"])
def test_tariff_rejects_gap_or_overlap(tmp_path: Path, mutation: str) -> None:
    profiles = _payload("data/reference/operator_tariff_profiles.json")
    profiles["profiles"][0]["periods"][1]["start_minute"] = 241 if mutation == "gap" else 239
    with pytest.raises(ValueError, match=mutation):
        _provider(tmp_path, profiles)


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), float("-inf"), -1])
def test_tariff_rejects_non_finite_or_negative_cost(tmp_path: Path, invalid: float) -> None:
    profiles = _payload("data/reference/operator_tariff_profiles.json")
    profiles["profiles"][0]["periods"][0]["procurement_cost_per_kwh"] = invalid
    profile_path = tmp_path / "profiles.json"
    assignment_path = tmp_path / "assignments.json"
    profile_path.write_text(json.dumps(profiles), encoding="utf-8")
    assignment_path.write_text(
        Path("data/reference/station_tariff_assignments.json").read_text(encoding="utf-8"), encoding="utf-8"
    )
    with pytest.raises(ValueError):
        TariffProvider(profile_path, assignment_path)


def test_unknown_assignment_profile_is_rejected(tmp_path: Path) -> None:
    assignments = _payload("data/reference/station_tariff_assignments.json")
    assignments["station_overrides"]["station-x"] = "missing"
    with pytest.raises(ValueError, match="unknown profiles"):
        _provider(tmp_path, _payload("data/reference/operator_tariff_profiles.json"), assignments)


def test_warm_tariff_resolution_does_not_reread_json(monkeypatch: pytest.MonkeyPatch) -> None:
    original = Path.read_text
    reads = 0

    def counting_read(path: Path, *args: object, **kwargs: object) -> str:
        nonlocal reads
        reads += 1
        return original(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", counting_read)
    provider = TariffProvider()
    assert reads == 2
    for _ in range(10):
        provider.profile_for_station("station-b")
        provider.active_tariff("station-b", 614)
        provider.schedule_for_station("station-b", 614, 644)
    assert reads == 2

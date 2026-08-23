from __future__ import annotations

from src.product.scenario_center import scenario_catalog, scenario_snapshot


def test_catalog_exposes_four_focused_scenarios() -> None:
    catalog = scenario_catalog()["scenarios"]
    assert [item["id"] for item in catalog] == [
        "urgent-deadline",
        "off-peak-cost",
        "site-power",
        "wait-or-reroute",
    ]
    assert all(item["objective_tags"] for item in catalog)


def test_deadline_scenario_uses_verified_station_b_offer() -> None:
    payload = scenario_snapshot("urgent-deadline")
    decision = payload["decisions"][0]
    assert decision["station_id"] == "station-b"
    assert decision["completion_minute"] <= decision["deadline_minute"]
    assert decision["feasible"] is True
    assert payload["evidence"]["verification_statuses"] == ["PASS"]


def test_off_peak_scenario_moves_power_and_reduces_evaluated_cost() -> None:
    payload = scenario_snapshot("off-peak-cost")
    decision = payload["decisions"][0]
    assert decision["start_minute"] >= 22 * 60
    assert decision["comparison"] == {
        "charge_now_vnd": 68000.0,
        "optimized_vnd": 32000.0,
        "saving_vnd": 36000.0,
    }
    assert payload["evidence"]["verification_statuses"] == ["PASS"]


def test_power_scenario_never_exceeds_site_cap_and_reallocates_on_next_event() -> None:
    initial = scenario_snapshot("site-power", 0)
    advanced = scenario_snapshot("site-power", 1)
    for payload in (initial, advanced):
        for station in payload["stations"]:
            assert station["load_kw"] <= station["capacity_kw"]
            assert station["load_kw"] == sum(item["power_kw"] for item in station["allocations"])
        assert payload["evidence"]["verification_statuses"] == ["PASS"]
    assert initial["current_minute"] < advanced["current_minute"]
    assert initial["stations"][0]["allocations"] != advanced["stations"][0]["allocations"]


def test_reroute_scenario_distinguishes_spare_power_from_physical_occupancy() -> None:
    payload = scenario_snapshot("wait-or-reroute", 0)
    station_a = payload["stations"][0]
    alternatives = payload["decisions"][0]["alternatives"]
    assert station_a["load_kw"] < station_a["capacity_kw"]
    assert len(station_a["allocations"]) == station_a["charger_count"]
    assert alternatives[1]["completion_minute"] < alternatives[0]["completion_minute"]
    assert payload["decisions"][0]["station_id"] == "station-b"


def test_step_is_clamped_and_unknown_scenario_is_rejected() -> None:
    assert scenario_snapshot("site-power", 99)["step_index"] == scenario_snapshot("site-power", 0)["max_step"]
    try:
        scenario_snapshot("missing")
    except KeyError as error:
        assert "unknown scenario" in str(error)
    else:
        raise AssertionError("unknown scenario must fail")

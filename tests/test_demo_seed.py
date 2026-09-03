from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

import pytest

from scripts import seed_demo_network as demo_seed
from src.db.models.catalog import ChargerType
from src.db.models.station import ChargingStation, StationStatus


class FakeSeedSession:
    def __init__(self) -> None:
        self.station: Any | None = None
        self.template = SimpleNamespace(id=uuid.uuid4())
        self.commit_calls = 0
        self.scalar_calls = 0

    async def scalar(self, statement: Any) -> Any | None:
        self.scalar_calls += 1
        entity = statement.column_descriptions[0]["entity"]
        if entity is ChargingStation:
            return self.station
        if entity is ChargerType:
            return self.template
        raise AssertionError(f"Unexpected demo seed query: {statement}")

    async def commit(self) -> None:
        self.commit_calls += 1


class FakeStationService:
    payloads: list[Any] = []

    def __init__(self, db: FakeSeedSession) -> None:
        self.db = db

    async def provision(self, payload: Any) -> Any:
        self.payloads.append(payload)
        station = SimpleNamespace(
            code=payload.code,
            status=payload.status,
            chargers=[SimpleNamespace(connectors=[object(), object()])],
            metadata_json=None,
        )
        self.db.station = station
        return station


@pytest.mark.asyncio
async def test_demo_seed_is_blocked_in_production() -> None:
    session = FakeSeedSession()

    with pytest.raises(
        demo_seed.DemoSeedBlockedError,
        match="disabled in production",
    ):
        await demo_seed.seed_demo_network(session, environment="production")

    assert session.scalar_calls == 0
    assert session.commit_calls == 0


@pytest.mark.asyncio
async def test_demo_seed_caller_cannot_override_production_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSeedSession()
    monkeypatch.setattr(demo_seed.settings, "app_env", "production")

    with pytest.raises(
        demo_seed.DemoSeedBlockedError,
        match="disabled in production",
    ):
        await demo_seed.seed_demo_network(session, environment="testing")

    assert session.scalar_calls == 0
    assert session.commit_calls == 0


@pytest.mark.asyncio
async def test_demo_seed_is_explicit_idempotent_and_uses_exact_template(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSeedSession()
    FakeStationService.payloads = []
    monkeypatch.setattr(demo_seed, "StationService", FakeStationService)

    first = await demo_seed.seed_demo_network(session, environment="testing")
    second = await demo_seed.seed_demo_network(session, environment="testing")

    assert first["created"] == 1
    assert first["unchanged"] == 0
    assert first["connector_count"] == 2
    assert first["provenance"] == "P036_SIMULATED"
    assert second["created"] == 0
    assert second["unchanged"] == 1
    assert session.commit_calls == 1
    assert len(FakeStationService.payloads) == 1

    payload = FakeStationService.payloads[0]
    assert payload.code == demo_seed.DEMO_STATION_CODE
    assert payload.status is StationStatus.ACTIVE
    assert payload.grid_power_limit_kw == 120
    assert payload.idempotency_key == demo_seed.DEMO_SEED_KEY
    assert len(payload.charger_mix) == 1
    assert payload.charger_mix[0].charger_type_id == session.template.id
    assert payload.charger_mix[0].quantity == 1
    assert demo_seed.DEMO_CHARGER_TYPE_CODE == "VF_DC_60_2"
    assert session.station.metadata_json == {
        "provenance": "P036_SIMULATED",
        "seed": demo_seed.DEMO_SEED_KEY,
    }

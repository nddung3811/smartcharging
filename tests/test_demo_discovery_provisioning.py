from __future__ import annotations

import uuid
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest

from src.services import demo_discovery_provisioning as provisioning


def test_production_runtime_cannot_be_bypassed_by_caller_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(provisioning.settings, "app_env", "production")

    with pytest.raises(provisioning.DemoDiscoveryProvisioningBlockedError):
        provisioning.assert_demo_provisioning_allowed("testing")


def test_operational_coordinate_projection_is_deterministic_and_does_not_mutate_raw_value() -> None:
    raw = Decimal("11.5415883")

    projected = provisioning._operational_coordinate(raw)

    assert projected == Decimal("11.541588")
    assert raw == Decimal("11.5415883")


class _Scalars:
    def __init__(self, values: list[Any]) -> None:
        self.values = values

    def all(self) -> list[Any]:
        return self.values


class _Session:
    def __init__(self, snapshot: Any, record: Any, template: Any) -> None:
        self.snapshot = snapshot
        self.results = iter(([record], [template], []))
        self.commits = 0

    async def scalar(self, statement: Any) -> Any:
        del statement
        return self.snapshot

    async def scalars(self, statement: Any) -> _Scalars:
        del statement
        return _Scalars(list(next(self.results)))

    async def commit(self) -> None:
        self.commits += 1


@pytest.mark.asyncio
async def test_bulk_provisioning_rerun_skips_already_linked_record(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(provisioning.settings, "app_env", "testing")
    snapshot = SimpleNamespace(id=uuid.uuid4())
    record = SimpleNamespace(
        id=uuid.uuid4(),
        operational_station_id=uuid.uuid4(),
        demo_equipment=[
            {
                "charger_type_code": "VF_AC_11_2",
                "connector_type": "type_2",
                "connector_count": 2,
                "connector_max_power_kw": "11",
                "quantity": 1,
            }
        ],
    )
    template = SimpleNamespace(
        id=uuid.uuid4(),
        code="VF_AC_11_2",
        connector_type="type_2",
        connector_count=2,
        connector_max_power_kw=Decimal("11"),
    )
    session = _Session(snapshot, record, template)

    report = await provisioning.provision_demo_discovery_network(session, batch_size=10)  # type: ignore[arg-type]

    assert (report.selected, report.created, report.unchanged, report.conflicted) == (1, 0, 1, 0)
    assert session.commits == 1

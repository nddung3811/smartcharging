"""Business readiness derived from canonical operational network state."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.charger import Charger, ChargerConnector
from src.db.models.station import ChargingStation, StationStatus
from src.integrations.connectors import VERIFIED_SUPPORTED_CONNECTORS
from src.schemas.health import ReadinessReason


@dataclass(frozen=True, slots=True)
class ReadinessSnapshot:
    reason_code: ReadinessReason
    operational_station_count: int = 0
    connector_count: int = 0
    verified_supported_connector_count: int = 0

    @property
    def is_ready(self) -> bool:
        return self.reason_code is ReadinessReason.READY


_MESSAGES = {
    ReadinessReason.DATABASE_UNAVAILABLE: "Database is unavailable.",
    ReadinessReason.NO_OPERATIONAL_STATION: "No operational charging station is configured.",
    ReadinessReason.NO_CONNECTOR: "Operational stations have no physical connector.",
    ReadinessReason.NO_VERIFIED_ENGINE_SUPPORTED_CONNECTOR: (
        "No operational station has a connector supported by the verified engine; "
        "supported connectors are ccs2 and chademo."
    ),
    ReadinessReason.READY: "Operational network is ready for verified charging decisions.",
}


def readiness_message(reason: ReadinessReason) -> str:
    return _MESSAGES[reason]


async def inspect_business_readiness(db: AsyncSession) -> ReadinessSnapshot:
    operational_filters = (
        ChargingStation.deleted_at.is_(None),
        ChargingStation.status.in_((StationStatus.ACTIVE, StationStatus.BUSY)),
    )
    station_count = int(await db.scalar(select(func.count(ChargingStation.id)).where(*operational_filters)) or 0)
    if station_count == 0:
        return ReadinessSnapshot(ReadinessReason.NO_OPERATIONAL_STATION)

    connector_base = (
        select(func.count(ChargerConnector.id))
        .join(Charger, Charger.id == ChargerConnector.charger_id)
        .join(ChargingStation, ChargingStation.id == Charger.station_id)
        .where(*operational_filters)
    )
    connector_count = int(await db.scalar(connector_base) or 0)
    if connector_count == 0:
        return ReadinessSnapshot(
            ReadinessReason.NO_CONNECTOR,
            operational_station_count=station_count,
        )

    supported_values = tuple(item.value for item in VERIFIED_SUPPORTED_CONNECTORS)
    supported_count = int(
        await db.scalar(connector_base.where(ChargerConnector.connector_type.in_(supported_values))) or 0
    )
    if supported_count == 0:
        return ReadinessSnapshot(
            ReadinessReason.NO_VERIFIED_ENGINE_SUPPORTED_CONNECTOR,
            operational_station_count=station_count,
            connector_count=connector_count,
        )
    return ReadinessSnapshot(
        ReadinessReason.READY,
        operational_station_count=station_count,
        connector_count=connector_count,
        verified_supported_connector_count=supported_count,
    )

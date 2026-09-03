import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.connectors import ConnectorType, normalize_connector
from src.db.models.catalog import VehicleModel
from src.db.models.vehicle import Vehicle
from src.repositories.catalog import VehicleModelRepository
from src.repositories.charging_session import ChargingSessionRepository
from src.repositories.vehicle import VehicleRepository
from src.schemas.vehicle import VehicleCreate, VehicleSocUpdate, VehicleUpdate
from src.services.base import (
    ConflictError,
    InvalidStateError,
    ResourceNotFoundError,
    transaction,
    utc_now,
)


class VehicleService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.vehicles = VehicleRepository(session)
        self.vehicle_models = VehicleModelRepository(session)
        self.charging_sessions = ChargingSessionRepository(session)

    async def create(self, user_id: uuid.UUID, payload: VehicleCreate) -> Vehicle:
        async with transaction(self.session):
            if await self.vehicles.license_plate_exists_for_user(
                user_id, payload.license_plate
            ):
                raise ConflictError("License plate already exists for this user")
            model = await self.vehicle_models.get_published(payload.vehicle_model_id)
            if model is None:
                raise ResourceNotFoundError("Published vehicle model not found")
            capability = _preferred_verified_capability(model)
            if capability is None:
                raise ResourceNotFoundError(
                    "Vehicle model has no declared connector supported by the verified engine"
                )
            connector_type, max_power_kw = capability
            values = payload.model_dump()
            values.update(
                user_id=user_id,
                battery_capacity_kwh=model.battery_capacity_kwh,
                max_charging_power_kw=max_power_kw,
                connector_type=connector_type,
                charging_efficiency=model.charging_efficiency,
                energy_consumption_kwh_per_100_km=(
                    model.energy_consumption_kwh_per_100_km
                ),
            )
            vehicle = await self.vehicles.create(values)
            return await self.get_for_user(vehicle.id, user_id)

    async def get_for_user(
        self,
        vehicle_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Vehicle:
        vehicle = await self.vehicles.get_by_id_for_user(vehicle_id, user_id)
        if vehicle is None:
            raise ResourceNotFoundError("Vehicle not found")
        return vehicle

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        *,
        active_only: bool = True,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Vehicle]:
        return await self.vehicles.list_by_user(
            user_id,
            active_only=active_only,
            offset=offset,
            limit=limit,
        )

    async def update(
        self,
        vehicle_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: VehicleUpdate,
    ) -> Vehicle:
        async with transaction(self.session):
            vehicle = await self.vehicles.get_by_id_for_user(vehicle_id, user_id)
            if vehicle is None:
                raise ResourceNotFoundError("Vehicle not found")
            values = payload.model_dump(exclude_unset=True)
            license_plate = values.get("license_plate")
            if license_plate and await self.vehicles.license_plate_exists_for_user(
                user_id,
                license_plate,
                exclude_vehicle_id=vehicle_id,
            ):
                raise ConflictError("License plate already exists for this user")
            await self.vehicles.update(vehicle, values)
            return await self.get_for_user(vehicle.id, user_id)

    async def update_soc(
        self,
        vehicle_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: VehicleSocUpdate,
    ) -> Vehicle:
        """Store a resident-confirmed SoC observation outside an active session."""

        async with transaction(self.session):
            vehicle = await self.vehicles.get_by_id_for_user(vehicle_id, user_id)
            if vehicle is None:
                raise ResourceNotFoundError("Vehicle not found")
            if await self.charging_sessions.get_active_by_vehicle(vehicle.id):
                raise InvalidStateError(
                    "Cannot update vehicle SoC manually during an active charging session",
                    detail_code="vehicle_soc_active_session",
                )
            observed_at = payload.observed_at or utc_now()
            if observed_at > utc_now() + timedelta(minutes=5):
                raise ConflictError(
                    "SoC observation timestamp cannot be in the future",
                    detail_code="vehicle_soc_future_observation",
                )
            if vehicle.soc_observed_at is not None and observed_at <= vehicle.soc_observed_at:
                raise ConflictError(
                    "SoC observation is not newer than the stored value",
                    detail_code="vehicle_soc_stale_observation",
                )
            await self.vehicles.update(
                vehicle,
                {
                    "current_soc": payload.current_soc,
                    "soc_observed_at": observed_at,
                    "soc_source": payload.source,
                },
            )
            return await self.get_for_user(vehicle.id, user_id)


def _preferred_verified_capability(
    model: VehicleModel,
) -> tuple[ConnectorType, Decimal] | None:
    """Choose an exact declared capability without inventing connector support."""

    connectors = [normalize_connector(item) for item in model.connector_types or []]
    if model.max_dc_power_kw is not None:
        for connector in connectors:
            if connector in {ConnectorType.CCS2, ConnectorType.CHADEMO}:
                return connector, model.max_dc_power_kw
    if model.max_ac_power_kw is not None and ConnectorType.TYPE_2 in connectors:
        return ConnectorType.TYPE_2, model.max_ac_power_kw
    return None

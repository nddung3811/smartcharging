"""Read-only service adapters for conversational estimates and insights."""

from __future__ import annotations

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any
from uuid import UUID

from langchain_core.tools import InjectedToolArg, tool
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.tools._common import run_tool, success
from src.db.models.pricing import PricingPolicy
from src.repositories.user import UserRepository
from src.repositories.vehicle import VehicleRepository
from src.services.base import ResourceNotFoundError, utc_now
from src.services.charging_session import ChargingSessionService
from src.services.verified_decision import VerifiedDecisionService


async def _actor(db: AsyncSession, user_id: UUID):
    actor = await UserRepository(db).get_active_by_id(user_id)
    if actor is None:
        raise ResourceNotFoundError("Active user not found")
    return actor


@tool
async def estimate_charging_quote(
    vehicle_id: UUID,
    current_soc: int,
    target_soc: int,
    station_id: UUID | None = None,
    *,
    user_id: Annotated[UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Estimate energy, price and ideal duration without creating a request or offer."""

    async def operation():
        vehicle = await VehicleRepository(db).get_by_id_for_user(vehicle_id, user_id)
        if vehicle is None:
            raise ResourceNotFoundError("Vehicle not found")
        delta = Decimal(target_soc) - Decimal(current_soc)
        if delta <= 0:
            raise ValueError("target_soc must exceed current_soc")
        grid_energy = vehicle.battery_capacity_kwh * delta / Decimal("100") / vehicle.charging_efficiency
        moment = utc_now()
        policy = await db.scalar(
            select(PricingPolicy)
            .where(
                PricingPolicy.is_active.is_(True),
                PricingPolicy.effective_from <= moment,
                or_(PricingPolicy.effective_to.is_(None), PricingPolicy.effective_to > moment),
                or_(PricingPolicy.station_id == station_id, PricingPolicy.station_id.is_(None)),
            )
            .order_by(PricingPolicy.station_id.desc().nulls_last(), PricingPolicy.version.desc())
            .limit(1)
        )
        rate = Decimal(str(policy.energy_rate_vnd_per_kwh)) if policy else Decimal("3858")
        power = vehicle.max_charging_power_kw
        return success(
            {
                "vehicle_id": str(vehicle.id),
                "current_soc": current_soc,
                "target_soc": target_soc,
                "grid_energy_kwh": str(grid_energy.quantize(Decimal("0.01"))),
                "estimated_cost": str((grid_energy * rate).quantize(Decimal("1"), rounding=ROUND_HALF_UP)),
                "energy_rate_vnd_per_kwh": str(rate),
                "estimated_ideal_minutes": str((grid_energy / power * Decimal("60")).quantize(Decimal("0.1"))),
                "assumed_power_kw": str(power),
                "currency": policy.currency if policy else "VND",
                "pricing_source": "active_pricing_policy" if policy else "system_default_rate",
                "read_only": True,
                "non_verified": True,
            }
        )

    return await run_tool(operation)


@tool
async def explain_verified_offer(
    offer_id: UUID, *, user_id: Annotated[UUID, InjectedToolArg], db: Annotated[AsyncSession, InjectedToolArg]
) -> dict[str, Any]:
    """Explain one owned verified offer from persisted evidence."""

    async def operation():
        return success(await VerifiedDecisionService(db).explain_offer(offer_id, await _actor(db, user_id)))

    return await run_tool(operation)


@tool
async def compare_verified_strategies(
    charging_request_id: UUID,
    *,
    user_id: Annotated[UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Compare strategies over one owned request's verified offers."""

    async def operation():
        return success(
            await VerifiedDecisionService(db).compare_strategies(charging_request_id, await _actor(db, user_id))
        )

    return await run_tool(operation)


@tool
async def summarize_charging_spend(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    *,
    user_id: Annotated[UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Aggregate completed-session energy and spend for an owned date interval."""

    async def operation():
        sessions = await ChargingSessionService(db).list_history_for_user(user_id, limit=10000)
        filtered = [
            item
            for item in sessions
            if (date_from is None or (item.ended_at or item.created_at) >= date_from)
            and (date_to is None or (item.ended_at or item.created_at) < date_to)
        ]
        total = sum((Decimal(str(item.total_amount or item.actual_cost or 0)) for item in filtered), Decimal("0"))
        energy = sum((Decimal(str(item.delivered_energy_kwh or 0)) for item in filtered), Decimal("0"))
        return success(
            {
                "session_count": len(filtered),
                "total_cost": str(total),
                "delivered_energy_kwh": str(energy),
                "currency": "VND",
                "date_from": date_from.isoformat() if date_from else None,
                "date_to": date_to.isoformat() if date_to else None,
            }
        )

    return await run_tool(operation)

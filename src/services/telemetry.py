import logging
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.db.models.charger import ChargerStatus
from src.db.models.charger_telemetry import ChargerTelemetry, TelemetryProcessingStatus
from src.db.models.charging_request import ChargingRequest, ChargingRequestStatus
from src.db.models.charging_session import ChargingSessionStatus
from src.db.models.grid import GridTelemetry
from src.db.models.notification import NotificationType
from src.db.models.user import User
from src.db.models.vehicle import Vehicle
from src.repositories.charger import ChargerRepository
from src.repositories.charging_session import ChargingSessionRepository
from src.repositories.station import ConnectorRepository, StationRepository
from src.repositories.telemetry import (
    ChargerTelemetryRepository,
    GridTelemetryRepository,
)
from src.schemas.charger_telemetry import ChargerTelemetryCreate
from src.schemas.charging_session import SessionTickRequest
from src.schemas.grid import GridTelemetryCreate
from src.services.base import BusinessRuleError, ConflictError, ResourceNotFoundError, transaction
from src.services.charging_session import ChargingSessionService
from src.services.notification import NotificationService
from src.services.notification_rendering import NotificationFactBundle

logger = logging.getLogger(__name__)


class TelemetryService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.charger_telemetry = ChargerTelemetryRepository(session)
        self.grid_telemetry = GridTelemetryRepository(session)
        self.chargers = ChargerRepository(session)
        self.sessions = ChargingSessionRepository(session)
        self.connectors = ConnectorRepository(session)
        self.stations = StationRepository(session)

    async def ingest_charger(
        self,
        payload: ChargerTelemetryCreate,
    ) -> ChargerTelemetry:
        async with transaction(self.session):
            charger = await self.chargers.get_for_update(payload.charger_id)
            if charger is None:
                raise ResourceNotFoundError("Charger not found")
            replay = await self.charger_telemetry.get_by_source_event(
                payload.source, payload.source_event_id
            )
            if replay is not None:
                if replay.charger_id != payload.charger_id:
                    raise ConflictError(
                        "Telemetry event identity belongs to another charger",
                        detail_code="telemetry_event_identity_conflict",
                    )
                return replay
            charging_session = None
            if payload.charging_session_id:
                charging_session = await self.sessions.get_by_id(
                    payload.charging_session_id
                )
                if charging_session is None:
                    raise ResourceNotFoundError("Charging session not found")
                if charging_session.charger_id != payload.charger_id:
                    raise BusinessRuleError("Session does not belong to charger")
                if payload.connector_id and charging_session.connector_id != payload.connector_id:
                    raise BusinessRuleError("Session does not belong to connector")
            telemetry = await self.charger_telemetry.create(payload.model_dump())
            if payload.power_kw is not None and payload.power_kw > charger.max_power_kw:
                return await self._finish_observation(
                    telemetry,
                    TelemetryProcessingStatus.REJECTED_POWER_LIMIT,
                    "power_exceeds_charger_limit",
                )
            status = charger.status
            if payload.status:
                try:
                    status = ChargerStatus(payload.status)
                except ValueError:
                    return await self._finish_observation(
                        telemetry,
                        TelemetryProcessingStatus.REJECTED_INVALID_STATUS,
                        "unknown_charger_status",
                    )
            state_times = [charger.last_seen_at]
            if charging_session is not None:
                state_times.append(charging_session.last_meter_at)
            latest_state_time = max((item for item in state_times if item is not None), default=None)
            if latest_state_time is not None and payload.occurred_at <= latest_state_time:
                return await self._finish_observation(
                    telemetry,
                    TelemetryProcessingStatus.IGNORED_OUT_OF_ORDER,
                    "event_time_not_newer_than_current_state",
                )
            if charging_session is not None and charging_session.status == ChargingSessionStatus.CHARGING:
                if (
                    payload.energy_kwh is not None
                    and charging_session.last_meter_value_kwh is not None
                    and payload.energy_kwh < charging_session.last_meter_value_kwh
                ):
                    return await self._finish_observation(
                        telemetry,
                        TelemetryProcessingStatus.REJECTED_METER_REGRESSION,
                        "session_meter_value_decreased",
                    )
                if (
                    charging_session.last_meter_at is not None
                    and (payload.occurred_at - charging_session.last_meter_at).total_seconds() > 300
                ):
                    return await self._finish_observation(
                        telemetry,
                        TelemetryProcessingStatus.REJECTED_TELEMETRY_GAP,
                        "session_meter_gap_exceeds_300_seconds",
                    )
            current_power = (
                Decimal("0")
                if status is ChargerStatus.FAULTED
                else payload.power_kw
                if payload.power_kw is not None
                else charger.current_power_kw
            )
            await self.chargers.update_operational_status(
                charger,
                status=status,
                current_power_kw=current_power,
                last_seen_at=payload.occurred_at,
            )
            if status is ChargerStatus.FAULTED:
                await self._recover_from_charger_fault(charger.id, payload.occurred_at)
            if (
                charging_session is not None
                and charging_session.status == ChargingSessionStatus.CHARGING
            ):
                await ChargingSessionService(self.session).tick(
                    payload.charging_session_id,
                    SessionTickRequest(
                        measured_at=payload.occurred_at,
                        power_kw=payload.power_kw,
                        meter_energy_kwh=payload.energy_kwh,
                        measured_soc=payload.soc,
                    ),
                )
            return await self._finish_observation(
                telemetry,
                TelemetryProcessingStatus.APPLIED,
            )

    async def _finish_observation(
        self,
        telemetry: ChargerTelemetry,
        status: TelemetryProcessingStatus,
        reason: str | None = None,
    ) -> ChargerTelemetry:
        return await self.charger_telemetry.update(
            telemetry,
            {"processing_status": status.value, "processing_reason": reason},
        )

    async def _recover_from_charger_fault(
        self, charger_id: uuid.UUID, occurred_at: datetime
    ) -> None:
        """Fail the physical session and publish fresh non-binding reroute offers."""
        active = await self.sessions.get_active_by_charger(charger_id)
        if active is None or active.status not in {
            ChargingSessionStatus.STARTING,
            ChargingSessionStatus.CHARGING,
            ChargingSessionStatus.PAUSED,
        }:
            return
        await self.sessions.update(
            active,
            {
                "status": ChargingSessionStatus.FAILED,
                "current_power_kw": Decimal("0"),
                "last_meter_at": occurred_at,
            },
        )
        if active.request_id is None:
            return
        request = await self.session.get(ChargingRequest, active.request_id)
        vehicle = await self.session.get(Vehicle, active.vehicle_id)
        if request is None or vehicle is None:
            return
        request.status = ChargingRequestStatus.WAITING
        actor = await self.session.get(User, vehicle.user_id)
        if actor is None:
            return

        offer_payload: list[dict[str, object]] = []
        decision_verdict = "UNRESOLVED"
        decision_reason = "NO_VERIFIED_ALTERNATIVE"
        try:
            from src.services.verified_decision import VerifiedDecisionService

            verdict, _, offers = await VerifiedDecisionService(self.session).recommend(
                request.id, actor
            )
            decision_verdict = verdict
            decision_reason = "FRESH_VERIFIED_ALTERNATIVES"
            offer_payload = [
                {
                    "id": str(item.id),
                    "station_id": str(item.station_id),
                    "station_name": item.station_name,
                    "source_version": item.source_version,
                    "travel_minutes": item.travel_minutes,
                    "charging_start_at": item.charging_start_at.isoformat(),
                    "completion_at": item.completion_at.isoformat(),
                    "user_energy_fee": (
                        str(item.user_energy_fee)
                        if item.user_energy_fee is not None
                        else None
                    ),
                    "verification_status": item.verification_status,
                    "evidence_refs": item.evidence_refs,
                    "requested_target_soc": (
                        str(item.requested_target_soc)
                        if item.requested_target_soc is not None
                        else None
                    ),
                    "expected_final_soc": (
                        str(item.expected_final_soc)
                        if item.expected_final_soc is not None
                        else None
                    ),
                    "verified_energy_kwh": (
                        str(item.verified_energy_kwh)
                        if item.verified_energy_kwh is not None
                        else None
                    ),
                    "is_partial_fulfillment": item.is_partial_fulfillment,
                }
                for item in offers
            ]
        except Exception as exc:
            # The fault transition remains authoritative even when Mapbox or the
            # solver cannot prove a reroute at this instant.
            decision_reason = getattr(exc, "code", "REROUTE_EVALUATION_ERROR").upper()
            logger.exception(
                "Verified reroute could not be produced for faulted session %s",
                active.id,
            )
            offer_payload = []

        content = (
            f"Trụ đang sạc gặp sự cố. Hệ thống đã xác minh {len(offer_payload)} "
            "phương án chuyển trạm; hãy mở bản đồ để chọn lại."
            if offer_payload
            else "Trụ đang sạc gặp sự cố. Chưa thể xác minh trạm thay thế; hệ thống sẽ giữ yêu cầu ở trạng thái chờ."
        )
        await NotificationService(self.session).create_from_facts(
            user_id=actor.id,
            bundle=NotificationFactBundle(
                event="verified_charger_fault_reroute",
                entity_key="charging_session_id",
                entity_id=str(active.id),
                notification_type=NotificationType.CHARGER_FAULT,
                title="Cần chuyển trạm sạc",
                fallback_content=content,
                facts={
                    "decision_verdict": decision_verdict,
                    "decision_reason": decision_reason,
                    "verified_offer_count": len(offer_payload),
                },
                evidence={
                    "charging_request_id": str(request.id),
                    "faulted_charger_id": str(charger_id),
                    "occurred_at": occurred_at.isoformat(),
                    "requires_fresh_acceptance": True,
                    "authority": "telemetry_and_verified_m3_m4",
                    "verified_offers": offer_payload,
                },
            ),
        )

    async def ingest_grid(self, payload: GridTelemetryCreate) -> GridTelemetry:
        if payload.total_load_kw != payload.base_load_kw + payload.ev_load_kw:
            raise BusinessRuleError("total_load_kw must equal base_load_kw + ev_load_kw")
        async with transaction(self.session):
            return await self.grid_telemetry.create(payload.model_dump())

    async def capture_simulated_station_load(
        self, station_id: uuid.UUID, measured_at: datetime
    ) -> GridTelemetry | None:
        """Persist simulator utilization so overload detection has live samples."""

        latest = await self.grid_telemetry.get_latest_for_station(station_id)
        if (
            latest is not None
            and latest.source != "simulator_worker"
            and (measured_at - latest.measured_at).total_seconds()
            <= settings.overload_telemetry_max_age_seconds
        ):
            return None
        station = await self.stations.get_design(station_id)
        if station is None:
            return None
        power_limit = sum(
            (
                connector.max_power_kw
                for charger in station.chargers
                if charger.is_enabled
                for connector in charger.connectors
            ),
            Decimal("0"),
        )
        if power_limit <= 0:
            return None
        charging_sessions = await self.sessions.list_charging_for_station(station_id)
        ev_load = sum(
            (item.current_power_kw for item in charging_sessions), Decimal("0")
        )
        return await self.grid_telemetry.create(
            GridTelemetryCreate(
                station_id=station_id,
                measured_at=measured_at,
                base_load_kw=Decimal("0"),
                ev_load_kw=ev_load,
                total_load_kw=ev_load,
                power_limit_kw=power_limit,
                source="simulator_worker",
                raw_payload={"derived_from": "active_charging_sessions"},
            ).model_dump()
        )

    async def latest_for_charger(
        self, charger_id: uuid.UUID
    ) -> ChargerTelemetry | None:
        return await self.charger_telemetry.get_latest_for_charger(charger_id)

    async def charger_history(
        self,
        charger_id: uuid.UUID,
        start_time: datetime,
        end_time: datetime,
    ) -> list[ChargerTelemetry]:
        return await self.charger_telemetry.list_for_charger_in_range(
            charger_id, start_time, end_time
        )

    async def latest_grid(self) -> GridTelemetry | None:
        return await self.grid_telemetry.get_latest()

    async def grid_history(
        self, start_time: datetime, end_time: datetime
    ) -> list[GridTelemetry]:
        return await self.grid_telemetry.list_in_range(start_time, end_time)

"""Compose application state, the verified decision agent and the M3 engine."""

from __future__ import annotations

import dataclasses
import enum
import math
import time
import uuid
from functools import partial
from types import SimpleNamespace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from anyio import CapacityLimiter, to_thread

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.config import settings
from src.core.connectors import ConnectorContractError
from src.db.models.charger import Charger, ChargerConnector
from src.db.models.charging_request import ChargingRequest, ChargingRequestStatus
from src.db.models.charging_schedule import (
    VERIFIED_OPTIMIZATION_METHOD,
    ChargingSchedule,
    ChargingScheduleStatus,
)
from src.db.models.schedule_slot import ScheduleSlot
from src.db.models.station import ChargingStation
from src.db.models.user import User, UserRole
from src.db.models.vehicle import Vehicle
from src.db.models.verified_decision import OptimizationRun, VerifiedActionProposal, VerifiedOffer
from src.integrations.economics import VerifiedEconomicsAdapter
from src.integrations.request_capabilities import (
    application_request_capabilities,
    verified_request_capabilities,
)
from src.integrations.state import (
    PostgreSQLVerifiedStateAdapter,
    SingleSnapshotStateProvider,
    SnapshotBundle,
    VerifiedStateAdapterError,
)
from src.repositories.charging_request import ChargingRequestRepository
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.services.base import (
    BusinessRuleError,
    InvalidStateError,
    ProvenInfeasibleError,
    ResourceNotFoundError,
    RevalidationRequiredError,
    StaleDecisionError,
    VerificationUnresolvedError,
    transaction,
    utc_now,
)
from src.services.optimization_run import OptimizationRunService
from src.verified_charging.economics.models import EconomicComparisonContext
from src.verified_charging.economics.ranking import rank_verified_offers_by_cost
from src.verified_charging.network_offers.contracts import (
    NetworkRecommendationResult,
    OfferStatus,
)
from src.verified_charging.network_offers.coordinator import recommend_initial_network
from src.verified_decision_agent.contracts import (
    AgentWorkingState,
    ConstraintStrength,
    EvidenceKind,
    EvidenceRef,
    GroundedConstraint,
    OfferIdentity,
    PendingOffer,
)
from src.verified_decision_agent.conversation import (
    ConversationAgent,
    ConversationOutcomeKind,
    ConversationTurnInput,
)
from src.verified_decision_agent.grounding import (
    GroundingProposal,
    IntentKind,
    ProposedConstraint,
    ProposedStationMention,
)
from src.verified_decision_agent.provider import GroundingRequest
from src.verified_decision_agent.recommendation import RecommendationSettings
from src.verified_decision_agent.recommendation_flow import (
    RecommendationAgent,
    RecommendationOutcomeKind,
    RecommendationTurnInput,
)


_SOLVER_LIMITER = CapacityLimiter(2)


async def _run_solver(function, *args, **kwargs):
    # Cancellation waits for the solve to finish so capacity is not released
    # while native solver threads are still running.
    return await to_thread.run_sync(
        partial(function, *args, **kwargs), limiter=_SOLVER_LIMITER
    )


def _solver_request(request: ChargingRequest):
    """Materialize scalar inputs on the event loop before entering a thread."""
    capabilities = application_request_capabilities(request)
    vehicle = request.vehicle
    return SimpleNamespace(
        id=request.id,
        required_energy_kwh=request.required_energy_kwh,
        departure_time=request.departure_time,
        preferred_station_id=request.preferred_station_id,
        connector_capabilities=[item.as_record() for item in capabilities],
        vehicle=SimpleNamespace(
            battery_capacity_kwh=vehicle.battery_capacity_kwh,
            charging_efficiency=vehicle.charging_efficiency,
        ),
    )


def reservation_arrival_buffer_minutes(route_duration_minutes: Decimal) -> int:
    """Return a bounded traffic/check-in buffer derived from verified travel time."""

    calculated = math.ceil(
        float(route_duration_minutes) * settings.reservation_buffer_ratio
    )
    return max(
        settings.reservation_buffer_min_minutes,
        min(settings.reservation_buffer_max_minutes, calculated),
    )


class _DatabaseGroundingProvider:
    """Expose already validated application fields through M4's grounding boundary."""

    def __init__(self, proposal: GroundingProposal) -> None:
        self._proposal = proposal

    def propose_grounding(self, request: GroundingRequest) -> GroundingProposal:
        del request
        return self._proposal


class VerifiedAcceptanceSource(str, enum.Enum):
    """Authenticated authority that requested a verified schedule commit."""

    USER_ACCEPTANCE = "authenticated_user_acceptance"
    APPROVED_RESCHEDULE = "approved_reschedule"


class VerifiedDecisionService:
    """Recommend, revalidate and commit only evidence-backed network allocations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.requests = ChargingRequestRepository(session)
        self.schedules = ChargingScheduleRepository(session)

    async def recommend(
        self,
        request_id: uuid.UUID,
        actor: User,
        *,
        required_station_id: uuid.UUID | None = None,
    ) -> tuple[str, str, list[VerifiedOffer]]:
        request = await self._request_for_actor(request_id, actor)
        self._validate_request(request)
        started_at = time.perf_counter()
        run = await OptimizationRunService.start_durable(
            user_id=request.user_id,
            request_id=request.id,
            trigger_reason="verified_recommendation",
            input_snapshot=self._optimization_input_snapshot(request, required_station_id),
        )
        try:
            return await self._recommend_with_audit(
                request,
                required_station_id=required_station_id,
                run=run,
                started_at=started_at,
            )
        except Exception as exc:
            await OptimizationRunService.finish_durable(
                run.id,
                status=self._optimization_failure_status(exc),
                duration_ms=self._duration_ms(started_at),
                error_code=self._optimization_error_code(exc),
            )
            raise

    async def _recommend_with_audit(
        self,
        request: ChargingRequest,
        *,
        required_station_id: uuid.UUID | None,
        run: OptimizationRun,
        started_at: float,
    ) -> tuple[str, str, list[VerifiedOffer]]:
        bundle = await self._snapshot(request)
        verified_energy = request.required_energy_kwh
        solver_request = _solver_request(request)
        turn, result = await _run_solver(
            self._run_recommendation,
            solver_request,
            bundle,
            verified_energy,
            required_station_id=required_station_id,
        )
        if turn.kind is RecommendationOutcomeKind.CLARIFICATION_REQUIRED:
            raise BusinessRuleError(turn.clarification.question if turn.clarification else "Missing decision fields")
        if turn.kind is RecommendationOutcomeKind.SAFE_FAILURE or turn.reply is None:
            raise InvalidStateError(turn.failure_reason or "Verified recommendation failed safely")
        if result is None or not result.offers:
            if result and result.diagnostics and all(
                item.status is OfferStatus.PROVEN_INFEASIBLE
                for item in result.diagnostics
            ):
                fallback = await _run_solver(
                    self._find_verified_partial_fallback,
                    solver_request,
                    bundle,
                    required_station_id=required_station_id,
                )
                if fallback is None:
                    raise ProvenInfeasibleError(
                        "Không tìm thấy phương án sạc an toàn trước thời điểm lấy xe."
                    )
                verified_energy, turn, result = fallback
            reason = result.result_reason.value if result and result.result_reason else "NO_VERIFIED_FEASIBLE_OFFER"
            if not result.offers:
                raise VerificationUnresolvedError(
                    f"No solver-verified charging offer: {reason}"
                )

        partial_fallback = verified_energy < request.required_energy_kwh
        expected_final_soc = self._expected_final_soc(request, verified_energy)

        economics = VerifiedEconomicsAdapter(self.session)
        station_intervals = {
            uuid.UUID(offer.station_id): (
                min(item.start_minute for item in offer.candidate_charging_slices),
                max(item.end_minute for item in offer.candidate_charging_slices),
            )
            for offer in result.offers
            if offer.candidate_charging_slices
        }
        tariffs = await economics.tariffs_for(station_intervals)
        economic_ranking = rank_verified_offers_by_cost(
            result.offers,
            tariffs_by_station=tariffs,
            context=EconomicComparisonContext("VND", "VERIFIED_M3_CANONICAL"),
        )
        ranked_offers = tuple(item.offer for item in economic_ranking.offers)
        economic_evidence = {
            item.offer.station_id: item.evidence for item in economic_ranking.offers
        }

        now = utc_now()
        expires_at = min(
            request.departure_time,
            now + timedelta(seconds=settings.proposal_ttl_seconds),
        )
        await self.session.execute(
            update(VerifiedOffer)
            .where(
                VerifiedOffer.request_id == request.id,
                VerifiedOffer.status == "verified_feasible",
            )
            .values(status="stale")
        )
        persisted: list[VerifiedOffer] = []
        for offer in ranked_offers:
            if (
                offer.planned_charger_id is None
                or offer.charging_start_minute is None
                or offer.completion_minute is None
            ):
                raise InvalidStateError("Verified offer is missing its exact allocation")
            connector = await self.session.get(ChargerConnector, uuid.UUID(offer.planned_charger_id))
            if connector is None:
                raise InvalidStateError("Verified connector no longer exists")
            charger = await self.session.get(Charger, connector.charger_id)
            station = await self.session.get(ChargingStation, uuid.UUID(offer.station_id))
            if charger is None or station is None:
                raise InvalidStateError("Verified station equipment no longer exists")
            route = bundle.routes[offer.station_id]
            user_energy_fee, user_rate, currency = await economics.user_energy_fee(
                station.id,
                verified_energy,
                _from_minute(offer.charging_start_minute),
            )
            evidence = economic_evidence[offer.station_id]
            economic_payload = {
                "ranking_status": economic_ranking.status.value,
                "ranking_applied": economic_ranking.ranking_applied,
                "canonical_rank": evidence.canonical_rank,
                "economic_rank": evidence.economic_rank,
                "comparison_status": evidence.comparison_status.value,
                "operator_energy_cost": (
                    str(evidence.total_cost) if evidence.total_cost is not None else None
                ),
                "user_energy_fee": str(user_energy_fee),
                "user_rate_per_kwh": str(user_rate),
                "currency": currency,
                "input_provenance": [item.value for item in evidence.input_provenance],
                "unavailable_reason": (
                    evidence.unavailable_reason.value if evidence.unavailable_reason else None
                ),
            }
            row = await self.session.scalar(
                select(VerifiedOffer).where(
                    VerifiedOffer.request_id == request.id,
                    VerifiedOffer.offer_identity == f"{request.id}:{offer.station_id}",
                    VerifiedOffer.source_version == bundle.state.source_sequence_or_version,
                )
            )
            values = dict(
                user_id=request.user_id,
                request_id=request.id,
                optimization_run_id=run.id,
                station_id=uuid.UUID(offer.station_id),
                station_name=station.name,
                station_address=station.address,
                charger_id=connector.charger_id,
                connector_id=connector.id,
                charger_code=charger.code,
                connector_number=connector.connector_number,
                offer_identity=f"{request.id}:{offer.station_id}",
                source_version=bundle.state.source_sequence_or_version,
                status="verified_feasible",
                routing_source=route.source,
                route_distance_km=route.distance_km.quantize(Decimal("0.01")),
                travel_minutes=offer.travel_minutes,
                arrival_at=_from_minute(offer.arrival_minute),
                charging_start_at=_from_minute(offer.charging_start_minute),
                completion_at=_from_minute(offer.completion_minute),
                solver_payload={
                    "snapshot_minute": bundle.state.current_minute,
                    "offer": _json_value(offer),
                    "connector_max_power_kw": str(connector.max_power_kw),
                    "connector_type": connector.connector_type.value,
                    "requested_energy_kwh": str(request.required_energy_kwh),
                    "verified_energy_kwh": str(verified_energy),
                    "requested_target_soc": str(request.target_soc),
                    "expected_final_soc": str(expected_final_soc),
                    "is_partial_fulfillment": partial_fallback,
                    "economics": economic_payload,
                },
                evidence_payload=_json_value(turn.reply),
                expires_at=expires_at,
            )
            if row is None:
                row = VerifiedOffer(**values)
                self.session.add(row)
            else:
                for name, value in values.items():
                    setattr(row, name, value)
                row.accepted_at = None
            persisted.append(row)
        await self.session.flush()
        for row in persisted:
            await self.session.refresh(row)
        message = turn.reply.grounded_message.rendered_message
        if partial_fallback:
            message = (
                f"Không thể đạt {request.target_soc}% trước thời điểm lấy xe. "
                f"Hệ thống đã xác minh các phương án sạc một phần, dự kiến đạt khoảng "
                f"{expected_final_soc}% đúng deadline."
            )
        await OptimizationRunService(self.session).finish_in_transaction(
            run.id,
            status="succeeded",
            duration_ms=self._duration_ms(started_at),
            network_snapshot_version=bundle.state.source_sequence_or_version,
            solver_metadata={
                "engine": "verified_m3",
                "snapshot_minute": bundle.state.current_minute,
                "candidate_count": len(bundle.state.station_ids),
            },
            result_summary=self._optimization_result_summary(bundle, persisted),
        )
        return (turn.reply.verdict.value, message, persisted)

    @staticmethod
    def _duration_ms(started_at: float) -> int:
        return max(0, int((time.perf_counter() - started_at) * 1000))

    @staticmethod
    def _optimization_failure_status(error: Exception) -> str:
        if isinstance(error, ProvenInfeasibleError):
            return "infeasible"
        if isinstance(error, VerificationUnresolvedError):
            return "unresolved"
        return "failed"

    @staticmethod
    def _optimization_error_code(error: Exception) -> str:
        detail_code = getattr(error, "detail_code", None)
        return str(detail_code or error.__class__.__name__).upper()[:80]

    @staticmethod
    def _optimization_input_snapshot(
        request: ChargingRequest, required_station_id: uuid.UUID | None
    ) -> dict[str, Any]:
        return {
            "request_id": str(request.id),
            "vehicle_id": str(request.vehicle_id),
            "current_soc": str(request.current_soc),
            "target_soc": str(request.target_soc),
            "required_energy_kwh": str(request.required_energy_kwh),
            "earliest_start_time": request.earliest_start_time.isoformat(),
            "departure_time": request.departure_time.isoformat(),
            "connector_capabilities": request.connector_capabilities,
            "max_search_radius_km": str(request.max_search_radius_km),
            "required_station_id": str(required_station_id) if required_station_id else None,
        }

    @staticmethod
    def _optimization_result_summary(
        bundle: SnapshotBundle, offers: list[VerifiedOffer]
    ) -> dict[str, Any]:
        waiting_minutes = [
            max(0, int((offer.charging_start_at - offer.arrival_at).total_seconds() / 60))
            for offer in offers
        ]
        fees = [offer.user_energy_fee for offer in offers if offer.user_energy_fee is not None]
        return {
            "candidate_count": len(bundle.state.station_ids),
            "verified_offer_count": len(offers),
            "expected_waiting_minutes": min(waiting_minutes) if waiting_minutes else None,
            "travel_minutes": min((offer.travel_minutes for offer in offers), default=None),
            "estimated_cost_vnd": str(min(fees)) if fees else None,
            "load_before_kw": None,
            "load_after_kw": None,
            "baseline_saving_vnd": None,
            "infeasibility_reason": None,
        }

    def _run_recommendation(
        self,
        request: ChargingRequest,
        bundle: SnapshotBundle,
        required_energy_kwh: Decimal,
        *,
        required_station_id: uuid.UUID | None = None,
        solve_limit_seconds: float | None = None,
    ):
        captured: dict[str, NetworkRecommendationResult] = {}

        def recommender(snapshot, network_request, top_k):
            result = recommend_initial_network(
                snapshot,
                dataclasses.replace(
                    network_request,
                    connector_capabilities=verified_request_capabilities(request),
                ),
                top_k,
            )
            captured["result"] = result
            return result

        turn = RecommendationAgent(
            _DatabaseGroundingProvider(
                self._grounding_proposal(
                    request,
                    required_energy_kwh,
                    required_station_id=required_station_id,
                )
            ),
            SingleSnapshotStateProvider(bundle.state, self._origin_id(request)),
            self._recommendation_settings(solve_limit_seconds),
            recommender,
        ).run_turn(
            RecommendationTurnInput(
                str(request.id),
                self._grounding_utterance(
                    request,
                    required_station_id=required_station_id,
                ),
            )
        )
        return turn, captured.get("result")

    def _find_verified_partial_fallback(
        self,
        request: ChargingRequest,
        bundle: SnapshotBundle,
        *,
        required_station_id: uuid.UUID | None = None,
    ):
        """Find the highest energy verified within a bounded search budget.

        Feasibility is monotonic for the same immutable snapshot: if an energy
        demand is feasible, a lower demand is feasible as well. Four bisection
        rounds provide a bounded best-effort result without giving the LLM any
        authority to invent an achievable SoC.
        """

        requested = Decimal(request.required_energy_kwh)
        minimum = max(
            Decimal("0.500"),
            (
                request.vehicle.battery_capacity_kwh
                / Decimal("100")
                / request.vehicle.charging_efficiency
            ).quantize(Decimal("0.001")),
        )
        low = Decimal("0")
        high = requested
        best = None
        fallback_limit = min(settings.verified_solve_limit_seconds, 2.0)
        for _ in range(4):
            candidate = ((low + high) / Decimal("2")).quantize(Decimal("0.001"))
            if candidate < minimum:
                break
            turn, result = self._run_recommendation(
                request,
                bundle,
                candidate,
                required_station_id=required_station_id,
                solve_limit_seconds=fallback_limit,
            )
            if result is not None and result.offers and turn.reply is not None:
                best = (candidate, turn, result)
                low = candidate
            else:
                high = candidate
        return best

    @staticmethod
    def _expected_final_soc(
        request: ChargingRequest, verified_energy_kwh: Decimal
    ) -> Decimal:
        added_soc = (
            verified_energy_kwh
            * request.vehicle.charging_efficiency
            / request.vehicle.battery_capacity_kwh
            * Decimal("100")
        )
        return min(request.target_soc, request.current_soc + added_soc).quantize(
            Decimal("0.01")
        )

    async def list_offers(self, request_id: uuid.UUID, actor: User) -> list[VerifiedOffer]:
        await self._request_for_actor(request_id, actor)
        result = await self.session.scalars(
            select(VerifiedOffer)
            .where(VerifiedOffer.request_id == request_id)
            .order_by(VerifiedOffer.created_at.desc(), VerifiedOffer.travel_minutes)
        )
        return list(result.all())

    async def explain_offer(self, offer_id: uuid.UUID, actor: User) -> dict[str, Any]:
        offer = await self._offer_for_actor(offer_id, actor)
        request = await self._request_for_actor(offer.request_id, actor)
        alternatives = await self.list_offers(request.id, actor)
        active = [item for item in alternatives if item.status == "verified_feasible"]
        why = [
            "Solver đã tìm được phân bổ công suất đáp ứng các ràng buộc cứng của yêu cầu.",
            "Verifier đã kiểm tra lại phân bổ trước khi phương án được công bố.",
            f"Tuyến đường được xác minh bằng {offer.routing_source}, thời gian di chuyển {offer.travel_minutes} phút.",
        ]
        if request.preferred_station_id == offer.station_id:
            why.append("Trạm này khớp với ưu tiên trạm mà bạn đã cung cấp.")
        if offer.economic_rank == 1:
            why.append("Đây là phương án có chi phí vận hành thấp nhất trong các offer đã xác minh.")
        if active and offer.travel_minutes == min(item.travel_minutes for item in active):
            why.append("Đây là phương án có thời gian di chuyển ngắn nhất trong cùng snapshot.")
        if active and offer.completion_at == min(item.completion_at for item in active):
            why.append("Đây là phương án hoàn thành sớm nhất trong cùng snapshot.")
        reason_labels = {
            "ARRIVAL_NOT_BEFORE_DEADLINE": "Có trạm bị loại vì xe không thể đến trước deadline.",
            "CANDIDATE_PROVEN_INFEASIBLE": "Có trạm bị loại vì solver chứng minh không thể đáp ứng yêu cầu.",
            "EXISTING_OBLIGATIONS_INFEASIBLE": "Có trạm bị loại vì không thể giữ các cam kết sạc hiện hữu.",
            "TIME_LIMIT_UNRESOLVED": "Có trạm chưa kết luận được trong ngân sách thời gian solver.",
            "SOLVER_ERROR": "Có trạm chưa thể đánh giá vì solver gặp lỗi.",
            "INVALID_SOLVER_RESULT": "Có kết quả bị loại vì không vượt qua bước kiểm tra tính hợp lệ.",
            "NO_ELIGIBLE_TARGET_STATION": "Không có trạm đích hợp lệ cho một phần phạm vi đánh giá.",
        }
        why_not_others = [
            reason_labels.get(reason, f"Phương án khác có chẩn đoán kỹ thuật: {reason}.")
            for reason in offer.diagnostic_reasons
        ]
        if not why_not_others:
            why_not_others.append(
                "Các offer còn lại vẫn khả thi nhưng xếp sau theo thời gian đi, hoàn thành hoặc chi phí."
            )
        return {
            "offer_id": offer.id,
            "verdict": "VERIFIED_FEASIBLE" if offer.status == "verified_feasible" else offer.status.upper(),
            "summary": (
                f"{offer.station_name} là một phương án đã được solver và verifier xác minh; "
                "offer chưa phải là đặt chỗ cho tới khi bước chấp nhận được tái kiểm tra và commit."
            ),
            "why_recommended": why,
            "why_not_others": why_not_others,
            "limitations": [
                "Kết quả chỉ đúng với snapshot và dữ liệu tuyến đường được ghi trong evidence.",
                "Trạng thái trạm thay đổi sẽ làm offer cũ cần tái kiểm tra.",
                "LLM chỉ diễn đạt; tính khả thi do M3 solver và verifier quyết định.",
            ],
            "factors": [
                {
                    "code": "TRAVEL_TIME",
                    "label": "Thời gian di chuyển",
                    "value": f"{offer.travel_minutes} phút",
                    "evidence_source": offer.routing_source,
                },
                {
                    "code": "COMPLETION_TIME",
                    "label": "Thời điểm hoàn thành",
                    "value": offer.completion_at.isoformat(),
                    "evidence_source": "verified_m3_allocation",
                },
                {
                    "code": "USER_COST",
                    "label": "Chi phí dự kiến",
                    "value": (
                        f"{offer.user_energy_fee} {offer.currency}"
                        if offer.user_energy_fee is not None
                        else "UNAVAILABLE"
                    ),
                    "evidence_source": "persisted_tariff_snapshot",
                },
                {
                    "code": "VERIFICATION",
                    "label": "Trạng thái xác minh",
                    "value": offer.verification_status or "VERIFIED",
                    "evidence_source": "m3_verifier",
                },
            ],
            "evidence_refs": offer.evidence_refs,
            "source_version": offer.source_version,
            "expires_at": offer.expires_at,
        }

    async def compare_strategies(self, request_id: uuid.UUID, actor: User) -> dict[str, Any]:
        await self._request_for_actor(request_id, actor)
        history = await self.list_offers(request_id, actor)
        if not history:
            raise VerificationUnresolvedError("No verified offers are available for comparison")
        latest_version = history[0].source_version
        offers = [item for item in history if item.source_version == latest_version]
        versions = {item.source_version for item in offers}
        current = all(
            item.status == "verified_feasible" and item.expires_at > utc_now()
            for item in offers
        )
        strategies = (
            (
                "CANONICAL",
                "Xếp hạng cân bằng",
                min(offers, key=lambda item: (item.canonical_rank or 10_000, item.travel_minutes)),
                "Thứ tự chuẩn của M3 trước khi áp dụng góc nhìn kinh tế.",
            ),
            (
                "SHORTEST_TRAVEL",
                "Di chuyển ngắn nhất",
                min(offers, key=lambda item: (item.travel_minutes, item.completion_at)),
                "Giảm thời gian đi tới trạm trong các phương án đã xác minh.",
            ),
            (
                "EARLIEST_COMPLETION",
                "Hoàn thành sớm nhất",
                min(offers, key=lambda item: (item.completion_at, item.travel_minutes)),
                "Ưu tiên thời điểm hoàn tất sạc sớm nhất.",
            ),
            (
                "LOWEST_USER_COST",
                "Chi phí thấp nhất",
                min(
                    offers,
                    key=lambda item: (
                        item.user_energy_fee is None,
                        item.user_energy_fee or Decimal("Infinity"),
                        item.completion_at,
                    ),
                ),
                "Ưu tiên chi phí người dùng thấp nhất; không nới ràng buộc khả thi.",
            ),
        )
        return {
            "request_id": request_id,
            "snapshot_version": latest_version if len(versions) == 1 else "MULTIPLE",
            "same_snapshot": len(versions) == 1,
            "current": current,
            "strategies": [
                {
                    "strategy": code,
                    "label": label,
                    "offer_id": offer.id,
                    "station_id": offer.station_id,
                    "station_name": offer.station_name,
                    "rationale": rationale,
                    "travel_minutes": offer.travel_minutes,
                    "completion_at": offer.completion_at,
                    "user_energy_fee": offer.user_energy_fee,
                    "offer_status": offer.status,
                }
                for code, label, offer, rationale in strategies
            ],
            "limitations": [
                "Đây là so sánh phản thực trên cùng tập offer đã xác minh, không phải bốn lần commit.",
                "Mỗi chiến lược chỉ thay đổi cách chọn trong tập khả thi; không thay đổi ràng buộc cứng.",
                *(
                    []
                    if current
                    else ["Đây là evidence lịch sử; phải chạy recommendation mới trước khi chấp nhận."]
                ),
            ],
        }

    async def accept(
        self,
        offer_id: uuid.UUID,
        actor: User,
        *,
        acceptance_source: VerifiedAcceptanceSource = VerifiedAcceptanceSource.USER_ACCEPTANCE,
        approval_reference: uuid.UUID | None = None,
    ) -> tuple[VerifiedOffer, VerifiedActionProposal, ChargingSchedule]:
        if acceptance_source is VerifiedAcceptanceSource.APPROVED_RESCHEDULE:
            if approval_reference is None:
                raise BusinessRuleError(
                    "Approved reschedule acceptance requires an approval reference"
                )
        elif approval_reference is not None:
            raise BusinessRuleError(
                "An approval reference is only valid for an approved reschedule"
            )
        async with transaction(self.session):
            offer = await self.session.scalar(
                select(VerifiedOffer).where(VerifiedOffer.id == offer_id).with_for_update()
            )
            if offer is None or (actor.role is UserRole.RESIDENT and offer.user_id != actor.id):
                raise ResourceNotFoundError("Verified offer not found")
            existing = await self.session.scalar(
                select(VerifiedActionProposal).where(VerifiedActionProposal.offer_id == offer.id)
            )
            if existing is not None and existing.status == "committed":
                schedule_id = existing.proposal_payload.get("schedule_id")
                schedule = await self.schedules.get_with_slots(uuid.UUID(str(schedule_id))) if schedule_id else None
                if schedule is None:
                    raise InvalidStateError("Committed verified proposal has no schedule")
                return offer, existing, schedule
            if offer.status != "verified_feasible" or offer.expires_at <= utc_now():
                offer.status = "stale"
                raise StaleDecisionError("Verified offer is stale; request a new recommendation")

            request = await self._request_for_actor(offer.request_id, actor, lock=True)
            self._validate_request(request)
            await self._lock_network_state()
            bundle = await self._snapshot(request)
            captured: dict[str, NetworkRecommendationResult] = {}
            capabilities = verified_request_capabilities(request)

            def recommender(snapshot, network_request, top_k):
                result = recommend_initial_network(
                    snapshot,
                    dataclasses.replace(
                        network_request,
                        connector_capabilities=capabilities,
                    ),
                    top_k,
                )
                captured["result"] = result
                return result

            working_state = AgentWorkingState(
                current_goal=f"NETWORK_RECOMMENDATION:{request.id}",
                grounded_constraints=self._grounded_constraints(
                    request,
                    offer.verified_energy_kwh or request.required_energy_kwh,
                ),
                pending_clarification=None,
                latest_referenced_result=EvidenceRef(
                    f"offer:{offer.station_id}",
                    EvidenceKind.VERIFIED_OPTIMIZER,
                    offer.source_version,
                ),
                pending_approval=None,
                trusted_request_id=str(request.id),
                pending_offers=(
                    PendingOffer(
                        OfferIdentity(str(request.id), str(offer.station_id), offer.offer_identity),
                        int(offer.solver_payload["snapshot_minute"]),
                        offer.source_version,
                        EvidenceRef(
                            f"offer:{offer.station_id}",
                            EvidenceKind.VERIFIED_OPTIMIZER,
                            offer.source_version,
                        ),
                    ),
                ),
            )
            agent = ConversationAgent(
                SingleSnapshotStateProvider(bundle.state, self._origin_id(request)),
                self._recommendation_settings(),
                recommender,
            )
            turn_input = ConversationTurnInput(
                str(request.id),
                f"accept {offer.offer_identity}",
                working_state,
            )
            turn = await _run_solver(agent.run_turn, turn_input)
            if turn.kind is not ConversationOutcomeKind.ACTION_PROPOSAL_CREATED or turn.action_proposal is None:
                offer.status = "stale"
                detail = turn.failure_reason or turn.clarification or "Offer is no longer verified"
                raise RevalidationRequiredError(detail)

            schedule = await self._commit_schedule(request, offer, turn.action_proposal, bundle)
            from src.services.charging_session import ChargingSessionService

            await ChargingSessionService(self.session).create_from_schedule(
                schedule.id, actor
            )
            now = utc_now()
            proposal = existing or VerifiedActionProposal(
                user_id=request.user_id,
                request_id=request.id,
                offer_id=offer.id,
                source_version=turn.action_proposal.source_sequence_or_version,
                status="committed",
                non_binding=True,
                proposal_payload={},
            )
            proposal.status = "committed"
            proposal.source_version = turn.action_proposal.source_sequence_or_version
            proposal.non_binding = True
            proposal.approved_at = now
            proposal.committed_at = now
            proposal.proposal_payload = {
                "action_proposal": _json_value(turn.action_proposal),
                "schedule_id": str(schedule.id),
                "approval_source": acceptance_source.value,
                "approval_reference": (
                    str(approval_reference) if approval_reference is not None else None
                ),
            }
            self.session.add(proposal)
            offer.status = "accepted"
            offer.accepted_at = now
            await self.session.execute(
                update(VerifiedOffer)
                .where(
                    VerifiedOffer.request_id == request.id,
                    VerifiedOffer.id != offer.id,
                    VerifiedOffer.status == "verified_feasible",
                )
                .values(status="stale")
            )
            await self.session.flush()
            loaded = await self.schedules.get_with_slots(schedule.id)
            if loaded is None:
                raise InvalidStateError("Verified schedule was not persisted")
            return offer, proposal, loaded

    async def _commit_schedule(self, request, offer, action, bundle) -> ChargingSchedule:
        connector = await self.session.get(ChargerConnector, offer.connector_id)
        charger = await self.session.get(Charger, offer.charger_id)
        if connector is None or charger is None or connector.charger_id != charger.id:
            raise InvalidStateError("Verified equipment identity is no longer valid")
        allocation = action.exact_verified_allocation
        slices = sorted(allocation.charging_slices, key=lambda item: (item.start_minute, item.end_minute))
        if not slices or any(item.charger_id != str(connector.id) for item in slices):
            raise InvalidStateError("Verified allocation does not match the selected connector")
        latest = await self.schedules.get_latest_for_request(request.id)
        if latest is not None and latest.status in {ChargingScheduleStatus.PROPOSED, ChargingScheduleStatus.CONFIRMED}:
            await self.schedules.update_status(latest, ChargingScheduleStatus.SUPERSEDED)
        route = bundle.routes[str(offer.station_id)]
        arrival_due_at = offer.arrival_at
        arrival_buffer_minutes = reservation_arrival_buffer_minutes(
            route.duration_minutes
        )
        schedule = await self.schedules.create(
            {
                "request_id": request.id,
                "charger_id": charger.id,
                "station_id": offer.station_id,
                "connector_id": connector.id,
                "route_distance_km": route.distance_km.quantize(Decimal("0.01")),
                "route_duration_minutes": route.duration_minutes.quantize(Decimal("0.01")),
                "route_source": route.source,
                "version": await self.schedules.get_next_version(request.id),
                "planned_start_time": _from_minute(min(item.start_minute for item in slices)),
                "planned_end_time": _from_minute(max(item.end_minute for item in slices)),
                "arrival_due_at": arrival_due_at,
                "hold_until": arrival_due_at
                + timedelta(minutes=arrival_buffer_minutes),
                "expected_energy_kwh": (
                    offer.verified_energy_kwh or request.required_energy_kwh
                ),
                "expected_final_soc": (
                    offer.expected_final_soc or request.target_soc
                ),
                "expected_cost": offer.user_energy_fee,
                "status": ChargingScheduleStatus.CONFIRMED,
                "optimization_method": VERIFIED_OPTIMIZATION_METHOD,
                "optimization_reason": {
                    "offer_id": str(offer.id),
                    "source_version": action.source_sequence_or_version,
                    "allocation_fingerprint": action.exact_verified_allocation.fingerprint,
                    "routing_source": route.source,
                    "arrival_buffer_minutes": arrival_buffer_minutes,
                    "solver": offer.solver_payload,
                    "economics": offer.economics,
                    "is_partial_fulfillment": offer.is_partial_fulfillment,
                    "requested_target_soc": str(request.target_soc),
                    "expected_final_soc": str(
                        offer.expected_final_soc or request.target_soc
                    ),
                },
                "idempotency_key": f"verified-offer-{offer.id}",
            }
        )
        for index, item in enumerate(slices, start=1):
            minutes = item.end_minute - item.start_minute
            self.session.add(
                ScheduleSlot(
                    schedule_id=schedule.id,
                    start_time=_from_minute(item.start_minute),
                    end_time=_from_minute(item.end_minute),
                    planned_power_kw=Decimal(str(item.allocated_power_kw)).quantize(Decimal("0.01")),
                    planned_energy_kwh=(
                        Decimal(str(item.allocated_power_kw)) * Decimal(minutes) / Decimal(60)
                    ).quantize(Decimal("0.001")),
                    sequence_number=index,
                )
            )
        await self.requests.update_status(request, ChargingRequestStatus.SCHEDULED)
        await self.session.flush()
        return schedule

    async def _request_for_actor(
        self, request_id: uuid.UUID, actor: User, *, lock: bool = False
    ) -> ChargingRequest:
        statement = (
            select(ChargingRequest)
            .where(ChargingRequest.id == request_id)
            .options(selectinload(ChargingRequest.vehicle).selectinload(Vehicle.vehicle_model))
        )
        if lock:
            statement = statement.with_for_update()
        request = await self.session.scalar(statement)
        if request is None or (actor.role is UserRole.RESIDENT and request.user_id != actor.id):
            raise ResourceNotFoundError(
                "Charging request not found",
                detail_code="charging_request_not_found",
            )
        return request

    async def _offer_for_actor(self, offer_id: uuid.UUID, actor: User) -> VerifiedOffer:
        offer = await self.session.get(VerifiedOffer, offer_id)
        if offer is None or (actor.role is UserRole.RESIDENT and offer.user_id != actor.id):
            raise ResourceNotFoundError("Verified offer not found")
        return offer

    @staticmethod
    def _validate_request(request: ChargingRequest) -> None:
        if request.status not in {
            ChargingRequestStatus.PENDING,
            ChargingRequestStatus.WAITING,
            ChargingRequestStatus.SCHEDULED,
        }:
            raise InvalidStateError("Charging request cannot be recommended in its current state")
        if request.departure_time <= utc_now():
            raise BusinessRuleError("Charging deadline must be in the future")
        if request.required_energy_kwh is None:
            raise BusinessRuleError("Charging request has no computed energy demand")
        try:
            verified_request_capabilities(request)
        except ConnectorContractError as exc:
            raise BusinessRuleError(
                str(exc),
                detail_code=exc.reason_code,
            ) from exc

    async def _snapshot(self, request: ChargingRequest) -> SnapshotBundle:
        try:
            return await PostgreSQLVerifiedStateAdapter(self.session).load_for_request(request)
        except VerifiedStateAdapterError as exc:
            raise BusinessRuleError(str(exc), detail_code=exc.detail_code) from exc

    async def _lock_network_state(self) -> None:
        """Serialize verified commits before taking their authoritative snapshot."""
        await self.session.execute(
            select(ChargingStation.id)
            .where(ChargingStation.deleted_at.is_(None))
            .order_by(ChargingStation.id)
            .with_for_update()
        )

    @staticmethod
    def _origin_id(request: ChargingRequest) -> str:
        return f"request-origin-{request.id}"

    def _grounding_proposal(
        self,
        request: ChargingRequest,
        required_energy_kwh: Decimal | None = None,
        *,
        required_station_id: uuid.UUID | None = None,
    ) -> GroundingProposal:
        station_id = required_station_id or request.preferred_station_id
        station = (
            ProposedStationMention(
                str(station_id),
                (
                    ConstraintStrength.HARD.value
                    if required_station_id is not None
                    else ConstraintStrength.PREFERENCE.value
                ),
            )
            if station_id is not None
            else None
        )
        return GroundingProposal(
            IntentKind.NETWORK_RECOMMENDATION.value,
            tuple(
                ProposedConstraint(name, value, ConstraintStrength.HARD.value)
                for name, value in self._demand_values(
                    request, required_energy_kwh
                )
            ),
            station_mention=station,
        )

    def _grounded_constraints(
        self,
        request: ChargingRequest,
        required_energy_kwh: Decimal | None = None,
    ) -> tuple[GroundedConstraint, ...]:
        values = tuple(
            GroundedConstraint(name, value, ConstraintStrength.HARD)
            for name, value in self._demand_values(request, required_energy_kwh)
        )
        if request.preferred_station_id is None:
            return values
        return (
            *values,
            GroundedConstraint(
                "preferred_station_id", str(request.preferred_station_id), ConstraintStrength.PREFERENCE
            ),
        )

    def _demand_values(
        self,
        request: ChargingRequest,
        required_energy_kwh: Decimal | None = None,
    ) -> tuple[tuple[str, Any], ...]:
        capability = verified_request_capabilities(request)[0]
        if request.required_energy_kwh is None:
            raise BusinessRuleError("Request is not supported by the verified engine")
        return (
            ("connector_type", capability.connector_type.value),
            ("energy_deadline_minute", int(request.departure_time.timestamp() // 60)),
            ("max_power_kw", capability.max_power_kw),
            ("origin_id", self._origin_id(request)),
            (
                "required_energy_kwh",
                float(required_energy_kwh or request.required_energy_kwh),
            ),
        )

    @staticmethod
    def _grounding_utterance(
        request: ChargingRequest,
        *,
        required_station_id: uuid.UUID | None = None,
    ) -> str:
        if required_station_id is not None:
            return f"recommend charging; must use station {required_station_id}"
        return (
            f"recommend charging; prefer {request.preferred_station_id}"
            if request.preferred_station_id is not None
            else "recommend charging network"
        )

    @staticmethod
    def _recommendation_settings(
        solve_limit_seconds: float | None = None,
    ) -> RecommendationSettings:
        return RecommendationSettings(
            top_k=settings.verified_top_k,
            per_station_solve_limit_seconds=(
                solve_limit_seconds or settings.verified_solve_limit_seconds
            ),
        )


def _from_minute(value: int) -> datetime:
    return datetime.fromtimestamp(value * 60, tz=UTC)


def _json_value(value: Any) -> Any:
    if dataclasses.is_dataclass(value):
        return {field.name: _json_value(getattr(value, field.name)) for field in dataclasses.fields(value)}
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (datetime, uuid.UUID, Decimal)):
        return str(value)
    if isinstance(value, tuple | list):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    return value

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from src.core.connectors import ConnectorType
from src.db.models.verified_decision import VerifiedOffer
from src.schemas.verified_decision import VerifiedOfferResponse
from src.services.base import BusinessRuleError
from src.services.verified_decision import (
    VerifiedAcceptanceSource,
    VerifiedDecisionService,
)


def _offer(
    *,
    station_name: str = "Station A",
    travel_minutes: int = 12,
    completion_offset: int = 45,
    fee: str = "42000",
    canonical_rank: int = 1,
    economic_rank: int = 1,
) -> SimpleNamespace:
    now = datetime.now(UTC)
    return SimpleNamespace(
        id=uuid.uuid4(),
        request_id=uuid.uuid4(),
        station_id=uuid.uuid4(),
        station_name=station_name,
        status="verified_feasible",
        source_version="minute-10|station-a:2",
        expires_at=now + timedelta(minutes=3),
        travel_minutes=travel_minutes,
        completion_at=now + timedelta(minutes=completion_offset),
        user_energy_fee=Decimal(fee),
        currency="VND",
        canonical_rank=canonical_rank,
        economic_rank=economic_rank,
        routing_source="mapbox_driving",
        verification_status="VERIFIED",
        evidence_refs=["network-result:req", "offer:station-a"],
        diagnostic_reasons=[],
    )


def test_verified_offer_response_exposes_solver_provenance() -> None:
    now = datetime.now(UTC)
    row = VerifiedOffer(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        request_id=uuid.uuid4(),
        station_id=uuid.uuid4(),
        station_name="Station A",
        station_address="Address",
        charger_id=uuid.uuid4(),
        connector_id=uuid.uuid4(),
        charger_code="C-01",
        connector_number=1,
        offer_identity="request:station",
        source_version="minute-10|station-a:2",
        status="verified_feasible",
        routing_source="mapbox_driving",
        route_distance_km=Decimal("3.20"),
        travel_minutes=8,
        arrival_at=now,
        charging_start_at=now,
        completion_at=now + timedelta(minutes=30),
        solver_payload={
            "connector_type": "type_2",
            "connector_max_power_kw": "60",
            "requested_energy_kwh": "60",
            "verified_energy_kwh": "45",
            "requested_target_soc": "100",
            "expected_final_soc": "77.50",
            "is_partial_fulfillment": True,
            "economics": {"canonical_rank": 1, "economic_rank": 2},
            "offer": {
                "optimization_status": "OPTIMAL",
                "verification_status": "VERIFIED",
                "highest_proven_stage": "CANONICAL_SOLUTION",
            },
        },
        evidence_payload={
            "grounded_message": {
                "evidence_refs": [
                    {"evidence_id": "network-result:req"},
                    {"evidence_id": "offer:station-a"},
                ],
                "supporting_evidence": [
                    {
                        "factual_fields": [
                            {"name": "reason_code", "value": "TIME_LIMIT_UNRESOLVED"}
                        ]
                    }
                ],
            }
        },
        expires_at=now + timedelta(minutes=3),
        created_at=now,
    )

    response = VerifiedOfferResponse.model_validate(row)

    assert response.canonical_rank == 1
    assert response.economic_rank == 2
    assert response.optimization_status == "OPTIMAL"
    assert response.verification_status == "VERIFIED"
    assert response.highest_proven_stage == "CANONICAL_SOLUTION"
    assert response.evidence_refs == ["network-result:req", "offer:station-a"]
    assert response.diagnostic_reasons == ["TIME_LIMIT_UNRESOLVED"]
    assert response.requested_energy_kwh == Decimal("60")
    assert response.connector_type is ConnectorType.TYPE_2
    assert response.verified_energy_kwh == Decimal("45")
    assert response.expected_final_soc == Decimal("77.50")
    assert response.is_partial_fulfillment is True


def test_partial_fallback_returns_highest_energy_verified_by_bounded_search() -> None:
    service = VerifiedDecisionService(SimpleNamespace())
    request = SimpleNamespace(
        required_energy_kwh=Decimal("80"),
        current_soc=Decimal("10"),
        target_soc=Decimal("100"),
        # Bộ giải chọn chế độ ưu tiên theo trường này; sạc ngay giữ đúng thứ tự
        # mục tiêu mà phép tìm kiếm có chặn dưới đây vốn dựa vào.
        charge_immediately=True,
        vehicle=SimpleNamespace(
            battery_capacity_kwh=Decimal("60"),
            charging_efficiency=Decimal("0.9"),
        ),
    )

    def run_recommendation(
        request,
        bundle,
        energy,
        required_station_id=None,
        solve_limit_seconds=None,
        priority=None,
    ):
        del request, bundle, required_station_id, solve_limit_seconds, priority
        feasible = energy <= Decimal("30")
        turn = SimpleNamespace(
            reply=SimpleNamespace() if feasible else None,
        )
        result = SimpleNamespace(offers=(SimpleNamespace(),) if feasible else ())
        return turn, result

    service._run_recommendation = run_recommendation

    fallback = service._find_verified_partial_fallback(request, SimpleNamespace())

    assert fallback is not None
    verified_energy, _, _ = fallback
    assert verified_energy == Decimal("30.000")
    assert service._expected_final_soc(request, verified_energy) == Decimal("55.00")


def test_required_station_is_grounded_as_hard_solver_constraint() -> None:
    required_station_id = uuid.uuid4()
    preferred_station_id = uuid.uuid4()
    service = VerifiedDecisionService(SimpleNamespace())
    request = SimpleNamespace(
        id=uuid.uuid4(),
        preferred_station_id=preferred_station_id,
        required_energy_kwh=Decimal("42"),
        departure_time=datetime.now(UTC) + timedelta(hours=2),
        vehicle=SimpleNamespace(
            connector_type=ConnectorType.CCS2,
            max_charging_power_kw=Decimal("150"),
        ),
    )

    proposal = service._grounding_proposal(
        request,
        required_station_id=required_station_id,
    )

    assert proposal.station_mention is not None
    assert proposal.station_mention.station_id == str(required_station_id)
    assert proposal.station_mention.strength == "HARD"
    assert (
        service._grounding_utterance(
            request,
            required_station_id=required_station_id,
        )
        == f"recommend charging; must use station {required_station_id}"
    )


@pytest.mark.asyncio
async def test_approved_reschedule_acceptance_requires_approval_reference() -> None:
    service = VerifiedDecisionService(SimpleNamespace())

    with pytest.raises(BusinessRuleError, match="approval reference"):
        await service.accept(
            uuid.uuid4(),
            SimpleNamespace(),
            acceptance_source=VerifiedAcceptanceSource.APPROVED_RESCHEDULE,
        )


@pytest.mark.asyncio
async def test_user_acceptance_rejects_unrelated_approval_reference() -> None:
    service = VerifiedDecisionService(SimpleNamespace())

    with pytest.raises(BusinessRuleError, match="only valid"):
        await service.accept(
            uuid.uuid4(),
            SimpleNamespace(),
            approval_reference=uuid.uuid4(),
        )


@pytest.mark.asyncio
async def test_accept_commit_keeps_the_exact_reverified_type_2_connector() -> None:
    connector_id = uuid.uuid4()
    charger_id = uuid.uuid4()
    station_id = uuid.uuid4()
    schedule_id = uuid.uuid4()
    captured: dict[str, object] = {}

    class Session:
        def __init__(self) -> None:
            self.added = []

        async def get(self, model, identity):
            del model
            if identity == connector_id:
                return SimpleNamespace(id=connector_id, charger_id=charger_id)
            if identity == charger_id:
                return SimpleNamespace(id=charger_id)
            return None

        def add(self, value) -> None:
            self.added.append(value)

        async def flush(self) -> None:
            return None

    class Schedules:
        async def get_latest_for_request(self, request_id):
            del request_id
            return None

        async def get_next_version(self, request_id):
            del request_id
            return 1

        async def create(self, values):
            captured.update(values)
            return SimpleNamespace(id=schedule_id)

    class Requests:
        async def update_status(self, request, status):
            captured["request_status"] = status

    session = Session()
    service = VerifiedDecisionService(session)  # type: ignore[arg-type]
    service.schedules = Schedules()  # type: ignore[assignment]
    service.requests = Requests()  # type: ignore[assignment]
    now_minute = int(datetime.now(UTC).timestamp() // 60) + 10
    allocation = SimpleNamespace(
        fingerprint="type-2-allocation",
        charging_slices=(
            SimpleNamespace(
                charger_id=str(connector_id),
                start_minute=now_minute,
                end_minute=now_minute + 30,
                allocated_power_kw=11,
            ),
        ),
    )
    offer = SimpleNamespace(
        id=uuid.uuid4(),
        station_id=station_id,
        charger_id=charger_id,
        connector_id=connector_id,
        verified_energy_kwh=Decimal("5.5"),
        expected_final_soc=Decimal("70"),
        user_energy_fee=Decimal("22000"),
        solver_payload={"connector_type": "type_2"},
        economics={},
        is_partial_fulfillment=False,
        arrival_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    request = SimpleNamespace(
        id=uuid.uuid4(),
        target_soc=Decimal("70"),
        required_energy_kwh=Decimal("5.5"),
        vehicle=SimpleNamespace(connector_type=ConnectorType.CCS2),
    )
    action = SimpleNamespace(
        exact_verified_allocation=allocation,
        source_sequence_or_version="fresh-snapshot",
    )
    bundle = SimpleNamespace(
        routes={
            str(station_id): SimpleNamespace(
                distance_km=Decimal("3.21"),
                duration_minutes=Decimal("8.5"),
                source="mapbox_driving",
            )
        }
    )

    await service._commit_schedule(request, offer, action, bundle)

    assert captured["connector_id"] == connector_id
    assert captured["charger_id"] == charger_id
    assert captured["optimization_reason"]["solver"]["connector_type"] == "type_2"  # type: ignore[index]


@pytest.mark.asyncio
async def test_strategy_comparison_uses_one_snapshot_without_relaxing_constraints() -> None:
    request_id = uuid.uuid4()
    fastest = _offer(station_name="Fast", travel_minutes=5, completion_offset=50, fee="50000", canonical_rank=2)
    earliest = _offer(station_name="Early", travel_minutes=15, completion_offset=35, fee="45000", canonical_rank=1)
    cheapest = _offer(station_name="Cheap", travel_minutes=20, completion_offset=55, fee="30000", canonical_rank=3)
    for offer in (fastest, earliest, cheapest):
        offer.request_id = request_id

    service = VerifiedDecisionService(SimpleNamespace())

    async def request_for_actor(*args, **kwargs):
        return SimpleNamespace(id=request_id)

    async def list_offers(*args, **kwargs):
        return [fastest, earliest, cheapest]

    service._request_for_actor = request_for_actor
    service.list_offers = list_offers

    result = await service.compare_strategies(request_id, SimpleNamespace())
    selected = {item["strategy"]: item["station_name"] for item in result["strategies"]}

    assert result["same_snapshot"] is True
    assert result["current"] is True
    assert selected == {
        "CANONICAL": "Early",
        "SHORTEST_TRAVEL": "Fast",
        "EARLIEST_COMPLETION": "Early",
        "LOWEST_USER_COST": "Cheap",
    }


@pytest.mark.asyncio
async def test_offer_explanation_is_evidence_bound_and_non_binding() -> None:
    offer = _offer()
    request = SimpleNamespace(id=offer.request_id, preferred_station_id=offer.station_id)
    service = VerifiedDecisionService(SimpleNamespace())

    async def offer_for_actor(*args, **kwargs):
        return offer

    async def request_for_actor(*args, **kwargs):
        return request

    async def list_offers(*args, **kwargs):
        return [offer]

    service._offer_for_actor = offer_for_actor
    service._request_for_actor = request_for_actor
    service.list_offers = list_offers

    result = await service.explain_offer(offer.id, SimpleNamespace())

    assert result["verdict"] == "VERIFIED_FEASIBLE"
    assert "chưa phải là đặt chỗ" in result["summary"]
    assert any("solver" in reason.lower() for reason in result["why_recommended"])
    assert result["evidence_refs"] == offer.evidence_refs

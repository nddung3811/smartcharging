"""Three canonical in-process E2E MVP flows spanning the completed M1-M4 work."""

from __future__ import annotations

from dataclasses import replace

import pytest

from src.agents.m4.authoritative_state import AgentStateError
from src.agents.m4.contracts import ConstraintStrength
from src.agents.m4.conversation import ConversationOutcomeKind, ConversationTurnInput
from src.agents.m4.grounding import GroundingProposal, IntentKind, ProposedConstraint
from src.agents.m4.notifications import (
    DeliveryOutcomeKind,
    InMemoryNotificationAdapter,
    NotificationChannel,
    NotificationDispatcher,
    NotificationPolicy,
    NotificationRoute,
    ProactiveNotificationService,
)
from src.agents.m4.provider import ScriptedGroundingLLM
from src.agents.m4.recommendation import RecommendationSettings
from src.agents.m4.recommendation_flow import RecommendationOutcomeKind, RecommendationTurnInput
from src.application.e2e import (
    NormalE2EFlow,
    RerouteAcceptanceInput,
    RerouteAcceptanceKind,
    RerouteE2EFlow,
    RerouteTurnInput,
    process_fault_and_notify,
)
from src.application.e2e_comparison import ComparisonPolicy, compare_scenario
from src.application.e2e_state import InMemoryAuthoritativeNetworkState
from src.domain import (
    Charger,
    ChargerStatus,
    ConnectorType,
    EVRequest,
    ScenarioConfig,
    ScenarioKind,
    Station,
    TravelTimeMatrix,
)
from src.network_offers.contracts import NetworkRecommendationResult
from src.network_offers.coordinator import recommend_initial_network
from src.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    RuntimeObservation,
    RuntimePhase,
    RuntimeSession,
    ServiceStatus,
    StationRuntimeState,
)
from src.runtime.orchestration import process_runtime_message
from src.runtime.transitions import ChargerFaulted

_SETTINGS = RecommendationSettings(top_k=1, per_station_solve_limit_seconds=1.0)
_ROLLING = RollingOptimizationConfig(slot_minutes=15, planning_horizon_minutes=120)


def _station(station_id: str, *, status: ChargerStatus = ChargerStatus.AVAILABLE) -> Station:
    return Station(
        station_id,
        80.0,
        [Charger(f"{station_id}-c1", ConnectorType.CCS2, 60.0, status)],
    )


def _runtime_state(
    station_id: str,
    *,
    session: RuntimeSession | None = None,
    current_minute: int = 0,
    sequence: int = 0,
) -> StationRuntimeState:
    return StationRuntimeState(
        current_minute,
        _station(station_id),
        () if session is None else (session,),
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        sequence,
        _ROLLING,
    )


def _owner(*states: StationRuntimeState) -> InMemoryAuthoritativeNetworkState:
    station_ids = tuple(state.station.id for state in states)
    routes = {
        "origin": {station_id: 5 + index * 5 for index, station_id in enumerate(station_ids)},
        **{
            source: {target: 0 if source == target else 5 + index * 2 for index, target in enumerate(station_ids)}
            for source in station_ids
        },
    }
    return InMemoryAuthoritativeNetworkState(states, routes)


def _grounding() -> GroundingProposal:
    hard = ConstraintStrength.HARD.value
    return GroundingProposal(
        IntentKind.NETWORK_RECOMMENDATION.value,
        (
            ProposedConstraint("origin_id", "origin", hard),
            ProposedConstraint("connector_type", ConnectorType.CCS2.value, hard),
            ProposedConstraint("required_energy_kwh", 8.0, hard),
            ProposedConstraint("max_power_kw", 50.0, hard),
            ProposedConstraint("energy_deadline_minute", 90, hard),
        ),
    )


def _normal_flow(owner: InMemoryAuthoritativeNetworkState) -> NormalE2EFlow:
    return NormalE2EFlow.compose(ScriptedGroundingLLM((_grounding(),)), owner, _SETTINGS)


def test_normal_recommendation_acceptance_revalidates_without_runtime_commit() -> None:
    owner = _owner(_runtime_state("station-a"), _runtime_state("station-b"))
    before = owner.station_states
    before_version = owner.latest_network_state("origin").source_sequence_or_version
    owner.station_state("station-a").station.chargers[0].status = ChargerStatus.FAULTED
    owner.station_states[0].station.chargers[0].status = ChargerStatus.FAULTED
    owner.latest_network_state("origin").snapshot.stations[0].station.chargers[0].status = ChargerStatus.FAULTED
    assert owner.station_states == before
    assert owner.latest_network_state("origin").source_sequence_or_version == before_version

    commit_owner = _owner(_runtime_state("station-a"), _runtime_state("station-b"))
    stale_preparation = commit_owner.prepare_runtime_transition("station-a", 1)
    transition = process_runtime_message(
        commit_owner.station_state("station-a"),
        ChargerFaulted(
            1,
            1,
            RuntimeObservation(1, {}),
            "station-a",
            "station-a-c1",
        ),
    )
    fresh_preparation = commit_owner.prepare_runtime_transition("station-a", 1)
    commit_owner.commit_runtime_transition(transition, fresh_preparation)
    committed = commit_owner.station_states
    with pytest.raises(AgentStateError, match="stale"):
        commit_owner.commit_runtime_transition(transition, stale_preparation)
    assert commit_owner.station_states == committed

    flow = _normal_flow(owner)
    recommendation = flow.recommend(RecommendationTurnInput("R-NORMAL", "find a charging station"))
    assert recommendation.kind is RecommendationOutcomeKind.GROUNDED_RECOMMENDATION
    assert recommendation.working_state.pending_offer is not None
    accepted = flow.respond(ConversationTurnInput("R-NORMAL", "accept this offer", recommendation.working_state))
    assert accepted.kind is ConversationOutcomeKind.ACTION_PROPOSAL_CREATED
    assert accepted.action_proposal is not None
    assert owner.read_count == 5
    assert owner.station_states == before
    assert not any(hasattr(accepted.action_proposal, name) for name in ("reserve", "commit", "admit", "execute"))

    stale_owner = _owner(_runtime_state("station-a"), _runtime_state("station-b"))
    stale_flow = _normal_flow(stale_owner)
    first = stale_flow.recommend(RecommendationTurnInput("R-STALE", "find a charging station"))
    selected = first.working_state.pending_offer
    assert selected is not None
    stale_adapter = InMemoryNotificationAdapter()
    stale_notification = ProactiveNotificationService(NotificationPolicy.mvp(), NotificationDispatcher(stale_adapter))
    selected_state = stale_owner.station_state(selected.identity.station_id)
    process_fault_and_notify(
        stale_owner,
        ChargerFaulted(
            1,
            selected_state.last_event_sequence + 1,
            RuntimeObservation(1, {}),
            selected.identity.station_id,
            selected_state.station.chargers[0].id,
        ),
        stale_notification,
        NotificationRoute("driver-R-STALE", NotificationChannel.IN_MEMORY),
        event_id="normal-stale-fault",
        request_id="R-STALE",
    )
    changed = stale_flow.respond(ConversationTurnInput("R-STALE", "accept this offer", first.working_state))
    assert changed.kind is ConversationOutcomeKind.PREVIOUS_OFFER_NOT_VERIFIED
    assert changed.action_proposal is None
    assert changed.recovery_offers
    assert selected.identity not in {offer.identity for offer in changed.recovery_offers}


def test_congestion_comparison_runs_exactly_four_deterministic_same_workload_policies() -> None:
    stations = (_station("station-a"),)
    workload = (
        EVRequest("R-1", "origin", ConnectorType.CHADEMO, 6.0, 50.0, 0, 90, 60),
        EVRequest("R-2", "origin", ConnectorType.CCS2, 20.0, 60.0, 0, 25, 60),
        EVRequest("R-3", "origin", ConnectorType.CCS2, 6.0, 50.0, 0, 90, 0),
    )
    config = ScenarioConfig(
        ScenarioKind.UNEVEN_DEMAND,
        42,
        stations,
        TravelTimeMatrix({"origin": {"station-a": 5}}),
        workload,
    )
    first = compare_scenario(
        config,
        k=1,
        acceptance_probability=0.5,
        recommendation_settings=_SETTINGS,
        rolling_config=_ROLLING,
    )
    repeated = compare_scenario(
        config,
        k=1,
        acceptance_probability=0.5,
        recommendation_settings=_SETTINGS,
        rolling_config=_ROLLING,
    )
    assert first == repeated
    assert tuple(item.policy for item in first.results) == tuple(ComparisonPolicy)
    assert {item.evidence.denominator for item in first.results} == {len(workload)}
    assert {item.evidence.request_ids for item in first.results} == {tuple(item.id for item in workload)}
    decisions = (("R-1", False), ("R-2", True), ("R-3", True))
    assert {item.evidence.acceptance_by_request for item in first.results} == {decisions}
    assert all(item.metrics.hard_constraint_violations == 0 for item in first.results)
    max_wait = {item.id: item.max_wait_minutes for item in workload}
    assert all(
        wait is None or wait <= max_wait[request_id]
        for result in first.results
        for request_id, wait in result.wait_minutes_by_request
    )
    binding_request = EVRequest("R-WAIT", "origin", ConnectorType.CCS2, 6.0, 50.0, 0, 90, 0)
    binding_config = ScenarioConfig(
        ScenarioKind.UNEVEN_DEMAND,
        7,
        stations,
        TravelTimeMatrix({"origin": {"station-a": 5}}),
        (binding_request,),
    )

    def delayed_recommender(snapshot, request, k):
        result = recommend_initial_network(snapshot, request, k)
        offer = result.offers[0]
        assignment = offer.candidate_assignment
        assert (
            assignment is not None and offer.charging_start_minute is not None and offer.completion_minute is not None
        )
        shift = 10
        delayed_assignment = replace(
            assignment,
            occupancy_start_minute=assignment.occupancy_start_minute + shift,
        )
        delayed_slices = tuple(
            replace(item, start_minute=item.start_minute + shift, end_minute=item.end_minute + shift)
            for item in offer.candidate_charging_slices
        )
        delayed = replace(
            offer,
            candidate_assignment=delayed_assignment,
            candidate_charging_slices=delayed_slices,
            charging_start_minute=offer.charging_start_minute + shift,
            completion_minute=offer.completion_minute + shift,
        )
        return NetworkRecommendationResult((delayed,), result.diagnostics, result.result_reason)

    binding = compare_scenario(
        binding_config,
        k=1,
        acceptance_probability=1.0,
        recommendation_settings=_SETTINGS,
        rolling_config=_ROLLING,
        recommender=delayed_recommender,
    )
    assert all(
        wait is None or wait <= binding_request.max_wait_minutes
        for result in binding.results
        for _request_id, wait in result.wait_minutes_by_request
    )
    optimized_binding = binding.results[-1]
    assert dict(optimized_binding.request_statuses)["R-WAIT"] == "MAX_WAIT_EXCEEDED"
    assert dict(optimized_binding.wait_minutes_by_request)["R-WAIT"] is None


def test_fault_notification_and_reroute_acceptance_end_in_nonbinding_action_proposal() -> None:
    session = RuntimeSession(
        "R-FAULT",
        "station-a",
        ConnectorType.CCS2,
        0,
        90,
        None,
        8.0,
        50.0,
        RuntimePhase.CONNECTED_CHARGING,
        ServiceStatus.PROTECTED,
        "station-a-c1",
    )
    owner = _owner(
        _runtime_state("station-a", session=session),
        _runtime_state("station-b"),
        _runtime_state("station-c"),
    )
    adapter = InMemoryNotificationAdapter()
    service = ProactiveNotificationService(NotificationPolicy.mvp(), NotificationDispatcher(adapter))

    other_session = RuntimeSession(
        "R-OTHER",
        "station-b",
        ConnectorType.CCS2,
        0,
        90,
        None,
        5.0,
        50.0,
        RuntimePhase.CONNECTED_CHARGING,
        ServiceStatus.PROTECTED,
        "station-b-c1",
    )
    blocked_owner = _owner(
        _runtime_state("station-a", session=session),
        _runtime_state("station-b", session=other_session),
    )
    blocked_before = blocked_owner.station_states
    blocked_adapter = InMemoryNotificationAdapter()
    blocked_service = ProactiveNotificationService(NotificationPolicy.mvp(), NotificationDispatcher(blocked_adapter))
    with pytest.raises(AgentStateError, match="active station time"):
        process_fault_and_notify(
            blocked_owner,
            ChargerFaulted(
                1,
                1,
                RuntimeObservation(1, {"R-FAULT": 8.0}),
                "station-a",
                "station-a-c1",
            ),
            blocked_service,
            NotificationRoute("driver-R-FAULT", NotificationChannel.IN_MEMORY),
            event_id="blocked-fault",
            request_id="R-FAULT",
        )
    assert blocked_owner.station_states == blocked_before
    assert {item.current_minute for item in blocked_owner.station_states} == {0}
    assert blocked_adapter.delivered == []

    fault = process_fault_and_notify(
        owner,
        ChargerFaulted(
            1,
            1,
            RuntimeObservation(1, {"R-FAULT": 8.0}),
            "station-a",
            "station-a-c1",
        ),
        service,
        NotificationRoute("driver-R-FAULT", NotificationChannel.IN_MEMORY),
        event_id="fault-1",
        request_id="R-FAULT",
    )
    disrupted = owner.station_state("station-a").sessions[0]
    assert fault.transition.applied
    assert disrupted.phase is RuntimePhase.BLOCKED_BY_FAULT
    assert disrupted.service_status is ServiceStatus.DISRUPTED
    assert fault.delivery.kind is DeliveryOutcomeKind.DELIVERED
    duplicate = service.handle(fault.event, NotificationRoute("driver-R-FAULT", NotificationChannel.IN_MEMORY))
    assert duplicate.kind is DeliveryOutcomeKind.DUPLICATE_SUPPRESSED
    assert len(adapter.delivered) == 1

    before_reroute = owner.station_states
    reroute = RerouteE2EFlow(owner, _SETTINGS)
    offers = reroute.recommend(RerouteTurnInput("R-FAULT", "station-a"))
    pending = offers.working_state.pending_offer
    assert pending is not None and pending.identity.station_id != "station-a"
    accepted = reroute.accept(RerouteAcceptanceInput("R-FAULT", pending.identity), offers)
    assert accepted.kind is RerouteAcceptanceKind.ACTION_PROPOSAL_CREATED
    assert accepted.action_proposal is not None
    assert accepted.action_proposal.offer_identity.station_id == pending.identity.station_id
    assert owner.read_count == 2
    assert owner.station_states == before_reroute
    forbidden = ("depart", "release", "reserve", "commit", "admit", "relocate", "move")
    assert not any(hasattr(accepted.action_proposal, name) for name in forbidden)

    stale_offers = reroute.recommend(RerouteTurnInput("R-FAULT", "station-a"))
    stale_pending = stale_offers.working_state.pending_offer
    assert stale_pending is not None
    target = owner.station_state(stale_pending.identity.station_id)
    process_fault_and_notify(
        owner,
        ChargerFaulted(
            target.current_minute,
            target.last_event_sequence + 1,
            RuntimeObservation(target.current_minute, {}),
            target.station.id,
            target.station.chargers[0].id,
        ),
        service,
        NotificationRoute("driver-R-FAULT", NotificationChannel.IN_MEMORY),
        event_id="reroute-target-fault",
        request_id="R-FAULT",
    )
    changed = reroute.accept(RerouteAcceptanceInput("R-FAULT", stale_pending.identity), stale_offers)
    assert changed.kind is RerouteAcceptanceKind.PREVIOUS_OFFER_NOT_VERIFIED
    assert changed.action_proposal is None
    assert changed.recovery_offers

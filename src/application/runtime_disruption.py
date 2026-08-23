"""Post-commit runtime disruption orchestration for Product-facing workflows."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from src.agents.m4.notifications import (
    NotificationChannel,
    NotificationDeliveryResult,
    NotificationRoute,
    ProactiveNotificationService,
)
from src.agents.m4.recommendation import RecommendationSettings
from src.application.e2e import (
    RerouteE2EFlow,
    RerouteOfferSet,
    RerouteRecommender,
    RerouteTurnInput,
    network_result_to_operations_event,
    runtime_transition_to_operations_event,
)
from src.application.e2e_state import InMemoryAuthoritativeNetworkState
from src.data_pipeline.telemetry.ingestion import (
    ReconciliationResult,
    TelemetryIngestionOutcome,
)
from src.network_offers.coordinator import recommend_disrupted_session_reroute
from src.runtime.models import RuntimePhase
from src.runtime.transitions import ChargerFaulted, ChargerRecovered, RuntimeObserved, RuntimeTransitionResult


class RuntimeWorkflowStatus(StrEnum):
    NOT_TRIGGERED = "NOT_TRIGGERED"
    FAULT_HANDLED = "FAULT_HANDLED"
    RECOVERY_HANDLED = "RECOVERY_HANDLED"
    REROUTE_FAILED = "REROUTE_FAILED"


@dataclass(frozen=True, slots=True)
class RerouteWorkflowResult:
    request_id: str
    offers: RerouteOfferSet | None
    notification: NotificationDeliveryResult | None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class RuntimeDisruptionResult:
    correlation_id: str
    status: RuntimeWorkflowStatus
    transition: RuntimeTransitionResult | None
    impacted_request_ids: tuple[str, ...] = ()
    runtime_notification: NotificationDeliveryResult | None = None
    reroutes: tuple[RerouteWorkflowResult, ...] = ()
    source: str = "RUNTIME"


class RuntimeDisruptionBridge:
    """React only to committed runtime truth, never to raw telemetry payloads."""

    def __init__(
        self,
        owner: InMemoryAuthoritativeNetworkState,
        notification_service: ProactiveNotificationService,
        settings: RecommendationSettings | None = None,
        reroute_recommender: RerouteRecommender = recommend_disrupted_session_reroute,
    ) -> None:
        self._owner = owner
        self._notification_service = notification_service
        self._settings = settings or RecommendationSettings(3, 5.0)
        self._reroute_recommender = reroute_recommender
        self._handled_correlation_ids: set[str] = set()

    def handle_telemetry(self, outcome: TelemetryIngestionOutcome) -> RuntimeDisruptionResult:
        if (
            outcome.result is not ReconciliationResult.APPLIED
            or outcome.transition is None
            or outcome.runtime_message is None
        ):
            return RuntimeDisruptionResult(outcome.event_id, RuntimeWorkflowStatus.NOT_TRIGGERED, None, source="TELEMETRY_REPLAY")
        return self.handle_committed(
            outcome.transition,
            outcome.runtime_message,
            correlation_id=outcome.event_id,
            source="TELEMETRY_REPLAY",
        )

    def handle_committed(
        self,
        transition: RuntimeTransitionResult,
        message: RuntimeObserved,
        *,
        correlation_id: str,
        source: str,
        runtime_notification: NotificationDeliveryResult | None = None,
    ) -> RuntimeDisruptionResult:
        if not transition.applied:
            return RuntimeDisruptionResult(correlation_id, RuntimeWorkflowStatus.NOT_TRIGGERED, transition, source=source)
        if correlation_id in self._handled_correlation_ids:
            return RuntimeDisruptionResult(correlation_id, RuntimeWorkflowStatus.NOT_TRIGGERED, transition, source=source)
        if not isinstance(message, ChargerFaulted | ChargerRecovered):
            return RuntimeDisruptionResult(correlation_id, RuntimeWorkflowStatus.NOT_TRIGGERED, transition, source=source)

        self._handled_correlation_ids.add(correlation_id)
        impacted = tuple(
            session.request_id
            for session in transition.state.sessions
            if isinstance(message, ChargerFaulted)
            and not isinstance(message, ChargerRecovered)
            and session.charger_id == message.charger_id
            and session.phase is RuntimePhase.BLOCKED_BY_FAULT
        )
        request_id = impacted[0] if impacted else transition.requalification_request_id
        runtime_delivery = runtime_notification or self._notify_runtime(
            transition,
            correlation_id,
            request_id,
        )
        if isinstance(message, ChargerRecovered):
            return RuntimeDisruptionResult(
                correlation_id,
                RuntimeWorkflowStatus.RECOVERY_HANDLED,
                transition,
                runtime_notification=runtime_delivery,
                source=source,
            )

        reroutes = tuple(self._reroute(request, transition.state.station.id, correlation_id) for request in impacted)
        status = (
            RuntimeWorkflowStatus.REROUTE_FAILED
            if any(item.error is not None for item in reroutes)
            else RuntimeWorkflowStatus.FAULT_HANDLED
        )
        return RuntimeDisruptionResult(
            correlation_id,
            status,
            transition,
            impacted,
            runtime_delivery,
            reroutes,
            source,
        )

    def _notify_runtime(
        self,
        transition: RuntimeTransitionResult,
        correlation_id: str,
        request_id: str | None,
    ) -> NotificationDeliveryResult:
        event = runtime_transition_to_operations_event(
            transition,
            event_id=f"runtime:{correlation_id}",
            request_id=request_id,
        )
        recipient = f"driver-{request_id}" if request_id else "operator-network"
        return self._notification_service.handle(event, NotificationRoute(recipient, NotificationChannel.IN_MEMORY))

    def _reroute(self, request_id: str, source_station_id: str, correlation_id: str) -> RerouteWorkflowResult:
        try:
            offers = RerouteE2EFlow(self._owner, self._settings, self._reroute_recommender).recommend(
                RerouteTurnInput(request_id, source_station_id)
            )
            event = network_result_to_operations_event(
                offers,
                event_id=f"reroute:{correlation_id}:{request_id}",
            )
            delivery = self._notification_service.handle(
                event,
                NotificationRoute(f"driver-{request_id}", NotificationChannel.IN_MEMORY),
            )
            return RerouteWorkflowResult(request_id, offers, delivery)
        except Exception as error:
            return RerouteWorkflowResult(request_id, None, None, str(error) or error.__class__.__name__)

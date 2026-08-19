from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass
from typing import Any

from src.agents.m4.authoritative_state import AuthoritativeNetworkState
from src.agents.m4.contracts import AgentWorkingState
from src.agents.m4.conversation import ConversationAgent, ConversationTurnInput
from src.agents.m4.grounding import GroundingProposal, ProposedConstraint, ProposedStationMention
from src.agents.m4.provider import GroundingProvider, GroundingRequest
from src.agents.m4.providers.openai_grounding import OpenAIGroundingProvider
from src.agents.m4.recommendation import NetworkRecommender, RecommendationSettings
from src.agents.m4.recommendation_flow import RecommendationAgent, RecommendationTurnInput
from src.agents.m4.reply_notes import ReplyNote
from src.domain.charging import Charger, ChargerStatus, ConnectorType, Station
from src.network_offers.contracts import (
    InitialNetworkRequest,
    NetworkPolicy,
    NetworkRecommendationResult,
    NetworkSnapshotInput,
    OfferProofStage,
    OfferSolverMetadata,
    OfferStatus,
    RerouteNetworkRequest,
    StationDiagnostic,
    StationOffer,
    StationTravelTime,
)
from src.network_offers.coordinator import recommend_disrupted_session_reroute, recommend_initial_network
from src.optimization.contracts import ChargingSlice, OptimizationStatus, SessionAssignment, VerificationStatus
from src.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    RuntimePhase,
    RuntimeSession,
    ServiceStatus,
    StationRuntimeState,
)


class DeterministicGroundingProvider(GroundingProvider):
    """Small provider-independent parser used for demos and tests."""

    def propose_grounding(self, request: GroundingRequest) -> GroundingProposal:
        text = request.utterance.lower()
        energy_match = re.search(r"(\d+(?:\.\d+)?)\s*kwh", text)
        deadline_match = re.search(r"(?:before|by|deadline|trước)\s*(\d{1,2})(?::(\d{2}))?", text)
        if deadline_match:
            hour = int(deadline_match.group(1))
            minute = int(deadline_match.group(2) or 0)
            deadline = hour * 60 + minute
        else:
            deadline = 18 * 60
        connector = "CHADEMO" if "chademo" in text else "CCS2"
        station_id = None
        for letter in ("a", "b", "c"):
            if re.search(rf"station\s*{letter}\b|trạm\s*{letter}\b", text):
                station_id = f"station-{letter}"
                break
        strength = "HARD" if re.search(r"\bonly\b|\bonly\s+station|chỉ", text) else "PREFERENCE"
        constraints = (
            ProposedConstraint("origin_id", "origin-campus", "HARD"),
            ProposedConstraint("connector_type", connector, "HARD"),
            ProposedConstraint("required_energy_kwh", float(energy_match.group(1)) if energy_match else 20.0, "HARD"),
            ProposedConstraint("max_power_kw", 60.0, "HARD"),
            ProposedConstraint("energy_deadline_minute", deadline, "HARD"),
        )
        mention = ProposedStationMention(station_id, strength) if station_id else None
        return GroundingProposal(
            "NETWORK_RECOMMENDATION",
            constraints,
            mention,
            (),
            ReplyNote.EVIDENCE_ONLY.value,
            (),
        )


@dataclass
class ProductRequest:
    request_id: str
    utterance: str
    working_state: AgentWorkingState | None = None
    status: str = "REQUESTED"
    accepted_station_id: str | None = None
    proposal: Any | None = None
    last_reply: str | None = None
    last_offers: tuple[dict[str, Any], ...] = ()


class DemoStateProvider:
    def __init__(self, service: ProductDemoService) -> None:
        self.service = service

    def latest_network_state(self, origin_id: str) -> AuthoritativeNetworkState:
        if origin_id != "origin-campus":
            raise ValueError("unknown origin")
        return self.service.authoritative_state()


class ProductDemoService:
    def __init__(self, recommender: NetworkRecommender = recommend_initial_network) -> None:
        self._recommender = recommender
        self.reset()

    def reset(self) -> None:
        self.mode = "normal"
        self.requests: dict[str, ProductRequest] = {}
        self.events: list[dict[str, Any]] = [
            {
                "id": "evt-100",
                "minute": 614,
                "source": "RUNTIME",
                "type": "REQUEST_SUBMITTED",
                "request_id": "RQ-1042",
                "message": "Charging request submitted.",
            },
        ]
        self.notifications: list[dict[str, Any]] = []

    def _stations(self) -> tuple[StationRuntimeState, ...]:
        faulted = self.mode == "fault"
        stations = (
            ("station-a", "Station A", 12, 60.0, False),
            ("station-b", "Station B", 5, 120.0, False),
            ("station-c", "Station C", 8, 120.0, faulted),
        )
        result: list[StationRuntimeState] = []
        for station_id, label, travel, cap, is_fault in stations:
            charger_id = "C-02" if station_id == "station-c" else f"{station_id[-1].upper()}-01"
            chargers = [
                Charger(
                    charger_id,
                    ConnectorType.CCS2,
                    60.0,
                    ChargerStatus.FAULTED if is_fault else ChargerStatus.AVAILABLE,
                )
            ]
            station = Station(station_id, cap, chargers)
            sessions: tuple[RuntimeSession, ...] = ()
            if is_fault:
                sessions = (
                    RuntimeSession(
                        "RQ-1042",
                        station_id,
                        ConnectorType.CCS2,
                        614,
                        1110,
                        1140,
                        18.0,
                        50.0,
                        RuntimePhase.BLOCKED_BY_FAULT,
                        ServiceStatus.DISRUPTED,
                        chargers[0].id,
                    ),
                )
            state = StationRuntimeState(
                614,
                station,
                sessions,
                ReferencePlan.empty(),
                PlanSource.NONE,
                GuaranteeStatus.NONE,
                (),
                3 if is_fault else 1,
                RollingOptimizationConfig(15, 600),
            )
            state.validate()
            result.append(state)
        return tuple(result)

    def authoritative_state(self) -> AuthoritativeNetworkState:
        return AuthoritativeNetworkState(
            NetworkSnapshotInput(614, self._stations()),
            tuple(StationTravelTime(s[0], s[1]) for s in (("station-a", 12), ("station-b", 5), ("station-c", 8))),
        )

    def _agent(self) -> RecommendationAgent:
        provider: GroundingProvider = DeterministicGroundingProvider()
        if os.getenv("P036_LLM_MODE", "deterministic").lower() == "live":
            provider = OpenAIGroundingProvider.from_langchain(
                os.getenv("OPENAI_API_KEY", ""), os.getenv("P036_LLM_MODEL", "gpt-4o-mini")
            )
        state_provider = DemoStateProvider(self)
        return RecommendationAgent(provider, state_provider, RecommendationSettings(3, 5.0), self._product_recommender)

    def _product_recommender(
        self, snapshot: NetworkSnapshotInput, request: InitialNetworkRequest, k: int
    ) -> NetworkRecommendationResult:
        if self.mode != "fault" or self._recommender is not recommend_initial_network:
            return self._recommender(snapshot, request, k)
        reroute = RerouteNetworkRequest(
            request.request_id,
            "station-c",
            None,
            None,
            NetworkPolicy.EARLIEST_COMPLETION,
            request.travel_times,
            request.per_station_solve_limit_seconds,
        )
        return recommend_disrupted_session_reroute(snapshot, reroute, k)

    def _deterministic_recommender(
        self, snapshot: NetworkSnapshotInput, request: InitialNetworkRequest, k: int
    ) -> NetworkRecommendationResult:
        """Canonical typed fixture boundary for repeatable offline product demos."""
        travel = {item.station_id: item.travel_minutes for item in request.travel_times}
        allowed = set(request.allowed_station_ids or tuple(state.station.id for state in snapshot.stations))
        offers: list[StationOffer] = []
        diagnostics: list[StationDiagnostic] = []
        for state in snapshot.stations:
            station_id = state.station.id
            if station_id not in allowed:
                continue
            charger = next(
                (
                    item
                    for item in state.station.chargers
                    if item.connector_type is request.connector_type and item.status is ChargerStatus.AVAILABLE
                ),
                None,
            )
            if charger is None:
                continue
            arrival = snapshot.current_minute + travel[station_id]
            duration = max(
                5, math.ceil(request.required_energy_kwh / min(request.max_power_kw, charger.max_power_kw) * 60 / 5) * 5
            )
            completion = arrival + duration
            assignment = SessionAssignment(request.request_id, station_id, charger.id, arrival)
            slices = (
                ChargingSlice(
                    request.request_id,
                    station_id,
                    charger.id,
                    arrival,
                    completion,
                    min(request.max_power_kw, charger.max_power_kw),
                ),
            )
            metadata = OfferSolverMetadata(
                "deterministic_product_fixture",
                OfferProofStage.CANONICAL_SOLUTION,
                1,
                request.per_station_solve_limit_seconds,
            )
            offer = StationOffer(
                station_id,
                OfferStatus.VERIFIED_FEASIBLE,
                None,
                travel[station_id],
                arrival,
                assignment,
                slices,
                charger.id,
                arrival,
                completion,
                OptimizationStatus.OPTIMAL,
                VerificationStatus.PASS,
                OfferProofStage.CANONICAL_SOLUTION,
                metadata,
            )
            offers.append(offer)
            diagnostics.append(
                StationDiagnostic(
                    station_id,
                    OfferStatus.VERIFIED_FEASIBLE,
                    None,
                    OptimizationStatus.OPTIMAL,
                    VerificationStatus.PASS,
                    OfferProofStage.CANONICAL_SOLUTION,
                )
            )
        offers.sort(
            key=lambda item: (
                0 if item.station_id == request.preferred_station_id else 1,
                item.completion_minute or 10**9,
                item.travel_minutes,
                item.station_id,
            )
        )
        return NetworkRecommendationResult(tuple(offers[:k]), tuple(diagnostics), None)

    def recommend(self, request_id: str, utterance: str) -> dict[str, Any]:
        existing = self.requests.get(request_id)
        lowered = utterance.lower()
        if existing is not None and ("why" in lowered or "tại sao" in lowered):
            return {
                "request": self.request_payload(existing),
                "offers": list(existing.last_offers),
                "reply": existing.last_reply,
                "clarification": None,
                "verdict": "VERIFIED_FEASIBLE" if existing.last_offers else "UNRESOLVED",
            }
        if existing is not None and any(
            marker in lowered for marker in ("accept", "choose", "chọn", "chấp nhận", "ok")
        ):
            return self.accept(request_id, utterance)
        result = self._agent().run_turn(RecommendationTurnInput(request_id, utterance))
        item = self.requests.setdefault(request_id, ProductRequest(request_id, utterance))
        item.working_state = result.working_state
        item.utterance = utterance
        item.status = (
            "OPTIONS_AVAILABLE"
            if result.reply
            else ("CLARIFICATION_REQUIRED" if result.clarification else "SAFE_FAILURE")
        )
        offers = self._offers_from_state(result.working_state)
        item.last_offers = tuple(offers)
        item.last_reply = result.reply.rendered_text if result.reply else None
        self.events.append(
            {
                "id": f"evt-{len(self.events) + 100}",
                "minute": 614,
                "source": "VERIFIER",
                "type": "VERIFIED_OPTIONS",
                "request_id": request_id,
                "message": result.reply.grounded_message.rendered_message
                if result.reply
                else (result.clarification.question if result.clarification else result.failure_reason),
            }
        )
        return self._recommendation_payload(item, result, offers)

    def accept(self, request_id: str, utterance: str = "Accept this option") -> dict[str, Any]:
        item = self.requests.get(request_id)
        if item is None or item.working_state is None:
            raise ValueError("no pending offer")
        result = ConversationAgent(
            DemoStateProvider(self), RecommendationSettings(3, 5.0), self._product_recommender
        ).run_turn(ConversationTurnInput(request_id, utterance, item.working_state))
        if result.action_proposal is not None:
            item.proposal = result.action_proposal
            item.accepted_station_id = result.action_proposal.offer_identity.station_id
            item.status = "ACTION_PROPOSAL_READY"
            self.events.extend(
                [
                    {
                        "id": f"evt-{len(self.events) + 100}",
                        "minute": 615,
                        "source": "WORKFLOW",
                        "type": "EXPLICIT_ACCEPTANCE",
                        "request_id": request_id,
                        "message": "Driver explicitly accepted the exact verified option.",
                    },
                    {
                        "id": f"evt-{len(self.events) + 101}",
                        "minute": 615,
                        "source": "VERIFIER",
                        "type": "LATEST_STATE_REVALIDATED",
                        "request_id": request_id,
                        "message": "Fresh verification passed against the latest authoritative state.",
                    },
                ]
            )
        else:
            item.status = "RECOVERY_REQUIRED" if result.recovery_offers else result.kind.value
            if result.recovery_offers:
                item.working_state = result.working_state
                item.last_offers = tuple(self._offers_from_state(result.working_state))
        return {"request": self.request_payload(item), "outcome": self._conversation_payload(result)}

    def inject_fault(self) -> dict[str, Any]:
        self.mode = "fault"
        self.notifications = [
            {
                "id": "note-1",
                "severity": "action-required",
                "requires_user_action": True,
                "type": "CHARGER_FAULT",
                "message": "Station C C-02 faulted; RQ-1042 is disrupted. Fresh acceptance is required for any alternative.",
            }
        ]
        self.events.extend(
            [
                {
                    "id": "evt-fault",
                    "minute": 623,
                    "source": "RUNTIME",
                    "type": "CHARGER_FAULTED",
                    "request_id": "RQ-1042",
                    "station_id": "station-c",
                    "message": "Station C C-02 entered BLOCKED_BY_FAULT.",
                },
                {
                    "id": "evt-disrupted",
                    "minute": 623,
                    "source": "WORKFLOW",
                    "type": "DISRUPTED",
                    "request_id": "RQ-1042",
                    "station_id": "station-c",
                    "message": "Charging workflow is disrupted; no vehicle movement was performed.",
                },
            ]
        )
        for item in self.requests.values():
            if item.working_state is None:
                continue
            recovery = ConversationAgent(
                DemoStateProvider(self), RecommendationSettings(3, 5.0), self._product_recommender
            ).run_turn(ConversationTurnInput(item.request_id, "Accept station-c", item.working_state))
            if recovery.recovery_offers:
                item.working_state = recovery.working_state
                item.status = "RECOVERY_REQUIRED"
                item.proposal = None
                item.last_offers = tuple(self._offers_from_state(recovery.working_state))
        return self.snapshot()

    def snapshot(self) -> dict[str, Any]:
        stations = []
        for state in self._stations():
            chargers = []
            for charger in state.station.chargers:
                chargers.append(
                    {
                        "id": charger.id,
                        "connector": charger.connector_type.value,
                        "status": charger.status.value,
                        "power_kw": charger.max_power_kw,
                    }
                )
            stations.append(
                {
                    "id": state.station.id,
                    "name": state.station.id.replace("station-", "Station ").title(),
                    "health": "FAULT" if any(c["status"] == "FAULTED" for c in chargers) else "HEALTHY",
                    "current_minute": state.current_minute,
                    "chargers": chargers,
                    "sessions": [
                        {
                            "request_id": s.request_id,
                            "phase": s.phase.value,
                            "service_status": s.service_status.value,
                            "charger_id": s.charger_id,
                            "remaining_energy_kwh": s.remaining_energy_kwh,
                        }
                        for s in state.sessions
                    ],
                }
            )
        active = next(iter(self.requests.values()), None)
        return {
            "mode": self.mode,
            "stations": stations,
            "requests": [self.request_payload(r) for r in self.requests.values()],
            "events": list(reversed(self.events)),
            "notifications": list(self.notifications),
            "request": self.request_payload(active) if active else None,
            "offers": list(active.last_offers) if active else [],
            "provenance": "PURE_SYNTHETIC demo fixture",
        }

    def request_payload(self, item: ProductRequest) -> dict[str, Any]:
        return {
            "request_id": item.request_id,
            "utterance": item.utterance,
            "status": item.status,
            "accepted_station_id": item.accepted_station_id,
            "proposal": self._proposal_payload(item.proposal),
        }

    def _proposal_payload(self, proposal: Any | None) -> dict[str, Any] | None:
        if proposal is None:
            return None
        return {
            "proposal_id": proposal.proposal_id,
            "request_id": proposal.request_id,
            "station_id": proposal.offer_identity.station_id,
            "offer_id": proposal.offer_identity.offer_id,
            "snapshot_minute": proposal.snapshot_minute,
            "validated_at_minute": proposal.validated_at_minute,
            "expires_at_minute": proposal.expires_at_minute,
            "source_version": proposal.source_sequence_or_version,
            "non_binding": True,
        }

    def _offers_from_state(self, working_state: AgentWorkingState) -> list[dict[str, Any]]:
        values = {item.name: item.value for item in working_state.grounded_constraints}
        state = self.authoritative_state()
        allowed = values.get("allowed_station_ids")
        preferred = values.get("preferred_station_id")
        request = InitialNetworkRequest(
            working_state.trusted_request_id or "unknown",
            state.current_minute,
            str(values["origin_id"]),
            ConnectorType(str(values["connector_type"])),
            _numeric_value(values["required_energy_kwh"]),
            _numeric_value(values["max_power_kw"]),
            _minute_value(values["energy_deadline_minute"]),
            allowed if isinstance(allowed, tuple) else None,
            preferred if isinstance(preferred, str) else None,
            NetworkPolicy.PREFERRED_STATION if preferred else NetworkPolicy.EARLIEST_COMPLETION,
            state.travel_times,
            5.0,
        )
        result = self._product_recommender(state.snapshot, request, 3)
        return [
            {
                "offer_id": f"{offer.station_id}:{state.source_sequence_or_version}",
                "station_id": offer.station_id,
                "status": offer.status.value,
                "travel_minutes": offer.travel_minutes,
                "arrival_minute": offer.arrival_minute,
                "charger_id": offer.planned_charger_id,
                "charging_start_minute": offer.charging_start_minute,
                "completion_minute": offer.completion_minute,
                "reason": offer.reason_code.value if offer.reason_code else None,
                "source_version": state.source_sequence_or_version,
            }
            for offer in result.offers
        ]

    def _recommendation_payload(
        self, item: ProductRequest, result: Any, offers: list[dict[str, Any]]
    ) -> dict[str, Any]:
        return {
            "request": self.request_payload(item),
            "offers": offers,
            "reply": result.reply.grounded_message.rendered_message if result.reply else None,
            "clarification": result.clarification.question if result.clarification else None,
            "verdict": result.reply.verdict.value if result.reply else None,
        }

    def _conversation_payload(self, result: Any) -> dict[str, Any]:
        return {
            "kind": result.kind.value,
            "reply": result.reply.rendered_text if result.reply else None,
            "verdict": result.reply.verdict.value if result.reply else None,
            "recovery_offers": [
                {"station_id": offer.identity.station_id, "offer_id": offer.identity.offer_id}
                for offer in result.recovery_offers
            ],
            "proposal": self._proposal_payload(result.action_proposal),
        }


def _numeric_value(value: str | int | float | tuple[str, ...]) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("expected numeric grounded constraint")
    return float(value)


def _minute_value(value: str | int | float | tuple[str, ...]) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("expected integer minute grounded constraint")
    return value

from __future__ import annotations

import math
import os
import re
import unicodedata
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from src.agents.m4.authoritative_state import AuthoritativeNetworkState
from src.agents.m4.contracts import AgentWorkingState
from src.agents.m4.conversation import ConversationTurnInput
from src.agents.m4.grounding import GroundingProposal, ProposedConstraint, ProposedStationMention
from src.agents.m4.notifications import (
    InMemoryNotificationAdapter,
    NotificationChannel,
    NotificationDeliveryResult,
    NotificationDispatcher,
    NotificationPolicy,
    NotificationRoute,
    ProactiveNotificationService,
)
from src.agents.m4.provider import GroundingProvider, GroundingRequest
from src.agents.m4.providers.openai_grounding import OpenAIGroundingProvider
from src.agents.m4.recommendation import NetworkRecommender, RecommendationSettings
from src.agents.m4.recommendation_flow import RecommendationAgent, RecommendationTurnInput
from src.agents.m4.reply_notes import ReplyNote
from src.application.e2e import (
    NormalE2EFlow,
    RerouteAcceptanceInput,
    RerouteE2EFlow,
    RerouteRecommender,
    process_fault_and_notify,
)
from src.application.e2e_comparison import compare_scenario
from src.application.e2e_state import InMemoryAuthoritativeNetworkState, RuntimeTransitionPreparation
from src.application.runtime_disruption import (
    RerouteWorkflowResult,
    RuntimeDisruptionBridge,
    RuntimeDisruptionResult,
    RuntimeWorkflowStatus,
)
from src.data_pipeline.consumer_scenarios import build_profile_scenario
from src.data_pipeline.geocoding import (
    GeocodedLocation,
    GeocodingError,
    GeocodingProvider,
    NominatimGeocodingProvider,
)
from src.data_pipeline.routing import OSRMTableRoutingProvider, RoadRoute, RoadRoutingProvider, RoutingError
from src.data_pipeline.station_registry import (
    DEFAULT_MVP_STATION_REGISTRY_PATH,
    RegistryStation,
    load_registry,
    spatial_preselect,
)
from src.data_pipeline.tariff_profiles import TariffProvider
from src.data_pipeline.telemetry import ReconciliationResult, TelemetryRuntimeIngestor, replay_jsonl_events
from src.data_pipeline.vehicle_catalog import VehicleCatalog
from src.domain import EVRequest, ScenarioConfig, ScenarioKind, TravelTimeMatrix
from src.domain.charging import Charger, ChargerStatus, ConnectorType, Station
from src.economics import evaluate_operating_cost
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
from src.product.runtime_charging_demo import RuntimeChargingDemo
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
from src.runtime.transitions import ChargerFaulted, RuntimeTransitionResult

DEFAULT_DEVELOPMENT_OSRM_URL = "https://router.project-osrm.org"


def _format_procurement_cost(cost: Decimal) -> str:
    """Format Decimal economic evidence at the Product presentation boundary."""
    return format(cost.quantize(Decimal("0.001")), ".3f")


class ProductChargingError(ValueError):
    """A charging action cannot be applied to current authoritative Product state."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _deadline_minute_from_conversation(text: str) -> int | None:
    """Parse common Vietnamese/English clock phrases without deciding feasibility."""
    midnight = re.search(r"(?:trước|before|by)\s*12\s*(?:giờ)?\s*(?:đêm|khuya|midnight)", text)
    if midnight:
        return 24 * 60
    match = re.search(
        r"(?:before|by|deadline|trước)\s*(\d{1,2})(?:(?::|\s*giờ\s*)(\d{1,2}))?",
        text,
    )
    if match is None:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    tail = text[match.end() : match.end() + 16]
    if ("pm" in tail or "tối" in tail or "chiều" in tail) and hour < 12:
        hour += 12
    if ("am" in tail or "sáng" in tail) and hour == 12:
        hour = 0
    if hour > 24 or minute > 59 or (hour == 24 and minute):
        return None
    return hour * 60 + minute


def _clarification_message_vi(fields: tuple[str, ...]) -> str:
    labels = {
        "required_energy_kwh": "mẫu xe và mức pin hiện tại/mục tiêu, hoặc số kWh cần sạc",
        "energy_deadline_minute": "ngày giờ cần sạc xong",
        "max_power_kw": "mẫu xe để xác định công suất sạc phù hợp",
        "connector_type": "mẫu xe để xác định chuẩn đầu sạc",
        "origin_id": "vị trí hiện tại hoặc địa chỉ xuất phát",
        "station_constraint_strength": "trạm đó là bắt buộc hay chỉ được ưu tiên",
    }
    details = [labels.get(field, "thông tin còn thiếu") for field in fields]
    unique = list(dict.fromkeys(details))
    return "Mình đã ghi nhớ các thông tin trước. Bạn cho mình biết thêm: " + "; ".join(unique) + "."


class DeterministicGroundingProvider(GroundingProvider):
    """Small provider-independent parser used for demos and tests."""

    def propose_grounding(self, request: GroundingRequest) -> GroundingProposal:
        text = request.utterance.lower()
        energy_match = re.search(r"(\d+(?:[.,]\d+)?)\s*kwh", text)
        power_matches = re.findall(r"(\d+(?:[.,]\d+)?)\s*kw\b", text)
        deadline = _deadline_minute_from_conversation(text)
        connector = "CHADEMO" if "chademo" in text else "CCS2"
        known_constraints = [
            ProposedConstraint("origin_id", "origin-campus", "HARD"),
            ProposedConstraint("connector_type", connector, "HARD"),
            ProposedConstraint(
                "max_power_kw",
                float(power_matches[-1].replace(",", ".")) if power_matches else 60.0,
                "HARD",
            ),
        ]
        if energy_match is not None:
            known_constraints.append(
                ProposedConstraint("required_energy_kwh", float(energy_match.group(1).replace(",", ".")), "HARD")
            )
        if deadline is not None:
            known_constraints.append(ProposedConstraint("energy_deadline_minute", deadline, "HARD"))
        if energy_match is None or deadline is None:
            missing = tuple(
                field
                for field, present in (
                    ("required_energy_kwh", energy_match is not None),
                    ("energy_deadline_minute", deadline is not None),
                )
                if not present
            )
            return GroundingProposal(
                "NETWORK_RECOMMENDATION",
                tuple(known_constraints),
                None,
                missing,
                ReplyNote.EVIDENCE_ONLY.value,
                (),
            )
        station_id = None
        for letter in ("a", "b", "c"):
            if re.search(rf"station\s*{letter}\b|trạm\s*{letter}\b", text):
                station_id = f"station-{letter}"
                break
        strength = "HARD" if re.search(r"\bonly\b|\bonly\s+station|chỉ", text) else "PREFERENCE"
        constraints = tuple(known_constraints)
        mention = ProposedStationMention(station_id, strength) if station_id else None
        return GroundingProposal(
            "NETWORK_RECOMMENDATION",
            constraints,
            mention,
            (),
            ReplyNote.EVIDENCE_ONLY.value,
            (),
        )


@dataclass(frozen=True)
class LocationGroundingProvider(GroundingProvider):
    connector_type: ConnectorType
    required_energy_kwh: float
    max_power_kw: float
    energy_deadline_minute: int

    def propose_grounding(self, request: GroundingRequest) -> GroundingProposal:
        del request
        return GroundingProposal(
            "NETWORK_RECOMMENDATION",
            (
                ProposedConstraint("origin_id", "driver-location", "HARD"),
                ProposedConstraint("connector_type", self.connector_type.value, "HARD"),
                ProposedConstraint("required_energy_kwh", self.required_energy_kwh, "HARD"),
                ProposedConstraint("max_power_kw", self.max_power_kw, "HARD"),
                ProposedConstraint("energy_deadline_minute", self.energy_deadline_minute, "HARD"),
            ),
            None,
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
    reroute_offers: Any | None = None
    agent_evidence: tuple[str, ...] = ()
    agent_summary: str | None = None
    canonical_request: EVRequest | None = None
    admitted_charger_id: str | None = None
    current_fault_id: str | None = None
    runtime_evidence: tuple[str, ...] = ()
    conversation_history: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class LocationRecommendationContext:
    origin_id: str
    owner: InMemoryAuthoritativeNetworkState
    travel_times: tuple[StationTravelTime, ...]
    source_version: str
    candidates: tuple[tuple[RegistryStation, RoadRoute], ...]
    reroute_routes: tuple[RoadRoute, ...] = ()


class DemoStateProvider:
    def __init__(self, service: ProductDemoService) -> None:
        self.service = service

    def latest_network_state(self, origin_id: str) -> AuthoritativeNetworkState:
        if origin_id != "origin-campus":
            raise ValueError("unknown origin")
        return self.service.authoritative_state()


class ProductDemoService:
    def __init__(
        self,
        recommender: NetworkRecommender = recommend_initial_network,
        *,
        data_profile: str | None = None,
        data_seed: int = 1,
        runtime_mode: str | None = None,
        clock_mode: str | None = None,
        now_provider: Any | None = None,
        station_registry_path: str | None = None,
        routing_provider: RoadRoutingProvider | None = None,
        geocoding_provider: GeocodingProvider | None = None,
        vehicle_catalog: VehicleCatalog | None = None,
        tariff_provider: TariffProvider | None = None,
        reroute_recommender: RerouteRecommender = recommend_disrupted_session_reroute,
    ) -> None:
        self._recommender = recommender
        self._reroute_recommender = reroute_recommender
        self.data_profile = data_profile or os.getenv("P036_PRODUCT_DATA_PROFILE", "legacy")
        self.data_seed = data_seed
        self.runtime_mode = runtime_mode or os.getenv("P036_RUNTIME_MODE", "simulation")
        self.clock_mode = clock_mode or os.getenv("P036_CLOCK_MODE", "simulation")
        self._timezone = ZoneInfo("Asia/Ho_Chi_Minh")
        self._now_provider = now_provider or (lambda: datetime.now(self._timezone))
        self._clock_anchor_date = self._now().date()
        registry_path = station_registry_path or os.getenv("P036_STATION_REGISTRY_PATH") or DEFAULT_MVP_STATION_REGISTRY_PATH
        self._station_registry = load_registry(Path(registry_path))
        routing_url = os.getenv("P036_OSRM_BASE_URL")
        app_env = os.getenv("APP_ENV", "development").strip().lower()
        if not routing_url and app_env in {"development", "test"}:
            routing_url = DEFAULT_DEVELOPMENT_OSRM_URL
        self._routing_provider = routing_provider or (OSRMTableRoutingProvider.from_environment(routing_url) if routing_url else None)
        geocoding_url = os.getenv("P036_GEOCODER_BASE_URL")
        if not geocoding_url and app_env in {"development", "test"}:
            geocoding_url = "https://nominatim.openstreetmap.org"
        self._geocoding_provider = geocoding_provider or (
            NominatimGeocodingProvider(geocoding_url) if geocoding_url else None
        )
        self._geocoding_cache: dict[str, GeocodedLocation] = {}
        self._vehicle_catalog = vehicle_catalog or VehicleCatalog()
        self._tariff_provider = tariff_provider or TariffProvider()
        if self.runtime_mode not in {"simulation", "telemetry_replay"}:
            raise ValueError("Product demo supports simulation or telemetry_replay runtime mode")
        if self.clock_mode not in {"simulation", "realtime"}:
            raise ValueError("Product demo supports simulation or realtime clock mode")
        self._profile_scenario = None
        self.reset()

    def reset(self) -> None:
        current_minute = self._current_minute()
        self.mode = "normal"
        self.requests: dict[str, ProductRequest] = {}
        self._charging_demos: dict[str, RuntimeChargingDemo] = {}
        self._location_contexts: dict[str, LocationRecommendationContext] = {}
        self.events: list[dict[str, Any]] = [
            {
                "id": "evt-100",
                "minute": current_minute,
                "source": "RUNTIME",
                "type": "REQUEST_SUBMITTED",
                "request_id": "RQ-1042",
                "message": "Charging request submitted.",
            },
        ]
        self.notifications: list[dict[str, Any]] = []
        self._owner = self._build_owner()
        self._notification_service = ProactiveNotificationService(
            NotificationPolicy.mvp(), NotificationDispatcher(InMemoryNotificationAdapter())
        )
        self._bind_runtime_integrations()

    def _now(self) -> datetime:
        value = self._now_provider()
        if value.tzinfo is None:
            return value.replace(tzinfo=self._timezone)
        return value.astimezone(self._timezone)

    def _current_minute(self) -> int:
        if self.clock_mode == "simulation":
            return 614
        now = self._now()
        return (now.date() - self._clock_anchor_date).days * 1440 + now.hour * 60 + now.minute

    def _refresh_idle_realtime_clock(self) -> None:
        if self.clock_mode != "realtime" or not hasattr(self, "_owner"):
            return
        target = self._current_minute()
        states = self._owner.station_states
        if any(state.sessions or state.reference_plan.assignments or state.reference_plan.charging_slices for state in states):
            return
        if any(state.current_minute > target for state in states):
            return
        self._owner._states = {state.station.id: replace(state, current_minute=target) for state in states}

    def _resolve_deadline_minute(
        self, energy_deadline_minute: int | None, energy_deadline_at: datetime | None
    ) -> int:
        current_minute = self._current_minute()
        if energy_deadline_at is not None:
            deadline = energy_deadline_at
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=self._timezone)
            else:
                deadline = deadline.astimezone(self._timezone)
            day_offset = (deadline.date() - self._clock_anchor_date).days
            resolved = day_offset * 1440 + deadline.hour * 60 + deadline.minute
        elif energy_deadline_minute is not None:
            resolved = energy_deadline_minute
        else:
            raise ValueError("energy deadline is required")
        if resolved <= current_minute:
            raise ValueError("energy deadline must be later than the current time")
        return resolved

    def search_station_locations(self, query: str, limit: int = 8) -> dict[str, Any]:
        def fold(value: str) -> str:
            return unicodedata.normalize("NFKD", value.replace("đ", "d").replace("Đ", "D")).encode(
                "ascii", "ignore"
            ).decode().casefold()

        normalized = fold(query).strip()
        if not normalized:
            return {"query": query, "locations": []}
        tokens = normalized.split()
        matches: list[tuple[int, dict[str, Any]]] = []
        for station in self._station_registry:
            searchable = " ".join(
                value for value in (station.name, station.address, station.commune_name, station.province_code) if value
            )
            folded = fold(searchable)
            words = set(re.findall(r"[a-z0-9]+", folded))
            if all(token in words for token in tokens):
                item = {
                    "station_id": station.station_id,
                    "name": station.name,
                    "address": station.address,
                    "latitude": station.latitude,
                    "longitude": station.longitude,
                }
                matches.append((0 if normalized in folded else 1, item))
        matches.sort(key=lambda item: (item[0], item[1]["name"], item[1]["station_id"]))
        if matches:
            return {"query": query, "locations": [item for _, item in matches[:limit]], "source": "STATION_REGISTRY"}
        if self._geocoding_provider is None:
            return {"query": query, "locations": [], "source": "UNAVAILABLE"}
        try:
            location = self._geocoding_cache.get(normalized)
            if location is None:
                location = self._geocoding_provider.geocode(query)
                self._geocoding_cache[normalized] = location
        except GeocodingError as error:
            source = "GEOCODER_UNAVAILABLE" if "unavailable" in str(error) else "GEOCODER_NOT_FOUND"
            return {"query": query, "locations": [], "source": source}
        return {
            "query": query,
            "source": location.source,
            "locations": [
                {
                    "station_id": f"geocoded:{normalized}",
                    "name": "Vị trí đã tìm thấy",
                    "address": location.label,
                    "latitude": location.latitude,
                    "longitude": location.longitude,
                    "kind": "DRIVER_LOCATION",
                }
            ],
        }

    def _bind_runtime_integrations(self) -> None:
        self._telemetry_ingestor = TelemetryRuntimeIngestor(self._owner)
        self._runtime_disruption_bridge = RuntimeDisruptionBridge(
            self._owner,
            self._notification_service,
            RecommendationSettings(3, 5.0),
            self._reroute_recommender,
        )

    def _build_owner(self) -> InMemoryAuthoritativeNetworkState:
        if self.data_profile != "legacy":
            return self._build_profile_owner()
        states = self._stations()
        station_ids = tuple(state.station.id for state in states)
        travel = {
            "origin-campus": {"station-a": 12, "station-b": 5, "station-c": 8},
            **{source: {target: 0 if source == target else 5 for target in station_ids} for source in station_ids},
        }
        return InMemoryAuthoritativeNetworkState(states, travel)

    def _build_profile_owner(self) -> InMemoryAuthoritativeNetworkState:
        generated = build_profile_scenario(self.data_profile, self.data_seed)
        self._profile_scenario = generated
        station_aliases = {
            station.id: f"station-{chr(ord('a') + index)}" for index, station in enumerate(generated.config.stations)
        }
        charger_aliases = {
            station.id: ("C-02" if index == 2 else f"{chr(ord('A') + index)}-01")
            for index, station in enumerate(generated.config.stations)
        }
        current_minute = self._current_minute()
        states = []
        for station in generated.config.stations:
            station_id = station_aliases[station.id]
            charger = station.chargers[0]
            mapped_station = Station(
                station_id,
                station.site_power_cap_kw,
                [
                    Charger(
                        charger_aliases[station.id],
                        charger.connector_type,
                        charger.max_power_kw,
                        ChargerStatus.AVAILABLE,
                    )
                ],
            )
            states.append(
                StationRuntimeState(
                    current_minute,
                    mapped_station,
                    (),
                    ReferencePlan.empty(),
                    PlanSource.NONE,
                    GuaranteeStatus.NONE,
                    (),
                    1,
                    RollingOptimizationConfig(15, 600),
                )
            )
        travel: dict[str, dict[str, int]] = {}
        source_rows = generated.config.travel_time_matrix.minutes_by_origin
        for origin_id, station_minutes in source_rows.items():
            mapped_origin = "origin-campus" if origin_id == "origin-001" else station_aliases.get(origin_id, origin_id)
            travel[mapped_origin] = {
                station_aliases[station_id]: minutes
                for station_id, minutes in station_minutes.items()
                if station_id in station_aliases
            }
        return InMemoryAuthoritativeNetworkState(tuple(states), travel)

    def _stations(self) -> tuple[StationRuntimeState, ...]:
        stations = (
            ("station-a", 60.0),
            ("station-b", 120.0),
            ("station-c", 120.0),
        )
        result: list[StationRuntimeState] = []
        for station_id, cap in stations:
            charger_id = "C-02" if station_id == "station-c" else f"{station_id[-1].upper()}-01"
            chargers = [Charger(charger_id, ConnectorType.CCS2, 60.0, ChargerStatus.AVAILABLE)]
            station = Station(station_id, cap, chargers)
            state = StationRuntimeState(
                self._current_minute(),
                station,
                (),
                ReferencePlan.empty(),
                PlanSource.NONE,
                GuaranteeStatus.NONE,
                (),
                1,
                RollingOptimizationConfig(15, 600),
            )
            state.validate()
            result.append(state)
        return tuple(result)

    def authoritative_state(self) -> AuthoritativeNetworkState:
        self._refresh_idle_realtime_clock()
        return self._owner.latest_network_state("origin-campus")

    def list_vehicles(self) -> dict[str, object]:
        return {
            "schema_version": self._vehicle_catalog.schema_version,
            "dataset_version": self._vehicle_catalog.dataset_version,
            "vehicles": [vehicle.to_public_dict() for vehicle in self._vehicle_catalog.list()],
        }

    def get_vehicle(self, vehicle_id: str) -> dict[str, object]:
        return self._vehicle_catalog.get(vehicle_id).to_public_dict()

    def derive_vehicle_request(
        self,
        vehicle_id: str,
        current_soc_percent: float,
        target_soc_percent: float,
        charging_mode: str = "DC",
    ) -> dict[str, object]:
        derived = self._vehicle_catalog.derive_request(
            vehicle_id, current_soc_percent, target_soc_percent, charging_mode
        )
        return {"canonical_request_input": derived.to_dict()}

    def replay_telemetry(self, path: str = "data/demo/telemetry/ocpp_like_replay.jsonl") -> list[dict[str, str | None]]:
        """Apply a recorded offline trace only; this method never opens a socket."""
        if self.runtime_mode != "telemetry_replay":
            raise ValueError("telemetry replay requires P036_RUNTIME_MODE=telemetry_replay")
        events = replay_jsonl_events(path, snapshot_id="project-authored-telemetry-replay-phase6")
        outcomes = []
        for event in events:
            outcome = self._telemetry_ingestor.ingest(event)
            outcomes.append(outcome)
            workflow = self._runtime_disruption_bridge.handle_telemetry(outcome)
            if outcome.result is ReconciliationResult.APPLIED:
                self.events.append(
                    {
                        "id": f"telemetry-{outcome.event_id[:12]}",
                        "minute": max(state.current_minute for state in self._owner.station_states),
                        "source": "TELEMETRY_REPLAY",
                        "type": outcome.result.value,
                        "message": outcome.reason or "Canonical telemetry event reconciled.",
                    }
                )
            self._apply_runtime_disruption(workflow)
            if outcome.result is ReconciliationResult.APPLIED:
                self._invalidate_outdated_request_artifacts()
        return [{"event_id": item.event_id, "result": item.result.value, "reason": item.reason} for item in outcomes]

    def _apply_runtime_disruption(self, workflow: RuntimeDisruptionResult) -> None:
        if workflow.status is RuntimeWorkflowStatus.NOT_TRIGGERED or workflow.transition is None:
            return
        transition = workflow.transition
        station_id = transition.state.station.id
        minute = transition.state.current_minute
        manual = workflow.source == "SIMULATION"
        event_prefix = (
            "evt"
            if manual
            else (
                f"telemetry-{workflow.correlation_id[:12]}"
                if workflow.source == "TELEMETRY_REPLAY"
                else f"api-{workflow.correlation_id[:12]}"
            )
        )
        is_recovery = workflow.status is RuntimeWorkflowStatus.RECOVERY_HANDLED
        event_type = "CHARGER_RECOVERED" if is_recovery else "CHARGER_FAULTED"
        runtime_event_id = "evt-fault" if manual and not is_recovery else f"{event_prefix}-runtime"
        self.events.append(
            {
                "id": runtime_event_id,
                "minute": minute,
                "source": "RUNTIME",
                "type": event_type,
                "request_id": workflow.impacted_request_ids[0] if workflow.impacted_request_ids else None,
                "station_id": station_id,
                "canonical_event_id": workflow.correlation_id,
                "message": "Committed runtime recovery applied." if is_recovery else "Committed charger fault applied.",
            }
        )
        self._append_product_notification(
            workflow.runtime_notification,
            "CHARGER_RECOVERY" if is_recovery else "CHARGER_FAULT",
            workflow,
            workflow.impacted_request_ids[0] if workflow.impacted_request_ids else None,
        )
        if is_recovery:
            return
        self.mode = "fault"
        for request_id in workflow.impacted_request_ids:
            item = self.requests.get(request_id)
            if item is not None:
                item.current_fault_id = workflow.correlation_id
                if workflow.correlation_id not in item.runtime_evidence:
                    item.runtime_evidence = (*item.runtime_evidence, workflow.correlation_id)
            disrupted_id = "evt-disrupted" if manual else f"{event_prefix}-disrupted-{request_id}"
            self.events.append(
                {
                    "id": disrupted_id,
                    "minute": minute,
                    "source": "WORKFLOW",
                    "type": "DISRUPTED",
                    "request_id": request_id,
                    "station_id": station_id,
                    "canonical_event_id": workflow.correlation_id,
                    "message": "Charging workflow is disrupted; no vehicle movement was performed.",
                }
            )
        for reroute in workflow.reroutes:
            self._apply_reroute_workflow(reroute, workflow, minute, event_prefix)

    def _apply_reroute_workflow(
        self,
        reroute: RerouteWorkflowResult,
        workflow: RuntimeDisruptionResult,
        minute: int,
        prefix: str,
    ) -> None:
        item = self.requests.get(reroute.request_id)
        if item is not None:
            if reroute.offers is None:
                if item.working_state is not None:
                    self._sync_workflow_artifacts(
                        item,
                        replace(
                            item.working_state,
                            pending_offers=(),
                            latest_action_proposal=None,
                        ),
                    )
                else:
                    item.proposal = None
                    item.accepted_station_id = None
                item.reroute_offers = None
                item.last_offers = ()
                item.last_reply = None
                item.status = "NO_VERIFIED_ALTERNATIVE"
            else:
                offers = reroute.offers
                self._sync_workflow_artifacts(item, offers.working_state)
                item.reroute_offers = offers if offers.working_state.pending_offers else None
                item.last_offers = tuple(
                    self._enrich_location_offers(
                        item.request_id,
                        self._offers_from_result(offers.result, offers.state),
                    )
                )
                item.last_reply = None
                item.status = "RECOVERY_REQUIRED" if offers.working_state.pending_offers else "NO_VERIFIED_ALTERNATIVE"
        notification_type = (
            "VERIFIED_ALTERNATIVE" if reroute.offers and reroute.offers.working_state.pending_offers else "NO_VERIFIED_ALTERNATIVE"
        )
        self._append_product_notification(reroute.notification, notification_type, workflow, reroute.request_id)
        if reroute.error is not None:
            self.events.append(
                {
                    "id": f"{prefix}-reroute-failed-{reroute.request_id}",
                    "minute": minute,
                    "source": "WORKFLOW",
                    "type": "REROUTE_FAILED",
                    "request_id": reroute.request_id,
                    "message": reroute.error,
                }
            )
            return
        if reroute.offers is None or not reroute.offers.working_state.pending_offers:
            self.events.append(
                {
                    "id": f"{prefix}-no-alternative-{reroute.request_id}",
                    "minute": minute,
                    "source": "VERIFIER",
                    "type": "NO_VERIFIED_ALTERNATIVE",
                    "request_id": reroute.request_id,
                    "message": "The reroute evaluation produced no verified alternative.",
                }
            )
            return
        station_id = reroute.offers.working_state.pending_offers[0].identity.station_id
        verified_id = "evt-verified-alternative" if workflow.source == "SIMULATION" else f"{prefix}-verified-{reroute.request_id}"
        acceptance_id = "evt-fresh-acceptance" if workflow.source == "SIMULATION" else f"{prefix}-accept-{reroute.request_id}"
        self.events.extend(
            [
                {
                    "id": verified_id,
                    "minute": minute,
                    "source": "VERIFIER",
                    "type": "VERIFIED_ALTERNATIVE",
                    "request_id": reroute.request_id,
                    "station_id": station_id,
                    "message": "A new verified alternative is available.",
                },
                {
                    "id": acceptance_id,
                    "minute": minute,
                    "source": "WORKFLOW",
                    "type": "FRESH_ACCEPTANCE_REQUIRED",
                    "request_id": reroute.request_id,
                    "message": "Fresh driver acceptance is required before revalidation.",
                },
            ]
        )

    def _append_product_notification(
        self,
        delivery: NotificationDeliveryResult | None,
        notification_type: str,
        workflow: RuntimeDisruptionResult,
        request_id: str | None,
    ) -> None:
        notification = delivery.notification if delivery is not None else None
        if notification is None:
            return
        notification_id = notification.event_id
        if any(item["id"] == notification_id for item in self.notifications):
            return
        self.notifications.append(
            {
                "id": notification_id,
                "severity": notification.severity.value,
                "requires_user_action": notification.requires_user_action,
                "type": notification_type,
                "request_id": request_id,
                "source": workflow.source,
                "canonical_event_id": workflow.correlation_id,
                "runtime_transition_version": notification.source_sequence_or_version,
                "message": notification.message.rendered_message,
            }
        )

    def _agent(self) -> RecommendationAgent:
        provider: GroundingProvider = DeterministicGroundingProvider()
        if os.getenv("P036_LLM_MODE", "deterministic").lower() == "live":
            provider = OpenAIGroundingProvider.from_langchain(
                os.getenv("OPENAI_API_KEY", ""), os.getenv("P036_LLM_MODEL", "gpt-4o-mini")
            )
        state_provider = DemoStateProvider(self)
        return RecommendationAgent(provider, state_provider, RecommendationSettings(3, 5.0), self._product_recommender)

    def _normal_flow(
        self,
        recommender: NetworkRecommender | None = None,
        owner: InMemoryAuthoritativeNetworkState | None = None,
        provider: GroundingProvider | None = None,
        settings: RecommendationSettings | None = None,
    ) -> NormalE2EFlow:
        grounding_provider = provider or DeterministicGroundingProvider()
        if provider is None and os.getenv("P036_LLM_MODE", "deterministic").lower() == "live":
            grounding_provider = OpenAIGroundingProvider.from_langchain(
                os.getenv("OPENAI_API_KEY", ""), os.getenv("P036_LLM_MODEL", "gpt-4o-mini")
            )
        return NormalE2EFlow.compose(
            grounding_provider,
            owner or self._owner,
            settings or RecommendationSettings(3, 5.0),
            recommender or self._recommender,
        )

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

    def _conversation_transcript(
        self, existing: ProductRequest | None, utterance: str
    ) -> tuple[tuple[tuple[str, str], ...], str]:
        continuing = existing is not None and existing.status in {"CLARIFICATION_REQUIRED", "SAFE_FAILURE"}
        history = existing.conversation_history if continuing else ()
        history = (*history, ("driver", utterance.strip()))[-10:]
        transcript = "\n".join(
            f"{'TÀI XẾ' if role == 'driver' else 'TRỢ LÝ'}: {text}" for role, text in history
        )
        return history, self._append_catalog_vehicle_facts(transcript)

    def _append_catalog_vehicle_facts(self, transcript: str) -> str:
        """Resolve vehicle/SOC mentions against catalog truth before M4 grounding."""
        folded = unicodedata.normalize("NFKD", transcript).encode("ascii", "ignore").decode().casefold()
        compact = re.sub(r"[^a-z0-9]", "", folded)
        matches = []
        for vehicle in self._vehicle_catalog.list():
            model = re.sub(r"[^a-z0-9]", "", vehicle.model.casefold())
            variant = re.sub(r"[^a-z0-9]", "", vehicle.variant.casefold())
            if model in compact and (not variant or variant in compact):
                matches.append(vehicle)
        percentages = [float(value.replace(",", ".")) for value in re.findall(r"(\d+(?:[.,]\d+)?)\s*%", transcript)]
        if len(matches) != 1 or len(percentages) < 2:
            return transcript
        current_soc, target_soc = percentages[-2:]
        try:
            derived = self._vehicle_catalog.derive_request(
                matches[0].vehicle_id, current_soc, target_soc, "DC"
            )
        except ValueError:
            return transcript
        return (
            transcript
            + "\nDỮ LIỆU ĐÃ ĐỐI CHIẾU TỪ DANH MỤC XE: "
            + f"{derived.required_energy_kwh:.3f} kWh, {derived.max_charge_power_kw:.1f} kW, "
            + f"{derived.connector_type.value}."
        )

    @staticmethod
    def _address_query(utterance: str) -> str | None:
        matches = re.findall(
            r"(?:vị\s*trí(?:\s+của\s+tôi)?(?:\s+đang\s+đứng)?\s*(?:là|ở)|"
            r"địa\s*chỉ(?:\s+của\s+tôi)?\s*(?:là|ở)?|tôi\s+đang(?:\s+đứng)?\s+ở)\s+([^.!?\n]+)",
            utterance,
            flags=re.IGNORECASE,
        )
        return matches[-1].strip(" ,") if matches else None

    @staticmethod
    def _typed_conversation_facts(text: str) -> tuple[float, float, ConnectorType, int] | None:
        energy = re.findall(r"(\d+(?:[.,]\d+)?)\s*kwh\b", text, flags=re.IGNORECASE)
        power = re.findall(r"(\d+(?:[.,]\d+)?)\s*kw\b", text, flags=re.IGNORECASE)
        deadline = _deadline_minute_from_conversation(text.casefold())
        if not energy or not power or deadline is None:
            return None
        connector = ConnectorType.CHADEMO if "chademo" in text.casefold() else ConnectorType.CCS2
        return float(energy[-1].replace(",", ".")), float(power[-1].replace(",", ".")), connector, deadline

    def _location_clarification(
        self,
        request_id: str,
        utterance: str,
        history: tuple[tuple[str, str], ...],
        message: str,
    ) -> dict[str, Any]:
        item = self.requests.setdefault(request_id, ProductRequest(request_id, utterance))
        item.utterance = utterance
        item.status = "CLARIFICATION_REQUIRED"
        item.last_offers = ()
        item.proposal = None
        item.conversation_history = (*history, ("assistant", message))[-10:]
        return {
            "request": self.request_payload(item),
            "offers": [],
            "reply": None,
            "clarification": message,
            "clarification_fields": ["location_coordinates"],
            "failure_reason": "LOCATION_GEOCODING_REQUIRED",
            "verdict": None,
        }

    def recommend(self, request_id: str, utterance: str) -> dict[str, Any]:
        self._refresh_idle_realtime_clock()
        existing = self.requests.get(request_id)
        lowered = utterance.lower()
        if existing is not None and ("why" in lowered or "tại sao" in lowered):
            reply, clarification = self._current_offer_explanation(existing, utterance)
            return {
                "request": self.request_payload(existing),
                "offers": list(existing.last_offers),
                "reply": reply,
                "clarification": clarification,
                "verdict": "VERIFIED_FEASIBLE" if existing.last_offers else "UNRESOLVED",
            }
        if existing is not None and any(
            marker in lowered for marker in ("accept", "choose", "chọn", "chấp nhận", "ok")
        ):
            return self.accept(request_id, utterance)
        if request_id in self._charging_demos:
            raise ProductChargingError("CHARGING_REQUEST_ALREADY_ADMITTED")
        history, contextual_utterance = self._conversation_transcript(existing, utterance)
        continuing = existing is not None and existing.status in {"CLARIFICATION_REQUIRED", "SAFE_FAILURE"}
        # A new request invalidates the prior decision. A clarification answer keeps
        # only conversational facts; it never keeps offers, proposals or runtime ownership.
        if not continuing:
            self.requests.pop(request_id, None)
            self._location_contexts.pop(request_id, None)
        address_query = self._address_query(utterance)
        typed_facts = self._typed_conversation_facts(contextual_utterance)
        if address_query and typed_facts is not None:
            if self._geocoding_provider is None:
                return self._location_clarification(
                    request_id,
                    utterance,
                    history,
                    "Mình đã nhớ nhu cầu sạc và địa chỉ, nhưng dịch vụ đổi địa chỉ thành tọa độ chưa được cấu hình.",
                )
            try:
                location = self._geocoding_provider.geocode(address_query)
                energy, power, connector, deadline = typed_facts
                payload = self.recommend_location(
                    request_id,
                    latitude=location.latitude,
                    longitude=location.longitude,
                    connector_type=connector,
                    required_energy_kwh=energy,
                    max_power_kw=power,
                    energy_deadline_minute=deadline,
                )
            except (GeocodingError, RoutingError, ValueError):
                return self._location_clarification(
                    request_id,
                    utterance,
                    history,
                    "Mình chưa xác định được chính xác địa chỉ này để tính đường đi. Bạn hãy bổ sung quận/thành phố hoặc dùng vị trí trình duyệt.",
                )
            item = self.requests[request_id]
            item.utterance = utterance
            item.conversation_history = (
                *history,
                ("assistant", f"Mình đã xác định vị trí {location.label} và kiểm tra các trạm có thể phục vụ."),
            )[-10:]
            return {
                "request": self.request_payload(item),
                "offers": payload["offers"],
                "reply": item.last_reply,
                "clarification": None,
                "clarification_fields": [],
                "failure_reason": None,
                "verdict": "VERIFIED_FEASIBLE" if payload["offers"] else "UNRESOLVED",
                "candidates": payload["candidates"],
                "driver_location": payload["driver_location"],
            }
        captured_result: NetworkRecommendationResult | None = None
        captured_request: InitialNetworkRequest | None = None

        def capture_recommendation(
            snapshot: NetworkSnapshotInput, request: InitialNetworkRequest, k: int
        ) -> NetworkRecommendationResult:
            nonlocal captured_request, captured_result
            captured_request = request
            captured_result = self._recommender(snapshot, request, k)
            return captured_result

        result = self._normal_flow(capture_recommendation).recommend(
            RecommendationTurnInput(request_id, contextual_utterance)
        )
        item = self.requests.setdefault(request_id, ProductRequest(request_id, utterance))
        self._sync_workflow_artifacts(item, result.working_state)
        item.utterance = utterance
        assistant_turn = (
            result.reply.grounded_message.rendered_message
            if result.reply
            else (
                _clarification_message_vi(result.clarification.missing_fields)
                if result.clarification
                else "Không thể hoàn tất lượt hội thoại này."
            )
        )
        item.conversation_history = (*history, ("assistant", assistant_turn))[-10:]
        item.status = (
            "OPTIONS_AVAILABLE"
            if result.reply
            else ("CLARIFICATION_REQUIRED" if result.clarification else "SAFE_FAILURE")
        )
        if result.reply and (captured_request is None or captured_result is None or result.observed_state is None):
            raise RuntimeError("grounded recommendation must retain its canonical M3 result and source state")
        offers = (
            self._offers_from_result(
                captured_result,
                result.observed_state,
                preferred_station_id=captured_request.preferred_station_id,
            )
            if result.reply
            and captured_request is not None
            and captured_result is not None
            and result.observed_state is not None
            else []
        )
        item.last_offers = tuple(offers)
        item.last_reply = result.reply.rendered_text if result.reply else None
        item.reroute_offers = None
        item.agent_evidence = ()
        item.agent_summary = None
        item.canonical_request = (
            self._canonical_ev_request(captured_request) if captured_request is not None and result.reply else None
        )
        self.events.append(
            {
                "id": f"evt-{len(self.events) + 100}",
                "minute": result.observed_state.current_minute if result.observed_state is not None else self._current_minute(),
                "source": "VERIFIER",
                "type": "VERIFIED_OPTIONS" if result.reply else "CLARIFICATION_REQUIRED",
                "request_id": request_id,
                "message": result.reply.grounded_message.rendered_message
                if result.reply
                else (result.clarification.question if result.clarification else result.failure_reason),
            }
        )
        return self._recommendation_payload(item, result, offers)

    def recommend_location(
        self, request_id: str, *, latitude: float, longitude: float, connector_type: ConnectorType,
        required_energy_kwh: float, max_power_kw: float, energy_deadline_minute: int | None = None,
        energy_deadline_at: datetime | None = None, candidate_limit: int = 10,
    ) -> dict[str, Any]:
        """Discover bounded nearby supply, then evaluate it through the frozen M3 path."""
        if request_id in self._charging_demos:
            raise ProductChargingError("CHARGING_REQUEST_ALREADY_ADMITTED")
        # The caller has started a fresh recommendation attempt. Clear current
        # decision artifacts before infrastructure work so a routing failure
        # cannot leave the previous offer/proposal represented as current.
        self.requests.pop(request_id, None)
        self._location_contexts.pop(request_id, None)
        if not self._station_registry:
            raise ValueError("real station registry is not configured")
        if self._routing_provider is None:
            raise ValueError("road routing provider is not configured")
        energy_deadline_minute = self._resolve_deadline_minute(energy_deadline_minute, energy_deadline_at)
        preselect_limit = min(50, max(candidate_limit * 3, 20))
        preselected = spatial_preselect(self._station_registry, latitude=latitude, longitude=longitude,
                                        connector_type=connector_type, limit=preselect_limit)
        if not preselected:
            raise ValueError("no connector-compatible stations are available in the real registry")
        try:
            routes = self._routing_provider.route_table(
                latitude, longitude, tuple((station.station_id, station.latitude, station.longitude) for station, _ in preselected)
            )
        except RoutingError as error:
            raise ValueError(f"road routing failed: {error}") from error
        station_by_id = {station.station_id: station for station, _ in preselected}
        candidates = tuple((station_by_id[route.station_id], route) for route in sorted(
            routes, key=lambda route: (route.travel_time_min, route.road_distance_km, route.station_id)
        )[:candidate_limit])
        evaluation_mode = os.getenv("P036_LOCATION_EVALUATION_MODE", "auto").strip().lower()
        if evaluation_mode not in {"auto", "exact", "fast_simulation"}:
            raise ValueError("P036_LOCATION_EVALUATION_MODE must be auto, exact, or fast_simulation")
        use_fast_simulation = evaluation_mode == "fast_simulation" or (
            evaluation_mode == "auto" and self.runtime_mode == "simulation"
            and self._recommender is recommend_initial_network
        )
        evaluation_limit = len(candidates) if use_fast_simulation else min(
            len(candidates), max(1, int(os.getenv("P036_LOCATION_INITIAL_EVALUATION_LIMIT", "4")))
        )
        evaluated_candidates = candidates[:evaluation_limit]
        current_minute = self._current_minute()
        states = tuple(
            self._registry_runtime_state(station, connector_type, current_minute)
            for station, _ in evaluated_candidates
        )
        travel = tuple(
            StationTravelTime(station.station_id, route.travel_time_min)
            for station, route in evaluated_candidates
        )
        travel_by_station = {item.station_id: item.travel_minutes for item in travel}
        station_ids = tuple(state.station.id for state in states)
        location_owner = InMemoryAuthoritativeNetworkState(
            states,
            {"driver-location": travel_by_station,
             **{station_id: {target: 0 if station_id == target else 5 for target in station_ids} for station_id in station_ids}},
        )
        captured_result: NetworkRecommendationResult | None = None

        def capture_recommendation(
            snapshot: NetworkSnapshotInput, request: InitialNetworkRequest, k: int
        ) -> NetworkRecommendationResult:
            nonlocal captured_result
            evaluator = self._deterministic_recommender if use_fast_simulation else self._recommender
            captured_result = evaluator(snapshot, request, k)
            return captured_result

        workflow_result = self._normal_flow(
            capture_recommendation,
            location_owner,
            LocationGroundingProvider(
                connector_type,
                required_energy_kwh,
                max_power_kw,
                energy_deadline_minute,
            ),
            RecommendationSettings(
                3,
                float(os.getenv("P036_LOCATION_SOLVE_LIMIT_SECONDS", "2")),
            ),
        ).recommend(RecommendationTurnInput(request_id, "location-aware recommendation"))
        location_state = workflow_result.observed_state
        if workflow_result.reply is None or location_state is None or captured_result is None:
            raise RuntimeError("location recommendation must publish through the canonical workflow")
        self._location_contexts[request_id] = LocationRecommendationContext(
            "driver-location",
            location_owner,
            travel,
            location_state.source_sequence_or_version,
            candidates,
        )
        result = captured_result
        state = location_state
        offers = self._enrich_location_offers(request_id, self._offers_from_result(result, state))
        item = self.requests.setdefault(request_id, ProductRequest(request_id, "location-aware recommendation"))
        self._sync_workflow_artifacts(item, workflow_result.working_state)
        item.status, item.last_offers = "OPTIONS_AVAILABLE", tuple(offers)
        item.last_reply = workflow_result.reply.rendered_text
        item.canonical_request = EVRequest(
            request_id,
            "driver-location",
            connector_type,
            required_energy_kwh,
            max_power_kw,
            current_minute,
            energy_deadline_minute,
            energy_deadline_minute - current_minute,
        )
        evaluated_station_ids = {station.station_id for station, _ in evaluated_candidates}
        return {"request_id": request_id, "canonical_request": self._canonical_request_payload(item.canonical_request),
                "evaluation_mode": "FAST_SIMULATION" if use_fast_simulation else "EXACT_SOLVER",
                "candidate_count": len(candidates), "candidates": [
            {"station_id": station.station_id, "name": station.name, "address": station.address,
             "latitude": station.latitude, "longitude": station.longitude, "road_distance_km": route.road_distance_km,
             "travel_time_min": route.travel_time_min, "routing_source": route.routing_source,
             "provenance": station.provenance, "connector_provenance": station.connector_provenance,
             "operational_state_provenance": "P036_SIMULATED",
             "evaluation_status": "EVALUATED" if station.station_id in evaluated_station_ids
             else "CANDIDATE_NOT_EVALUATED_IN_INITIAL_BUDGET"} for station, route in candidates
        ], "offers": offers, "driver_location": {"latitude": latitude, "longitude": longitude}, "diagnostics": [item.station_id for item in result.diagnostics]}

    @staticmethod
    def _canonical_ev_request(request: InitialNetworkRequest) -> EVRequest:
        return EVRequest(
            request.request_id,
            request.origin_id,
            request.connector_type,
            request.required_energy_kwh,
            request.max_power_kw,
            request.request_minute,
            request.energy_deadline_minute,
            request.energy_deadline_minute - request.request_minute,
        )

    @staticmethod
    def _registry_runtime_state(station: RegistryStation, connector_type: ConnectorType, current_minute: int) -> StationRuntimeState:
        if connector_type not in station.connector_types:
            raise ValueError("station does not support requested simulated connector")
        chargers = [Charger(f"{station.station_id}-{index}", connector_type, station.charger_power_kw, ChargerStatus.AVAILABLE)
                    for index in range(1, station.charger_count + 1)]
        return StationRuntimeState(current_minute, Station(station.station_id, station.site_power_kw, chargers), (),
                                   ReferencePlan.empty(), PlanSource.NONE, GuaranteeStatus.NONE, (), 1,
                                   RollingOptimizationConfig(15, 600))

    def admit_charging(self, request_id: str, occurred_minute: int) -> dict[str, Any]:
        """Admit only the current Workflow-owned ActionProposal into runtime authority."""
        self._invalidate_outdated_request_artifacts()
        item = self._charging_request(request_id)
        if item.proposal is None or item.canonical_request is None or item.status != "ACTION_PROPOSAL_READY":
            raise ProductChargingError("CURRENT_ACTION_PROPOSAL_REQUIRED")
        if request_id in self._charging_demos:
            raise ProductChargingError("SESSION_ALREADY_ADMITTED")
        owner, state = self._charging_owner_and_state(item, item.proposal.offer_identity.station_id)
        current = self._current_network_state(item)
        demo = RuntimeChargingDemo(state)
        if occurred_minute < state.current_minute:
            raise ProductChargingError("NON_MONOTONIC_RUNTIME_TIME")
        try:
            preparation = owner.prepare_runtime_transition(state.station.id, occurred_minute)
        except ValueError as error:
            raise ProductChargingError("RUNTIME_TRANSITION_NOT_PREPARED") from error
        result = demo.admit_from_action_proposal(
            item.proposal,
            item.canonical_request,
            occurred_minute,
            current.source_sequence_or_version,
            RuntimeObservation(occurred_minute, {}),
        )
        self._commit_charging_result(owner, preparation, result, demo, state)
        assignment = next(
            value
            for value in item.proposal.exact_verified_allocation.assignments
            if value.request_id == request_id
        )
        item.admitted_charger_id = assignment.charger_id
        if item.working_state is not None:
            self._sync_workflow_artifacts(item, replace(item.working_state, latest_action_proposal=None))
        else:
            item.proposal = None
            item.accepted_station_id = None
        item.last_offers = ()
        item.reroute_offers = None
        item.status = "SESSION_ADMITTED"
        self._charging_demos[request_id] = demo
        self._record_charging_event(item, "SESSION_ADMITTED", occurred_minute, state.station.id)
        self._invalidate_outdated_request_artifacts()
        return self.charging_state(request_id)

    def connect_charging(self, request_id: str, occurred_minute: int, remaining_energy_kwh: float) -> dict[str, Any]:
        item, demo, owner, preparation, before = self._prepare_charging_action(request_id, occurred_minute)
        if item.admitted_charger_id is None:
            raise ProductChargingError("ADMITTED_CHARGER_REQUIRED")
        result = demo.connect(
            request_id,
            item.admitted_charger_id,
            occurred_minute,
            RuntimeObservation(occurred_minute, {request_id: remaining_energy_kwh}),
        )
        self._commit_charging_result(owner, preparation, result, demo, before)
        item.status = "CONNECTED_CHARGING"
        self._record_charging_event(item, "VEHICLE_CONNECTED", occurred_minute, demo.state.station.id)
        self._invalidate_outdated_request_artifacts()
        return self.charging_state(request_id)

    def observe_charging(self, request_id: str, occurred_minute: int, remaining_energy_kwh: float) -> dict[str, Any]:
        item, demo, owner, preparation, before = self._prepare_charging_action(request_id, occurred_minute)
        result = demo.observe(RuntimeObservation(occurred_minute, {request_id: remaining_energy_kwh}))
        self._commit_charging_result(owner, preparation, result, demo, before)
        session = next(value for value in demo.state.sessions if value.request_id == request_id)
        item.status = session.phase.value
        self._record_charging_event(item, "RUNTIME_OBSERVED", occurred_minute, demo.state.station.id)
        self._invalidate_outdated_request_artifacts()
        return self.charging_state(request_id)

    def depart_charging(self, request_id: str, occurred_minute: int, remaining_energy_kwh: float) -> dict[str, Any]:
        item, demo, owner, preparation, before = self._prepare_charging_action(request_id, occurred_minute)
        result = demo.depart(
            request_id,
            occurred_minute,
            RuntimeObservation(occurred_minute, {request_id: remaining_energy_kwh}),
        )
        self._commit_charging_result(owner, preparation, result, demo, before)
        item.status = "VEHICLE_DEPARTED"
        self._record_charging_event(item, "VEHICLE_DEPARTED", occurred_minute, demo.state.station.id)
        self._invalidate_outdated_request_artifacts()
        return self.charging_state(request_id)

    def fault_charging(self, request_id: str, occurred_minute: int, remaining_energy_kwh: float) -> dict[str, Any]:
        item, demo, owner, preparation, before = self._prepare_charging_action(request_id, occurred_minute)
        session = next((value for value in before.sessions if value.request_id == request_id), None)
        if session is None or session.charger_id is None:
            raise ProductChargingError("CONNECTED_SESSION_REQUIRED")
        message = ChargerFaulted(
            occurred_minute,
            before.last_event_sequence + 1,
            RuntimeObservation(occurred_minute, {request_id: remaining_energy_kwh}),
            before.station.id,
            session.charger_id,
        )
        result = demo.fault(session.charger_id, occurred_minute, message.observation)
        self._commit_charging_result(owner, preparation, result, demo, before)
        current_session = next(
            (value for value in result.state.sessions if value.request_id == request_id),
            None,
        )
        if current_session is not None:
            item.status = current_session.phase.value
        owner = self._refresh_location_reroute_context(request_id, before.station.id, owner)
        correlation_id = f"api-fault:{request_id}:{result.state.last_event_sequence}"
        item.current_fault_id = correlation_id
        if correlation_id not in item.runtime_evidence:
            item.runtime_evidence = (*item.runtime_evidence, correlation_id)
        bridge = RuntimeDisruptionBridge(
            owner,
            self._notification_service,
            RecommendationSettings(3, 5.0),
            self._reroute_recommender,
        )
        workflow = bridge.handle_committed(
            result,
            message,
            correlation_id=correlation_id,
            source="PRODUCT_API",
        )
        self._apply_runtime_disruption(workflow)
        self._invalidate_outdated_request_artifacts()
        return self.charging_state(request_id)

    def charging_state(self, request_id: str) -> dict[str, Any]:
        item = self._charging_request(request_id)
        demo = self._charging_demos.get(request_id)
        if demo is None:
            raise ProductChargingError("CHARGING_SESSION_NOT_FOUND")
        owner = self._owner_for_request(request_id)
        state = owner.station_state(demo.state.station.id)
        session = next((value for value in state.sessions if value.request_id == request_id), None)
        charger = next(
            (
                value
                for value in state.station.chargers
                if session is not None and value.id == session.charger_id
            ),
            None,
        )
        termination = next(
            (value for value in reversed(state.termination_outcomes) if value.request_id == request_id),
            None,
        )
        return {
            "request_id": request_id,
            "station_id": state.station.id,
            "current_minute": state.current_minute,
            "last_event_sequence": state.last_event_sequence,
            "session": (
                {
                    "request_id": session.request_id,
                    "station_id": session.station_id,
                    "charger_id": session.charger_id,
                    "charger_status": charger.status.value if charger is not None else None,
                    "phase": session.phase.value,
                    "service_status": session.service_status.value,
                    "remaining_energy_kwh": session.remaining_energy_kwh,
                    "energy_deadline_minute": session.energy_deadline_minute,
                    "max_charge_power_kw": session.max_power_kw,
                    "earliest_start_minute": session.earliest_start_minute,
                }
                if session is not None
                else None
            ),
            "occupancy_retained": session is not None and session.charger_id is not None,
            "fault_id": item.current_fault_id,
            "disrupted": session is not None and session.service_status is ServiceStatus.DISRUPTED,
            "workflow_status": item.status,
            "current_verified_alternatives": list(item.last_offers),
            "current_action_proposal": self._proposal_payload(item.proposal),
            "latest_runtime_evidence": list(item.runtime_evidence),
            "termination": (
                {
                    "occurred_minute": termination.occurred_minute,
                    "remaining_energy_kwh": termination.remaining_energy_kwh,
                    "reason": termination.reason.value,
                }
                if termination is not None
                else None
            ),
        }

    def _charging_request(self, request_id: str) -> ProductRequest:
        item = self.requests.get(request_id)
        if item is None:
            raise ProductChargingError("REQUEST_NOT_FOUND")
        return item

    def _owner_for_request(self, request_id: str) -> InMemoryAuthoritativeNetworkState:
        context = self._location_contexts.get(request_id)
        return context.owner if context is not None else self._owner

    def _current_network_state(self, item: ProductRequest) -> AuthoritativeNetworkState:
        context = self._location_contexts.get(item.request_id)
        return (
            context.owner.latest_network_state(context.origin_id)
            if context is not None
            else self._owner.latest_network_state("origin-campus")
        )

    def _charging_owner_and_state(
        self, item: ProductRequest, station_id: str
    ) -> tuple[InMemoryAuthoritativeNetworkState, StationRuntimeState]:
        owner = self._owner_for_request(item.request_id)
        return owner, owner.station_state(station_id)

    def _refresh_location_reroute_context(
        self,
        request_id: str,
        source_station_id: str,
        owner: InMemoryAuthoritativeNetworkState,
    ) -> InMemoryAuthoritativeNetworkState:
        """Resolve one fresh batched road matrix for a location fault origin.

        The initial OSRM matrix starts at the driver's browser coordinates. A
        disrupted session has a different physical origin, so reusing that row
        (or the legacy five-minute fixture) would publish false reroute travel
        evidence. Routing failure leaves the reroute source row incomplete so
        the existing workflow safe-fails instead of inventing travel time.
        """
        context = self._location_contexts.get(request_id)
        if context is None:
            return owner
        source = next(
            (station for station, _ in context.candidates if station.station_id == source_station_id),
            None,
        )
        if source is None or self._routing_provider is None:
            return owner
        destinations = tuple(
            (station.station_id, station.latitude, station.longitude)
            for station, _ in context.candidates
        )
        routes: tuple[RoadRoute, ...] = ()
        try:
            resolved = self._routing_provider.route_table(source.latitude, source.longitude, destinations)
            expected_ids = {station_id for station_id, _, _ in destinations}
            if {route.station_id for route in resolved} == expected_ids:
                routes = tuple(sorted(resolved, key=lambda route: route.station_id))
        except (RoutingError, ValueError):
            routes = ()

        station_ids = tuple(state.station.id for state in owner.station_states)
        source_travel = {route.station_id: route.travel_time_min for route in routes}
        travel = {
            context.origin_id: {item.station_id: item.travel_minutes for item in context.travel_times},
            **{
                station_id: (
                    source_travel
                    if station_id == source_station_id
                    else {target: 0 if station_id == target else 5 for target in station_ids}
                )
                for station_id in station_ids
            },
        }
        refreshed_owner = InMemoryAuthoritativeNetworkState(owner.station_states, travel)
        self._location_contexts[request_id] = replace(
            context,
            owner=refreshed_owner,
            reroute_routes=routes,
        )
        return refreshed_owner

    def _prepare_charging_action(
        self, request_id: str, occurred_minute: int
    ) -> tuple[
        ProductRequest,
        RuntimeChargingDemo,
        InMemoryAuthoritativeNetworkState,
        RuntimeTransitionPreparation,
        StationRuntimeState,
    ]:
        item = self._charging_request(request_id)
        demo = self._charging_demos.get(request_id)
        if demo is None:
            raise ProductChargingError("CHARGING_SESSION_NOT_FOUND")
        owner = self._owner_for_request(request_id)
        before = owner.station_state(demo.state.station.id)
        # Runtime authority may advance through another Product/runtime adapter.
        # Refresh this thin adapter from the canonical owner before deriving the
        # next typed transition; optimistic commit still rejects concurrent races.
        demo.state = before
        if occurred_minute < before.current_minute:
            raise ProductChargingError("NON_MONOTONIC_RUNTIME_TIME")
        try:
            preparation = owner.prepare_runtime_transition(before.station.id, occurred_minute)
        except ValueError as error:
            raise ProductChargingError("RUNTIME_TRANSITION_NOT_PREPARED") from error
        return item, demo, owner, preparation, before

    @staticmethod
    def _commit_charging_result(
        owner: InMemoryAuthoritativeNetworkState,
        preparation: RuntimeTransitionPreparation,
        result: RuntimeTransitionResult,
        demo: RuntimeChargingDemo,
        before: StationRuntimeState,
    ) -> None:
        if not result.applied:
            raise ProductChargingError(result.code.value if result.code is not None else "RUNTIME_TRANSITION_REJECTED")
        try:
            owner.commit_runtime_transition(result, preparation)
        except ValueError as error:
            demo.state = before
            raise ProductChargingError("STALE_RUNTIME_STATE") from error

    def _record_charging_event(
        self, item: ProductRequest, event_type: str, minute: int, station_id: str
    ) -> None:
        evidence_id = f"runtime:{item.request_id}:{len(item.runtime_evidence) + 1}"
        item.runtime_evidence = (*item.runtime_evidence, evidence_id)
        self.events.append(
            {
                "id": evidence_id,
                "minute": minute,
                "source": "RUNTIME",
                "type": event_type,
                "request_id": item.request_id,
                "station_id": station_id,
                "message": f"Canonical runtime transition applied: {event_type}.",
            }
        )

    def accept(self, request_id: str, utterance: str = "Accept this option") -> dict[str, Any]:
        self._invalidate_outdated_request_artifacts()
        item = self.requests.get(request_id)
        if item is None or item.working_state is None:
            raise ValueError("no pending offer")
        if item.reroute_offers is not None:
            station_id = _station_from_utterance(utterance)
            pending = next(
                (
                    offer
                    for offer in item.reroute_offers.working_state.pending_offers
                    if offer.identity.station_id == station_id
                ),
                None,
            )
            if pending is None:
                return {
                    "request": self.request_payload(item),
                    "outcome": {
                        "kind": "CLARIFICATION_REQUIRED",
                        "reply": None,
                        "verdict": None,
                        "recovery_offers": [],
                        "proposal": None,
                    },
                }
            reroute_result = RerouteE2EFlow(
                self._owner_for_request(request_id),
                RecommendationSettings(3, 5.0),
                self._reroute_recommender,
            ).accept(
                RerouteAcceptanceInput(request_id, pending.identity), item.reroute_offers
            )
            self._sync_workflow_artifacts(item, reroute_result.working_state)
            item.status = (
                "ACTION_PROPOSAL_READY"
                if item.proposal is not None
                else reroute_result.kind.value
            )
            if reroute_result.action_proposal is not None:
                current_minute = max(
                    state.current_minute for state in self._owner_for_request(request_id).station_states
                )
                self.events.extend(
                    [
                        {
                            "id": f"evt-{len(self.events) + 100}",
                            "minute": current_minute,
                            "source": "WORKFLOW",
                            "type": "EXPLICIT_ACCEPTANCE",
                            "request_id": request_id,
                            "message": "Driver explicitly accepted the exact new verified alternative.",
                        },
                        {
                            "id": f"evt-{len(self.events) + 101}",
                            "minute": current_minute,
                            "source": "VERIFIER",
                            "type": "LATEST_STATE_REVALIDATED",
                            "request_id": request_id,
                            "message": "Fresh verification passed after reroute acceptance.",
                        },
                        {
                            "id": f"evt-{len(self.events) + 102}",
                            "minute": current_minute,
                            "source": "WORKFLOW",
                            "type": "ACTION_PROPOSAL_READY",
                            "request_id": request_id,
                            "message": "ActionProposal is ready; it remains non-binding.",
                        },
                    ]
                )
            return {"request": self.request_payload(item), "outcome": self._reroute_payload(reroute_result)}
        context = self._location_contexts.get(request_id)
        captured_result: NetworkRecommendationResult | None = None
        captured_request: InitialNetworkRequest | None = None

        def capture_revalidation(
            snapshot: NetworkSnapshotInput, request: InitialNetworkRequest, k: int
        ) -> NetworkRecommendationResult:
            nonlocal captured_request, captured_result
            captured_request = request
            captured_result = self._recommender(snapshot, request, k)
            return captured_result

        result = self._normal_flow(
            capture_revalidation,
            owner=context.owner if context else None,
        ).respond(ConversationTurnInput(request_id, utterance, item.working_state))
        self._sync_workflow_artifacts(item, result.working_state)
        if result.action_proposal is not None:
            item.status = "ACTION_PROPOSAL_READY"
            current_minute = (
                result.observed_state.current_minute
                if result.observed_state is not None
                else max(state.current_minute for state in self._owner_for_request(request_id).station_states)
            )
            self.events.extend(
                [
                    {
                        "id": f"evt-{len(self.events) + 100}",
                        "minute": current_minute,
                        "source": "WORKFLOW",
                        "type": "EXPLICIT_ACCEPTANCE",
                        "request_id": request_id,
                        "message": "Driver explicitly accepted the exact verified option.",
                    },
                    {
                        "id": f"evt-{len(self.events) + 101}",
                        "minute": current_minute,
                        "source": "VERIFIER",
                        "type": "LATEST_STATE_REVALIDATED",
                        "request_id": request_id,
                        "message": "Fresh verification passed against the latest authoritative state.",
                    },
                    {
                        "id": f"evt-{len(self.events) + 102}",
                        "minute": current_minute,
                        "source": "WORKFLOW",
                        "type": "ACTION_PROPOSAL_READY",
                        "request_id": request_id,
                        "message": "ActionProposal is ready; it remains non-binding.",
                    },
                ]
            )
        else:
            item.status = (
                "ACTION_PROPOSAL_READY"
                if item.proposal is not None
                else ("RECOVERY_REQUIRED" if result.recovery_offers else result.kind.value)
            )
            if captured_result is not None and captured_request is not None and result.observed_state is not None:
                item.last_offers = tuple(
                    self._enrich_location_offers(
                        request_id,
                        self._offers_from_result(
                            captured_result,
                            result.observed_state,
                            preferred_station_id=captured_request.preferred_station_id,
                        ),
                    )
                )
        return {"request": self.request_payload(item), "outcome": self._conversation_payload(result)}

    @staticmethod
    def _sync_workflow_artifacts(item: ProductRequest, working_state: AgentWorkingState) -> None:
        """Keep Product's current acceptance mirror bound to Workflow-owned state."""
        item.working_state = working_state
        item.proposal = working_state.latest_action_proposal
        item.accepted_station_id = (
            working_state.latest_action_proposal.offer_identity.station_id
            if working_state.latest_action_proposal is not None
            else None
        )

    def _invalidate_outdated_request_artifacts(self) -> None:
        """Remove current artifacts whose exact authoritative source version has changed."""
        for item in self.requests.values():
            context = self._location_contexts.get(item.request_id)
            state = context.owner.latest_network_state(context.origin_id) if context else self.authoritative_state()
            current_version = state.source_sequence_or_version
            pending_offers = item.working_state.pending_offers if item.working_state is not None else ()
            offers_are_stale = any(offer.get("source_version") != current_version for offer in item.last_offers)
            pending_offers_are_stale = any(
                offer.source_sequence_or_version != current_version for offer in pending_offers
            )
            proposal_is_stale = item.proposal is not None and item.proposal.is_stale(
                state.current_minute,
                current_version,
            )
            if not (offers_are_stale or pending_offers_are_stale or proposal_is_stale):
                continue
            if item.working_state is not None:
                self._sync_workflow_artifacts(
                    item,
                    replace(
                        item.working_state,
                        pending_clarification=None,
                        latest_referenced_result=None,
                        pending_approval=None,
                        pending_offers=(),
                        latest_action_proposal=None,
                        pending_approvals=(),
                    ),
                )
            else:
                item.proposal = None
                item.accepted_station_id = None
            item.last_offers = ()
            item.reroute_offers = None
            item.last_reply = None
            item.agent_evidence = ()
            item.agent_summary = None
            item.status = "STATE_CHANGED"

    def inject_fault(self) -> dict[str, Any]:
        if self._charging_demos:
            raise ProductChargingError("REQUEST_SCOPED_CHARGING_FAULT_REQUIRED")
        current = self._owner.station_state("station-c")
        if current.station.chargers[0].status is ChargerStatus.FAULTED:
            self.mode = "fault"
            return self.snapshot()
        self.mode = "fault"
        session = RuntimeSession(
            "RQ-1042",
            "station-c",
            ConnectorType.CCS2,
            current.current_minute,
            1110,
            1140,
            18.0,
            60.0,
            RuntimePhase.CONNECTED_CHARGING,
            ServiceStatus.PROTECTED,
            current.station.chargers[0].id,
        )
        states = tuple(
            replace(state, sessions=(session,) if state.station.id == "station-c" else ())
            for state in self._owner.station_states
        )
        self._owner = InMemoryAuthoritativeNetworkState(
            states,
            {
                "origin-campus": {"station-a": 12, "station-b": 5, "station-c": 8},
                "station-c": {"station-a": 12, "station-b": 5, "station-c": 0},
            },
        )
        self._bind_runtime_integrations()
        current = self._owner.station_state("station-c")
        message = ChargerFaulted(
            current.current_minute + 1,
            current.last_event_sequence + 1,
            RuntimeObservation(current.current_minute + 1, {"RQ-1042": 18.0}),
            "station-c",
            current.station.chargers[0].id,
        )
        fault = process_fault_and_notify(
            self._owner,
            message,
            self._notification_service,
            NotificationRoute("driver-RQ-1042", NotificationChannel.IN_MEMORY),
            event_id="evt-fault",
            request_id="RQ-1042",
        )
        workflow = self._runtime_disruption_bridge.handle_committed(
            fault.transition,
            message,
            correlation_id="evt-fault",
            source="SIMULATION",
            runtime_notification=fault.delivery,
        )
        self._apply_runtime_disruption(workflow)
        self._invalidate_outdated_request_artifacts()
        return self.snapshot()

    def snapshot(self) -> dict[str, Any]:
        self._refresh_idle_realtime_clock()
        stations = []
        for state in self._owner.station_states:
            station_events = [event for event in self.events if event.get("station_id") == state.station.id]
            active_load_kw = round(
                sum(
                    charging_slice.allocated_power_kw
                    for charging_slice in state.reference_plan.charging_slices
                    if charging_slice.start_minute <= state.current_minute < charging_slice.end_minute
                ),
                3,
            )
            chargers = []
            for charger in state.station.chargers:
                session = next((item for item in state.sessions if item.charger_id == charger.id), None)
                chargers.append(
                    {
                        "id": charger.id,
                        "connector": charger.connector_type.value,
                        "status": charger.status.value,
                        "power_kw": charger.max_power_kw,
                        "session": self._session_payload(session),
                    }
                )
            affected_work = [self._session_payload(session) for session in state.sessions]
            stations.append(
                {
                    "id": state.station.id,
                    "name": state.station.id.replace("station-", "Station ").title(),
                    "health": "FAULT" if any(c["status"] == "FAULTED" for c in chargers) else "HEALTHY",
                    "current_minute": state.current_minute,
                    "site_power": {
                        "current_load_kw": active_load_kw,
                        "capacity_kw": state.station.site_power_cap_kw,
                        "source": "REFERENCE_PLAN" if state.reference_plan.charging_slices else "RUNTIME_STATE",
                    },
                    "chargers": chargers,
                    "sessions": affected_work,
                    "affected_work": affected_work,
                    "events": list(reversed(station_events)),
                }
            )
        active = next(iter(self.requests.values()), None)
        return {
            "clock": {
                "mode": self.clock_mode,
                "timezone": "Asia/Ho_Chi_Minh",
                "anchor_date": self._clock_anchor_date.isoformat(),
                "date": self._now().date().isoformat(),
                "current_minute": self._current_minute(),
                "current_at": self._now().isoformat(timespec="minutes"),
            },
            "mode": self.mode,
            "stations": stations,
            "charging_sessions": [
                self.charging_state(request_id) for request_id in sorted(self._charging_demos)
            ],
            "requests": [self.request_payload(r) for r in self.requests.values()],
            "events": list(reversed(self.events)),
            "notifications": list(self.notifications),
            "request": self.request_payload(active) if active else None,
            "offers": list(active.last_offers) if active else [],
            "provenance": (
                "PURE_SYNTHETIC demo fixture"
                if self.data_profile == "legacy"
                else "prepared profile-backed scenario; generated workload is not ACN replay"
            ),
            "data_profile": {
                "profile_id": self.data_profile,
                "seed": self.data_seed,
                "scenario_identity": self._profile_scenario.manifest.scenario_identity
                if self._profile_scenario is not None
                else None,
                "dataset_snapshot_id": self._profile_scenario.manifest.dataset_snapshot_id
                if self._profile_scenario is not None
                else None,
                "generator_version": self._profile_scenario.manifest.generator_version
                if self._profile_scenario is not None
                else None,
                "runtime_mode": self.runtime_mode,
                "telemetry_state_source": "REPLAY" if self.runtime_mode == "telemetry_replay" else "SIMULATION",
            },
        }

    def copilot(self, request_id: str, utterance: str) -> dict[str, Any]:
        """Build a read-only answer from the current Product evidence."""
        text = _normalized_copilot_text(utterance)
        request = self.requests.get(request_id)
        events = [event for event in self.events if event.get("request_id") in (None, request_id)]
        if any(term in text for term in ("disrupt", "fault", "gian doan", "thay doi", "loi")):
            relevant = [event for event in events if event.get("type") in {"CHARGER_FAULTED", "DISRUPTED"}]
            if not relevant:
                return {
                    "answer": "No current trusted runtime or workflow evidence supports a disruption for this request.",
                    "evidence": [],
                    "mutated_runtime": False,
                }
            answer = " ".join(str(event["message"]) for event in relevant)
            return {
                "answer": answer,
                "evidence": [str(event["id"]) for event in relevant],
                "mutated_runtime": False,
            }
        if any(term in text for term in ("alternative", "reroute", "latest", "thay the", "phuong an")):
            offers = list(request.last_offers) if request is not None else []
            if not offers:
                return {
                    "answer": "No current verified alternative is available for this request.",
                    "evidence": [],
                    "mutated_runtime": False,
                }
            answer = (
                "Current verified alternatives are "
                + ", ".join(str(offer["station_id"]) for offer in offers)
                + ". Fresh acceptance is required; no runtime movement was performed."
            )
            evidence = [str(offer["offer_id"]) for offer in offers]
            return {
                "answer": answer,
                "evidence": evidence,
                "mutated_runtime": False,
            }
        if any(term in text for term in ("attention", "can chu y", "can xu ly")):
            return {
                "answer": f"There are {len(self.notifications)} current action-required notification(s).",
                "evidence": [str(notification["id"]) for notification in self.notifications],
                "mutated_runtime": False,
            }
        return {
            "answer": "I can explain current trusted runtime events, verifier results, workflow state and safe next steps.",
            "evidence": [],
            "mutated_runtime": False,
        }

    def comparison(self) -> dict[str, Any]:
        """Expose the canonical four-policy comparison for the demo workload."""
        stations = tuple(
            Station(
                station_id,
                120.0,
                [Charger(f"{station_id}-c1", ConnectorType.CCS2, 60.0, ChargerStatus.AVAILABLE)],
            )
            for station_id in ("station-a",)
        )
        workload = tuple(
            EVRequest(
                f"CMP-{index}",
                "origin-campus",
                ConnectorType.CCS2,
                energy,
                60.0,
                arrival,
                deadline,
                max_wait,
            )
            for index, (energy, arrival, deadline, max_wait) in enumerate(
                (
                    (20.0, 614, 1080, 60),
                    (30.0, 614, 1080, 60),
                    (15.0, 619, 1080, 45),
                    (25.0, 624, 1080, 45),
                ),
                start=1,
            )
        )
        config = ScenarioConfig(
            ScenarioKind.UNEVEN_DEMAND,
            36036,
            stations,
            TravelTimeMatrix(
                {
                    "origin-campus": {"station-a": 5},
                }
            ),
            workload,
        )
        report = compare_scenario(
            config,
            k=1,
            acceptance_probability=0.5,
            recommendation_settings=RecommendationSettings(1, 1.0),
            rolling_config=RollingOptimizationConfig(15, 120),
        )
        return {
            "scenario": "CONGESTION_DEMO",
            "provenance": "PURE_SYNTHETIC",
            "same_workload": True,
            "same_constraints": True,
            "same_acceptance_semantics": True,
            "same_denominator": report.results[0].evidence.denominator,
            "results": [
                {
                    "policy": result.policy.value,
                    "average_wait_minutes": result.metrics.average_wait_minutes,
                    "unserved_rate": result.metrics.unserved_rejected_rate,
                    "hard_constraint_violations": result.metrics.hard_constraint_violations,
                    "request_statuses": list(result.request_statuses),
                    "wait_minutes_by_request": list(result.wait_minutes_by_request),
                    "evidence": {
                        "scenario_identity": result.evidence.scenario_identity,
                        "seed": result.evidence.seed,
                        "request_ids": list(result.evidence.request_ids),
                        "denominator": result.evidence.denominator,
                        "source": result.evidence.source,
                        "acceptance_by_request": list(result.evidence.acceptance_by_request),
                    },
                }
                for result in report.results
            ],
        }

    def request_payload(self, item: ProductRequest) -> dict[str, Any]:
        offers = list(item.last_offers)
        current_workflow = self._workflow_payload(item, offers)
        return {
            "request_id": item.request_id,
            "utterance": item.utterance,
            "conversation": [
                {"role": role, "text": text} for role, text in item.conversation_history
            ],
            "canonical_request": self._canonical_request_payload(item.canonical_request),
            "status": item.status,
            "accepted_station_id": item.accepted_station_id,
            "proposal": self._proposal_payload(item.proposal),
            "current_workflow": current_workflow,
            "current_operational_state": self._operational_state_payload(item),
            "current_verified_alternatives": offers,
            "driver_action": self._driver_action_payload(item),
            "workflow_steps": self._workflow_steps(item),
            "authority_summary": self._authority_summary(item),
        }

    @staticmethod
    def _canonical_request_payload(request: EVRequest | None) -> dict[str, Any] | None:
        if request is None:
            return None
        return {
            "request_id": request.id,
            "origin_id": request.origin_id,
            "connector_type": request.required_connector_type.value,
            "required_energy_kwh": request.required_energy_kwh,
            "max_charge_power_kw": request.max_charge_power_kw,
            "arrival_minute": request.arrival_minute,
            "energy_deadline_minute": request.deadline_minute,
        }

    def _session_payload(self, session: RuntimeSession | None) -> dict[str, Any] | None:
        if session is None:
            return None
        return {
            "request_id": session.request_id,
            "phase": session.phase.value,
            "service_status": session.service_status.value,
            "charger_id": session.charger_id,
            "remaining_energy_kwh": session.remaining_energy_kwh,
            "energy_deadline_minute": session.energy_deadline_minute,
            "earliest_start_minute": session.earliest_start_minute,
        }

    def _operational_state_payload(self, item: ProductRequest) -> dict[str, Any] | None:
        if item.request_id in self._charging_demos:
            charging = self.charging_state(item.request_id)
            session = charging["session"]
            return {
                "station_id": charging["station_id"],
                "charger_id": session["charger_id"] if session is not None else None,
                "phase": session["phase"] if session is not None else None,
                "service_status": session["service_status"] if session is not None else None,
                "current_minute": charging["current_minute"],
                "remaining_energy_kwh": session["remaining_energy_kwh"] if session is not None else None,
                "energy_deadline_minute": session["energy_deadline_minute"] if session is not None else None,
                "max_charge_power_kw": session["max_charge_power_kw"] if session is not None else None,
                "occupancy_retained": charging["occupancy_retained"],
                "fault_id": charging["fault_id"],
            }
        station_id = None
        if item.reroute_offers is not None:
            demo = self._charging_demos.get(item.request_id)
            station_id = demo.state.station.id if demo is not None else None
        elif item.proposal is not None:
            station_id = item.proposal.offer_identity.station_id
        elif item.accepted_station_id:
            station_id = item.accepted_station_id
        owner = self._location_contexts.get(item.request_id).owner if item.request_id in self._location_contexts else self._owner
        for station in owner.station_states:
            session = next((session for session in station.sessions if session.request_id == item.request_id), None)
            if session is not None:
                station_id = station.station.id
                return {
                    "station_id": station.station.id,
                    "charger_id": session.charger_id,
                    "phase": session.phase.value,
                    "service_status": session.service_status.value,
                }
        if station_id is None:
            return None
        state = owner.station_state(station_id)
        charger_id = next(
            (
                offer["charger_id"]
                for offer in item.last_offers
                if offer["station_id"] == station_id and offer.get("charger_id")
            ),
            None,
        )
        charger_id = next(
            (charger.id for charger in state.station.chargers if charger.status is ChargerStatus.FAULTED), charger_id
        )
        return {
            "station_id": station_id,
            "charger_id": charger_id,
            "phase": None,
            "service_status": "DISRUPTED" if item.status == "RECOVERY_REQUIRED" else None,
        }

    def _workflow_payload(self, item: ProductRequest, offers: list[dict[str, Any]]) -> dict[str, Any]:
        if item.status in {"SESSION_ADMITTED", "CONNECTED_CHARGING", "CONNECTED_COMPLETE", "VEHICLE_DEPARTED"}:
            return {"stage": item.status, "label": item.status.replace("_", " ").title()}
        if item.status == "ACTION_PROPOSAL_READY":
            return {"stage": "ACTION_PROPOSAL_READY", "label": "ActionProposal ready"}
        if item.status == "RECOVERY_REQUIRED":
            return {
                "stage": "FRESH_ACCEPTANCE_REQUIRED",
                "label": "New verified alternative; fresh acceptance required",
            }
        if item.status in {"OPTIONS_AVAILABLE", "REQUESTED"} and offers:
            return {"stage": "REVIEW_OPTIONS", "label": "Options available for review"}
        if item.status == "CLARIFICATION_REQUIRED":
            return {"stage": "REVIEW_REQUIRED", "label": "Review request details"}
        return {"stage": item.status, "label": item.status.replace("_", " ").title()}

    def _driver_action_payload(self, item: ProductRequest) -> dict[str, Any]:
        if item.status == "SESSION_ADMITTED":
            return {"required": True, "label": "Connect vehicle", "detail": "Apply VehicleConnected through runtime."}
        if item.status == "CONNECTED_CHARGING":
            return {
                "required": False,
                "label": "Charging runtime active",
                "detail": "RuntimeObservation remaining_energy_kwh is authoritative.",
            }
        if item.status == "CONNECTED_COMPLETE":
            return {
                "required": True,
                "label": "Vehicle departure required",
                "detail": "Charging is complete but occupancy remains until VehicleDeparted.",
            }
        if item.status == "VEHICLE_DEPARTED":
            return {"required": False, "label": "Vehicle departed", "detail": "Physical occupancy is released."}
        if item.status == "RECOVERY_REQUIRED":
            return {
                "required": True,
                "label": "Fresh acceptance required",
                "detail": "Revalidation can start only after accepting a new exact alternative.",
            }
        if item.status == "ACTION_PROPOSAL_READY":
            return {
                "required": False,
                "label": "No further runtime action",
                "detail": "ActionProposal is non-binding; it is not a reservation, booking, commit or vehicle movement.",
            }
        if item.last_offers:
            return {
                "required": True,
                "label": "Review and explicitly accept an option",
                "detail": "Acceptance starts a fresh latest-state revalidation.",
            }
        return {
            "required": False,
            "label": "Submit a charging request",
            "detail": "No verified option is currently available.",
        }

    def _workflow_steps(self, item: ProductRequest) -> list[dict[str, str]]:
        if item.status == "ACTION_PROPOSAL_READY":
            return [
                {"stage": "REVIEW_OPTIONS", "status": "completed"},
                {"stage": "EXPLICIT_ACCEPTANCE", "status": "completed"},
                {"stage": "CHECKING_LATEST_STATE", "status": "completed"},
                {"stage": "VERIFIED_AFTER_REVALIDATION", "status": "completed"},
                {"stage": "ACTION_PROPOSAL_READY", "status": "current"},
            ]
        if item.status == "RECOVERY_REQUIRED":
            return [
                {"stage": "DISRUPTED", "status": "completed"},
                {"stage": "NEW_VERIFIED_ALTERNATIVE", "status": "current"},
                {"stage": "FRESH_ACCEPTANCE_REQUIRED", "status": "next"},
                {"stage": "REVALIDATING", "status": "upcoming"},
                {"stage": "ACTION_PROPOSAL_READY", "status": "upcoming"},
            ]
        return [
            {"stage": "REVIEW_OPTIONS", "status": "current" if item.last_offers else "next"},
            {"stage": "EXPLICIT_ACCEPTANCE", "status": "next"},
            {"stage": "CHECKING_LATEST_STATE", "status": "upcoming"},
            {"stage": "ACTION_PROPOSAL_READY", "status": "upcoming"},
        ]

    def _authority_summary(self, item: ProductRequest) -> dict[str, dict[str, Any]]:
        request_events = [event for event in self.events if event.get("request_id") == item.request_id]
        return {
            "RUNTIME": {
                "available": any(event["source"] == "RUNTIME" for event in request_events),
                "label": "Physical/runtime evidence",
            },
            "VERIFIER": {
                "available": bool(item.last_offers) or any(event["source"] == "VERIFIER" for event in request_events),
                "label": "Verified feasibility evidence",
            },
            "WORKFLOW": {
                "available": any(event["source"] == "WORKFLOW" for event in request_events),
                "label": "Acceptance and revalidation state",
            },
            "AGENT": {
                "available": bool(item.agent_evidence),
                "label": item.agent_summary or "No bounded Agent evidence recorded for this request.",
            },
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
            "assignments": [
                {
                    "request_id": assignment.request_id,
                    "station_id": assignment.station_id,
                    "charger_id": assignment.charger_id,
                    "occupancy_start_minute": assignment.occupancy_start_minute,
                }
                for assignment in proposal.exact_verified_allocation.assignments
            ],
            "charging_slices": [
                {
                    "request_id": charging_slice.request_id,
                    "station_id": charging_slice.station_id,
                    "charger_id": charging_slice.charger_id,
                    "start_minute": charging_slice.start_minute,
                    "end_minute": charging_slice.end_minute,
                    "allocated_power_kw": charging_slice.allocated_power_kw,
                }
                for charging_slice in proposal.exact_verified_allocation.charging_slices
            ],
            "evidence_refs": [
                {
                    "evidence_id": reference.evidence_id,
                    "evidence_kind": reference.evidence_kind.value,
                    "source_version": reference.source_sequence_or_version,
                }
                for reference in proposal.evidence_refs
            ],
            "non_binding": True,
        }

    def _enrich_location_offers(
        self, request_id: str, offers: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        context = self._location_contexts.get(request_id)
        if context is None:
            return offers
        station_by_id = {station.station_id: station for station, _ in context.candidates}
        initial_routes = {route.station_id: route for _, route in context.candidates}
        reroute_routes = {route.station_id: route for route in context.reroute_routes}
        routes = reroute_routes or initial_routes
        for offer in offers:
            station = station_by_id.get(str(offer["station_id"]))
            route = routes.get(str(offer["station_id"]))
            if station is None or route is None:
                continue
            offer["road_distance_km"] = route.road_distance_km
            offer["travel_time_min"] = route.travel_time_min
            offer["routing_source"] = route.routing_source
            offer["connector_provenance"] = station.connector_provenance
            offer["operational_state_provenance"] = "P036_SIMULATED"
            offer["station"] = {
                "name": station.name,
                "address": station.address,
                "latitude": station.latitude,
                "longitude": station.longitude,
                "province_code": station.province_code,
                "site_power_kw": station.site_power_kw,
                "provenance": station.provenance,
            }
        return offers

    def _offer_payload(
        self,
        offer: StationOffer,
        state: AuthoritativeNetworkState,
        *,
        preferred_station_id: str | None = None,
    ) -> dict[str, Any]:
        charger = next(
            (
                item
                for station in state.snapshot.stations
                if station.station.id == offer.station_id
                for item in station.station.chargers
                if item.id == offer.planned_charger_id
            ),
            None,
        )
        profile = self._tariff_provider.profile_for_station(offer.station_id)
        start_minute = min(item.start_minute for item in offer.candidate_charging_slices)
        end_minute = max(item.end_minute for item in offer.candidate_charging_slices)
        tariff = self._tariff_provider.schedule_for_profile(profile, start_minute, end_minute)
        active_tariff = self._tariff_provider.active_for_profile(profile, start_minute)
        evaluation = evaluate_operating_cost(offer.candidate_charging_slices, tariff=tariff)
        payload: dict[str, Any] = {
            "offer_id": f"{offer.station_id}:{state.source_sequence_or_version}",
            "station_id": offer.station_id,
            "status": offer.status.value,
            "travel_minutes": offer.travel_minutes,
            "arrival_minute": offer.arrival_minute,
            "charger_id": offer.planned_charger_id,
            "connector": charger.connector_type.value if charger else None,
            "charger_power_kw": charger.max_power_kw if charger else None,
            "charging_start_minute": offer.charging_start_minute,
            "completion_minute": offer.completion_minute,
            "reason": offer.reason_code.value if offer.reason_code else None,
            "optimization_status": offer.optimization_status.value,
            "verification_status": offer.verification_status.value,
            "highest_proven_stage": offer.highest_proven_stage.value if offer.highest_proven_stage else None,
            "preference": "PREFERRED" if offer.station_id == preferred_station_id else "ALTERNATIVE",
            "source_version": state.source_sequence_or_version,
            "economic": {
                "availability": evaluation.status.value,
                "estimated_procurement_cost": (
                    _format_procurement_cost(evaluation.total_cost) if evaluation.total_cost is not None else None
                ),
                "currency": evaluation.currency,
                "provenance": tariff.provenance.value,
                "tariff_provenance": profile.provenance.value,
                "tariff_profile_id": profile.profile_id,
                "tariff_dataset_version": self._tariff_provider.dataset_version,
                "tariff_profile_version": profile.profile_version,
                "tariff_period_at_start": active_tariff.period,
                "proof_state": "EVIDENCE_ONLY",
                "reason": evaluation.unavailable_reason.value if evaluation.unavailable_reason else None,
            },
        }
        if evaluation and evaluation.total_cost is not None:
            payload["_economic_sort_cost"] = evaluation.total_cost
        return payload

    def _offers_from_result(
        self,
        result: NetworkRecommendationResult,
        state: AuthoritativeNetworkState,
        *,
        preferred_station_id: str | None = None,
    ) -> list[dict[str, Any]]:
        return self._economicize_offers(
            [self._offer_payload(offer, state, preferred_station_id=preferred_station_id) for offer in result.offers]
        )

    def _economicize_offers(self, offers: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Attach M5.1 evidence; preserve canonical order when comparison fails."""
        enriched: list[dict[str, Any]] = []
        for offer in offers:
            enriched.append(dict(offer))
        if all(item["economic"]["availability"] == "EVALUATED" and "_economic_sort_cost" in item for item in enriched):
            enriched.sort(key=lambda item: item["_economic_sort_cost"])
            for rank, item in enumerate(enriched):
                item["economic"]["ranking_applied"] = True
                item["economic"]["economic_rank"] = rank + 1
                item["recommendation_label"] = (
                    "Tiết kiệm nhất"
                    if rank == 0
                    else (
                        "Gần hơn"
                        if item["travel_minutes"] == min(v["travel_minutes"] for v in enriched)
                        else "Chờ ít hơn"
                    )
                )
        else:
            for item in enriched:
                item["economic"]["ranking_applied"] = False
                item["economic"]["economic_rank"] = None
                item["recommendation_label"] = None
        for item in enriched:
            item.pop("_economic_sort_cost", None)
        return enriched

    def _current_offer_explanation(self, item: ProductRequest, utterance: str) -> tuple[str | None, str | None]:
        if not item.last_offers:
            return None, "No current verified offer is available to explain."
        station_id = _station_from_utterance(utterance)
        if station_id is None and len(item.last_offers) > 1:
            return None, "Please identify the exact current station you want explained."
        selected = next(
            (offer for offer in item.last_offers if station_id is None or offer["station_id"] == station_id),
            None,
        )
        if selected is None:
            return None, "That station is not part of the current verified offer set."
        reply = (
            f"{selected['station_id']} is currently VERIFIED_FEASIBLE with {selected['travel_minutes']} minutes travel "
            f"on charger {selected['charger_id']} and completion at minute {selected['completion_minute']}. "
            + (
                f"Estimated electricity procurement cost is {selected['economic']['estimated_procurement_cost']} "
                f"{selected['economic']['currency']} from {selected['economic']['provenance']} evidence. "
                if selected.get("economic", {}).get("availability") == "EVALUATED"
                else "Economic comparison is currently unavailable; no cost was invented. "
            )
            + "This explanation is bound to the currently displayed verified offer."
        )
        return reply, None

    def _reroute_payload(self, result: Any) -> dict[str, Any]:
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

    def _recommendation_payload(
        self, item: ProductRequest, result: Any, offers: list[dict[str, Any]]
    ) -> dict[str, Any]:
        return {
            "request": self.request_payload(item),
            "offers": offers,
            "reply": result.reply.grounded_message.rendered_message if result.reply else None,
            "clarification": result.clarification.question if result.clarification else None,
            "clarification_fields": list(result.clarification.missing_fields) if result.clarification else [],
            "failure_reason": result.failure_reason,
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


def _normalized_copilot_text(value: str) -> str:
    """Normalize bounded Copilot intent phrases without changing evidence authority."""
    decomposed = unicodedata.normalize("NFKD", value.casefold()).replace("đ", "d")
    return "".join(character for character in decomposed if not unicodedata.combining(character))


def _numeric_value(value: str | int | float | tuple[str, ...]) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("expected numeric grounded constraint")
    return float(value)


def _minute_value(value: str | int | float | tuple[str, ...]) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("expected integer minute grounded constraint")
    return value

def _station_from_utterance(utterance: str) -> str | None:
    text = utterance.lower()
    for letter in ("a", "b", "c"):
        if f"station-{letter}" in text or f"station {letter}" in text:
            return f"station-{letter}"
    for letter in ("a", "b", "c"):
        if re.search(rf"station\s*{letter}\b|trạm\s*{letter}\b", text):
            return f"station-{letter}"
    return None

from __future__ import annotations

from datetime import datetime
from typing import Any

from src.domain.charging import ConnectorType
from src.product.demo import ProductDemoService
from src.product.persistence.optimization import OptimizationOutcome


class LocationOptimizationExecutor:
    """Runs the existing verified location workflow from a persisted fact bundle."""

    def __init__(self) -> None:
        self._service: ProductDemoService | None = None

    def _product_service(self) -> ProductDemoService:
        # A worker reuses the service so the bounded OSRM evidence cache also
        # survives across jobs handled by that worker process.
        if self._service is None:
            self._service = ProductDemoService(clock_mode="realtime")
        return self._service

    def __call__(self, snapshot: dict[str, Any], request_id: str) -> OptimizationOutcome:
        request = next(
            (item for item in snapshot.get("requests", ()) if item.get("request_id") == request_id),
            None,
        )
        canonical = request.get("constraints") if request else None
        if not canonical:
            return OptimizationOutcome(
                request_status="CLARIFICATION_REQUIRED",
                solver_metadata={
                    "executor": "location-optimizer-v1",
                    "reason": "LOCATION_AND_CHARGING_CONSTRAINTS_REQUIRED",
                },
            )
        deadline = datetime.fromisoformat(str(canonical["energy_deadline_at"]))
        service = self._product_service()
        try:
            result = service.recommend_location(
                request_id,
                latitude=float(canonical["latitude"]),
                longitude=float(canonical["longitude"]),
                connector_type=ConnectorType(canonical["connector_type"]),
                required_energy_kwh=float(canonical["required_energy_kwh"]),
                max_power_kw=float(canonical["max_power_kw"]),
                energy_deadline_at=deadline,
                candidate_limit=int(canonical.get("candidate_limit", 10)),
            )
        except ValueError as error:
            if "deadline" not in str(error).casefold():
                raise
            return OptimizationOutcome(
                request_status="CLARIFICATION_REQUIRED",
                solver_metadata={
                    "executor": "location-optimizer-v1",
                    "reason": "DEADLINE_MUST_BE_IN_THE_FUTURE",
                },
            )
        raw_offers = tuple(dict(offer) for offer in result.get("offers", ()))
        denominator = len(snapshot.get("requests", ()))
        policy_results = _same_snapshot_policy_results(
            raw_offers,
            request_id=request_id,
            request_denominator=denominator,
            runtime_source=str((snapshot.get("runtime") or {}).get("source") or "UNAVAILABLE"),
        )
        selection = dict(request.get("selection_intent") or {})
        selected_station_id = selection.get("station_id")
        selected_offer = next(
            (offer for offer in raw_offers if offer.get("station_id") == selected_station_id),
            None,
        )
        offers = raw_offers
        selection_validation = None
        request_status = "OPTIONS_AVAILABLE" if offers else "NO_FEASIBLE_OPTION"
        if selected_station_id:
            selection_validation = {
                "station_id": selected_station_id,
                "status": "PASS" if selected_offer else "REQUIRES_REVIEW",
                "network_snapshot_version": snapshot.get("station_catalog_version"),
            }
            if selected_offer:
                offers = (selected_offer, *(offer for offer in raw_offers if offer is not selected_offer))
                request_status = "SELECTION_REVALIDATED"
            else:
                request_status = "SELECTION_REQUIRES_REVIEW"
        return OptimizationOutcome(
            offers=offers,
            policy_results=policy_results,
            request_status=request_status,
            artifacts={
                "policy_comparison": list(policy_results),
                **({"selection_validation": selection_validation} if selection_validation else {}),
                "location_result": {
                    "evaluation_mode": result.get("evaluation_mode"),
                    "candidate_count": result.get("candidate_count", 0),
                    "candidates": list(result.get("candidates", ())),
                    "driver_location": dict(result.get("driver_location") or {}),
                    "diagnostics": list(result.get("diagnostics", ())),
                }
            },
            solver_metadata={
                "executor": "location-optimizer-v1",
                "evaluation_mode": result.get("evaluation_mode"),
                "candidate_count": result.get("candidate_count", 0),
                "routing_source": next(
                    (item.get("routing_source") for item in result.get("candidates", ()) if item.get("routing_source")),
                    None,
                ),
                "station_catalog_version": snapshot.get("station_catalog_version"),
            },
        )


def _same_snapshot_policy_results(
    offers: tuple[dict[str, Any], ...],
    *,
    request_id: str,
    request_denominator: int,
    runtime_source: str,
) -> tuple[dict[str, Any], ...]:
    verified = tuple(offer for offer in offers if offer.get("status") == "VERIFIED_FEASIBLE")

    def result(policy_id: str, selected: dict[str, Any] | None, *, unavailable_reason: str | None = None) -> dict[str, Any]:
        metrics: dict[str, Any] = {
            "comparison_scope": "TARGET_REQUEST_VERIFIED_SET",
            "comparison_status": "EVALUATED" if selected else "UNAVAILABLE",
            "target_request_id": request_id,
            "target_request_offer_count": len(offers),
            "target_request_verified_offer_count": len(verified),
        }
        if selected:
            economic = selected.get("economic") or {}
            metrics.update(
                {
                    "selected_station_id": selected.get("station_id"),
                    "travel_time_min": selected.get("travel_time_min", selected.get("travel_minutes")),
                    "completion_minute": selected.get("completion_minute"),
                    "estimated_cost_vnd": economic.get("estimated_procurement_cost"),
                }
            )
        if unavailable_reason:
            metrics["unavailable_reason"] = unavailable_reason
        return {
            "policy_id": policy_id,
            "policy_version": "live-request-v1",
            "request_denominator": request_denominator,
            "metrics": metrics,
        }

    p036 = verified[0] if verified else None
    nearest = min(
        verified,
        key=lambda item: (
            float(item.get("road_distance_km") or float("inf")),
            str(item.get("station_id") or ""),
        ),
        default=None,
    )
    earliest = min(
        verified,
        key=lambda item: (
            int(item.get("completion_minute") or 10**9),
            int(item.get("travel_time_min", item.get("travel_minutes")) or 10**9),
            str(item.get("station_id") or ""),
        ),
        default=None,
    )
    return (
        result("P036", p036),
        result("NEAREST_STATION", nearest),
        result(
            "LEAST_LOADED",
            None,
            unavailable_reason=f"RUNTIME_LOAD_SOURCE_{runtime_source}",
        ),
        result("EARLIEST_COMPLETION", earliest),
    )

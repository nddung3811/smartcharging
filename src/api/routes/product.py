import os
from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException, Query

from src.api.routes.product_v2 import require_operator
from src.api.schemas.product import (
    AcceptRequest,
    ChargingAdmissionRequest,
    ChargingObservationRequest,
    ChatRequest,
    DemoControlRequest,
    LocationRecommendationRequest,
    VehicleRequestDerivation,
)
from src.product.demo import ProductChargingError, ProductDemoService
from src.product.scenario_center import scenario_catalog, scenario_snapshot

service = ProductDemoService(clock_mode=os.getenv("P036_CLOCK_MODE", "realtime"))
router = APIRouter(prefix="/api/product", tags=["product-mvp"])


@router.get("/snapshot")
def snapshot() -> dict:
    return service.snapshot()


@router.get("/vehicles")
def list_vehicles() -> dict:
    return service.list_vehicles()


@router.get("/stations/search")
def search_station_locations(q: str = Query(min_length=1, max_length=120), limit: int = Query(8, ge=1, le=10)) -> dict:
    return service.search_station_locations(q, limit)


@router.post("/vehicles/derive-request")
def derive_vehicle_request(request: VehicleRequestDerivation) -> dict:
    try:
        return service.derive_vehicle_request(**request.model_dump())
    except (KeyError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/vehicles/{vehicle_id}")
def get_vehicle(vehicle_id: str) -> dict:
    try:
        return service.get_vehicle(vehicle_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/driver/chat")
def driver_chat(request: ChatRequest) -> dict:
    try:
        return service.recommend(request.request_id, request.utterance)
    except ProductChargingError as error:
        raise HTTPException(status_code=409, detail=error.code) from error


@router.post("/driver/location-recommendations")
def driver_location_recommendations(request: LocationRecommendationRequest) -> dict:
    try:
        return service.recommend_location(**request.model_dump())
    except ValueError as error:
        detail = str(error)
        if detail == "road routing provider is not configured":
            detail = "Chưa cấu hình dịch vụ tính đường đi; chưa thể xác minh khoảng cách và thời gian di chuyển."
        elif detail.startswith("road routing failed"):
            detail = "Không thể tính đường đi lúc này; chưa có khoảng cách giả nào được sử dụng."
        raise HTTPException(status_code=409, detail=detail) from error


@router.post("/driver/requests/{request_id}/accept")
def driver_accept(request_id: str, request: AcceptRequest) -> dict:
    try:
        return service.accept(request_id, request.utterance)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/driver/requests/{request_id}/charging")
def driver_charging_state(request_id: str) -> dict:
    return _charging_read(request_id)


@router.post("/driver/requests/{request_id}/charging/admit")
def driver_charging_admit(request_id: str, request: ChargingAdmissionRequest) -> dict:
    return _charging_action(service.admit_charging, request_id, **request.model_dump())


@router.post("/driver/requests/{request_id}/charging/connect")
def driver_charging_connect(request_id: str, request: ChargingObservationRequest) -> dict:
    return _charging_action(service.connect_charging, request_id, **request.model_dump())


@router.post("/driver/requests/{request_id}/charging/observation")
def driver_charging_observation(request_id: str, request: ChargingObservationRequest) -> dict:
    return _charging_action(service.observe_charging, request_id, **request.model_dump())


@router.post("/driver/requests/{request_id}/charging/depart")
def driver_charging_depart(request_id: str, request: ChargingObservationRequest) -> dict:
    return _charging_action(service.depart_charging, request_id, **request.model_dump())


@router.post("/driver/requests/{request_id}/charging/fault")
def driver_charging_fault(request_id: str, request: ChargingObservationRequest) -> dict:
    return _charging_action(service.fault_charging, request_id, **request.model_dump())


@router.post("/demo/control")
def demo_control(request: DemoControlRequest) -> dict:
    if os.getenv("APP_ENV", "development").strip().lower() == "production":
        raise HTTPException(status_code=403, detail="legacy demo controls are disabled in production")
    if request.action == "reset":
        service.reset()
    else:
        try:
            service.inject_fault()
        except ProductChargingError as error:
            raise HTTPException(status_code=409, detail=error.code) from error
    return service.snapshot()


@router.post("/operator/copilot", dependencies=[Depends(require_operator)])
def operator_copilot(request: ChatRequest) -> dict:
    return service.copilot(request.request_id, request.utterance)


@router.get("/operator/requests/{request_id}/charging", dependencies=[Depends(require_operator)])
def operator_charging_state(request_id: str) -> dict:
    return _charging_read(request_id)


@router.get("/comparison")
def comparison() -> dict:
    return service.comparison()


@router.get("/demo/scenarios")
def demo_scenarios() -> dict:
    return scenario_catalog()


@router.get("/demo/scenarios/{scenario_id}")
def demo_scenario(scenario_id: str, step: int = Query(0, ge=0, le=20)) -> dict:
    try:
        return scenario_snapshot(scenario_id, step)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


def _charging_read(request_id: str) -> dict:
    try:
        return service.charging_state(request_id)
    except ProductChargingError as error:
        raise HTTPException(status_code=404, detail=error.code) from error


def _charging_action(action: Callable[..., dict], request_id: str, **values: object) -> dict:
    try:
        return action(request_id, **values)
    except ProductChargingError as error:
        raise HTTPException(status_code=409, detail=error.code) from error

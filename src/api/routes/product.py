from collections.abc import Callable

from fastapi import APIRouter, HTTPException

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

service = ProductDemoService()
router = APIRouter(prefix="/api/product", tags=["product-mvp"])


@router.get("/snapshot")
def snapshot() -> dict:
    return service.snapshot()


@router.get("/vehicles")
def list_vehicles() -> dict:
    return service.list_vehicles()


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
        raise HTTPException(status_code=409, detail=str(error)) from error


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
    if request.action == "reset":
        service.reset()
    else:
        try:
            service.inject_fault()
        except ProductChargingError as error:
            raise HTTPException(status_code=409, detail=error.code) from error
    return service.snapshot()


@router.post("/operator/copilot")
def operator_copilot(request: ChatRequest) -> dict:
    return service.copilot(request.request_id, request.utterance)


@router.get("/operator/requests/{request_id}/charging")
def operator_charging_state(request_id: str) -> dict:
    return _charging_read(request_id)


@router.get("/comparison")
def comparison() -> dict:
    return service.comparison()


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

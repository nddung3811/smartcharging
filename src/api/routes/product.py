from fastapi import APIRouter, HTTPException

from src.api.schemas.product import (
    AcceptRequest,
    ChatRequest,
    DemoControlRequest,
    LocationRecommendationRequest,
    VehicleRequestDerivation,
)
from src.product.demo import ProductDemoService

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
    return service.recommend(request.request_id, request.utterance)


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


@router.post("/demo/control")
def demo_control(request: DemoControlRequest) -> dict:
    if request.action == "reset":
        service.reset()
    else:
        service.inject_fault()
    return service.snapshot()


@router.post("/operator/copilot")
def operator_copilot(request: ChatRequest) -> dict:
    return service.copilot(request.request_id, request.utterance)


@router.get("/comparison")
def comparison() -> dict:
    return service.comparison()

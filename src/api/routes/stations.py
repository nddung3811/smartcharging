import uuid
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query, status

from src.api.deps import CurrentUser, DatabaseSession, OperatorUser
from src.schemas.station import (
    NearbyStationResponse,
    StationForecastResponse,
    StationProvisionCreate,
    StationResponse,
    StationUpdate,
)
from src.services.station import StationService
from src.services.station_forecast import StationForecastService, model_metadata

router = APIRouter(prefix="/stations", tags=["Charging Stations"])


@router.get("", response_model=list[StationResponse])
async def list_stations(
    db: DatabaseSession, current_user: CurrentUser, active_only: bool = True
):
    return [
        StationResponse.model_validate(item)
        for item in await StationService(db).list_stations(active_only=active_only)
    ]


@router.get("/nearby", response_model=list[NearbyStationResponse])
async def nearby_stations(
    db: DatabaseSession,
    current_user: CurrentUser,
    latitude: Decimal = Query(ge=-90, le=90),
    longitude: Decimal = Query(ge=-180, le=180),
    radius_km: Decimal = Query(default=Decimal("20"), gt=0, le=200),
    limit: int = Query(default=24, ge=1, le=24),
):
    results = await StationService(db).nearby(
        latitude,
        longitude,
        radius_km,
        limit=limit,
    )
    payload = []
    for station, straight_line, route in results:
        item = StationResponse.model_validate(station).model_dump()
        item.update(
            straight_line_distance_km=straight_line,
            route_distance_km=route.distance_km,
            route_duration_minutes=route.duration_minutes,
            route_source=route.source,
            route_reason_code=route.reason_code,
        )
        payload.append(NearbyStationResponse.model_validate(item))
    return payload


@router.post("", response_model=StationResponse, status_code=status.HTTP_201_CREATED)
async def provision_station(
    payload: StationProvisionCreate, db: DatabaseSession, operator: OperatorUser
):
    return StationResponse.model_validate(await StationService(db).provision(payload))


@router.get("/{station_id}", response_model=StationResponse)
async def get_station(station_id: uuid.UUID, db: DatabaseSession, current_user: CurrentUser):
    return StationResponse.model_validate(await StationService(db).get(station_id))


@router.get("/{station_id}/forecast", response_model=StationForecastResponse)
async def station_forecast(
    station_id: uuid.UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
    # Mặc định 30 phút; frontend truyền thẳng ETA thật từ Mapbox vào đây.
    lead_minutes: int = Query(default=30, ge=0, le=180),
):
    """Dự báo trạm còn chỗ không tại thời điểm tài xế tới nơi.

    Chỉ đọc trạng thái cổng hiện tại, không thay đổi gì trong hệ thống.
    """

    try:
        result, busy = await StationForecastService(db).forecast(
            station_id, lead_minutes
        )
    except (FileNotFoundError, ModuleNotFoundError, ValueError) as exc:
        # Thiếu bundle, thiếu thư viện, hoặc bundle sai phiên bản. Trả lỗi rõ
        # ràng thay vì 500 trần: phần còn lại của popup trạm vẫn dùng được, và
        # người vận hành đọc log biết ngay phải làm gì.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Chưa sẵn sàng dự báo: {exc}",
        ) from exc
    return StationForecastResponse(
        station_id=station_id,
        capacity=result.capacity,
        busy_now=busy,
        free_now=result.capacity - busy,
        lead_minutes=result.lead_minutes,
        predicted_busy=round(result.predicted_busy, 2),
        predicted_free=round(result.predicted_free, 2),
        busy_low=round(result.busy_low, 2),
        busy_high=round(result.busy_high, 2),
        probability_free=round(result.probability_free, 4),
        label=result.label,
        level=result.level,
        trend_available=result.trend_available,
        data_provenance=model_metadata().get("ghi_chu", ""),
    )


@router.patch("/{station_id}", response_model=StationResponse)
async def update_station(
    station_id: uuid.UUID, payload: StationUpdate, db: DatabaseSession, operator: OperatorUser
):
    return StationResponse.model_validate(await StationService(db).update(station_id, payload))


@router.delete("/{station_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_station(
    station_id: uuid.UUID, db: DatabaseSession, operator: OperatorUser
) -> None:
    await StationService(db).delete(station_id)

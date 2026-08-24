"""Test tích hợp cho bối cảnh trạm mà adapter nạp từ PostgreSQL.

Phần này không thể kiểm bằng unit test: nó là truy vấn SQL thật gom lịch đã
cam kết thành ``StationOccupancy`` và đọc trần công suất thật của trạm.

Chạy ở đâu:

* CI đã có service ``postgres:17-alpine`` và chạy ``alembic upgrade head``
  trước ``pytest``, nên test này chạy thật trên mọi pull request.
* Local: bật service Postgres có sẵn của dự án rồi chạy migration::

      docker compose up -d postgres
      alembic upgrade head

Không kết nối được thì test tự skip chứ không làm đỏ bộ test.

Catalog (``vehicle_models``, ``charger_types``) do migration
``d4f6a8b1c2e3_replace_legacy_with_network_domain`` seed sẵn, nên test dùng
lại chứ không tạo mới.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.config import settings
from src.db.models.charger import (
    Charger,
    ChargerConnector,
    ConnectorType,
)
from src.db.models.charging_request import ChargingRequest
from src.db.models.charging_schedule import ChargingSchedule, ChargingScheduleStatus
from src.db.models.schedule_slot import ScheduleSlot
from src.db.models.station import ChargingStation, StationStatus
from src.db.models.user import User
from src.db.models.vehicle import Vehicle
from src.optimization.adapter import PostgreSQLOptimizationAdapter

# Seed sẵn bởi migration d4f6a8b1c2e3.
VF8_ECO_MODEL_ID = uuid.UUID("00000000-0000-4000-8000-000000000107")
CHARGER_TYPE_DC_60_ID = uuid.UUID("00000000-0000-4000-8000-000000000203")

MARKER = "milp-bridge-itest"


def _aware(moment: datetime) -> datetime:
    return moment.replace(tzinfo=timezone.utc)


@pytest_asyncio.fixture
async def db_session():
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with factory() as probe:
            await probe.execute(select(ChargingStation.id).limit(1))
    except SQLAlchemyError as exc:  # pragma: no cover - phụ thuộc môi trường
        await engine.dispose()
        pytest.skip(f"Không có PostgreSQL đã migrate: {exc.__class__.__name__}")
    session = factory()
    try:
        yield session
    finally:
        await session.rollback()
        await _cleanup(session)
        await session.close()
        await engine.dispose()


async def _cleanup(session: AsyncSession) -> None:
    """Xoá đúng dữ liệu test này, không đụng dữ liệu khác trong database."""

    station_ids = (
        await session.scalars(
            select(ChargingStation.id).where(ChargingStation.code.like(f"{MARKER}%"))
        )
    ).all()
    if station_ids:
        schedule_ids = (
            await session.scalars(
                select(ChargingSchedule.id).where(
                    ChargingSchedule.station_id.in_(station_ids)
                )
            )
        ).all()
        if schedule_ids:
            await session.execute(
                delete(ScheduleSlot).where(ScheduleSlot.schedule_id.in_(schedule_ids))
            )
            await session.execute(
                delete(ChargingSchedule).where(ChargingSchedule.id.in_(schedule_ids))
            )
        charger_ids = (
            await session.scalars(
                select(Charger.id).where(Charger.station_id.in_(station_ids))
            )
        ).all()
        if charger_ids:
            await session.execute(
                delete(ChargerConnector).where(
                    ChargerConnector.charger_id.in_(charger_ids)
                )
            )
            await session.execute(delete(Charger).where(Charger.id.in_(charger_ids)))
        await session.execute(
            delete(ChargingStation).where(ChargingStation.id.in_(station_ids))
        )
    user_ids = (
        await session.scalars(select(User.id).where(User.email.like(f"{MARKER}%")))
    ).all()
    if user_ids:
        request_ids = (
            await session.scalars(
                select(ChargingRequest.id).where(ChargingRequest.user_id.in_(user_ids))
            )
        ).all()
        if request_ids:
            await session.execute(
                delete(ChargingRequest).where(ChargingRequest.id.in_(request_ids))
            )
        await session.execute(delete(Vehicle).where(Vehicle.user_id.in_(user_ids)))
        await session.execute(delete(User).where(User.id.in_(user_ids)))
    await session.commit()


async def _seed(
    session: AsyncSession,
    *,
    grid_power_limit_kw: Decimal,
    reserved_power_kw: Decimal,
) -> dict[str, object]:
    await _cleanup(session)
    now = _aware(datetime.utcnow()).replace(second=0, microsecond=0)
    start = now + timedelta(minutes=10)
    departure = start + timedelta(hours=4)

    station = ChargingStation(
        id=uuid.uuid4(),
        code=f"{MARKER}-A",
        name="Tram kiem thu MILP",
        latitude=Decimal("21.028511"),
        longitude=Decimal("105.804817"),
        grid_power_limit_kw=grid_power_limit_kw,
        reserved_power_kw=reserved_power_kw,
        # Mặc định của model là DRAFT, mà adapter chỉ lấy trạm ACTIVE.
        status=StationStatus.ACTIVE,
    )
    charger = Charger(
        id=uuid.uuid4(),
        station_id=station.id,
        charger_type_id=CHARGER_TYPE_DC_60_ID,
        code=f"{MARKER}-C1",
        max_power_kw=Decimal("60"),
        connector_type=ConnectorType.CCS2,
    )
    connector = ChargerConnector(
        id=uuid.uuid4(),
        charger_id=charger.id,
        connector_number=1,
        connector_type=ConnectorType.CCS2,
        max_power_kw=Decimal("60"),
    )
    user = User(
        id=uuid.uuid4(),
        email=f"{MARKER}-{uuid.uuid4().hex[:8]}@example.com",
        password_hash="x",
    )
    vehicle = Vehicle(
        id=uuid.uuid4(),
        user_id=user.id,
        vehicle_model_id=VF8_ECO_MODEL_ID,
        battery_capacity_kwh=Decimal("87.70"),
        max_charging_power_kw=Decimal("150"),
        connector_type=ConnectorType.CCS2,
        charging_efficiency=Decimal("0.9"),
    )
    target = ChargingRequest(
        id=uuid.uuid4(),
        user_id=user.id,
        vehicle_id=vehicle.id,
        current_soc=Decimal("20"),
        target_soc=Decimal("80"),
        earliest_start_time=start,
        departure_time=departure,
    )
    neighbour = ChargingRequest(
        id=uuid.uuid4(),
        user_id=user.id,
        vehicle_id=vehicle.id,
        current_soc=Decimal("30"),
        target_soc=Decimal("90"),
        earliest_start_time=start,
        departure_time=departure,
    )
    session.add_all([station, charger, connector, user, vehicle, target, neighbour])
    await session.flush()

    # Lịch của hàng xóm đã CONFIRMED: chiếm 60 kW trong 2 giờ đầu.
    schedule = ChargingSchedule(
        id=uuid.uuid4(),
        request_id=neighbour.id,
        charger_id=charger.id,
        station_id=station.id,
        connector_id=connector.id,
        planned_start_time=start,
        planned_end_time=start + timedelta(hours=2),
        expected_energy_kwh=Decimal("120"),
        expected_final_soc=Decimal("90"),
        status=ChargingScheduleStatus.CONFIRMED,
    )
    session.add(schedule)
    await session.flush()
    session.add_all(
        [
            ScheduleSlot(
                schedule_id=schedule.id,
                start_time=start + timedelta(hours=index),
                end_time=start + timedelta(hours=index + 1),
                planned_power_kw=Decimal("60"),
                planned_energy_kwh=Decimal("60"),
                sequence_number=index + 1,
            )
            for index in range(2)
        ]
    )
    await session.commit()
    return {
        "station_id": station.id,
        "connector_id": connector.id,
        "charger_id": charger.id,
        "target_request_id": target.id,
        "neighbour_request_id": neighbour.id,
    }


@pytest.mark.asyncio
async def test_adapter_loads_real_site_power_cap(db_session: AsyncSession):
    seeded = await _seed(
        db_session, grid_power_limit_kw=Decimal("120"), reserved_power_kw=Decimal("20")
    )
    adapter = PostgreSQLOptimizationAdapter(db_session)
    request = await adapter.build_optimization_request(seeded["target_request_id"])

    matching = [
        item
        for item in request.station_capacities
        if item.station_id == seeded["station_id"]
    ]
    assert len(matching) == 1
    capacity = matching[0]
    assert capacity.site_power_cap_kw == Decimal("120.00")
    assert capacity.reserved_power_kw == Decimal("20.00")
    # Trần khả dụng phải trừ phần công suất đã giữ lại cho phụ tải khác.
    assert capacity.usable_power_kw == Decimal("100.00")


@pytest.mark.asyncio
async def test_adapter_reports_committed_schedule_as_occupancy(
    db_session: AsyncSession,
):
    seeded = await _seed(
        db_session, grid_power_limit_kw=Decimal("120"), reserved_power_kw=Decimal("0")
    )
    adapter = PostgreSQLOptimizationAdapter(db_session)
    request = await adapter.build_optimization_request(seeded["target_request_id"])

    occupancy = [
        item
        for item in request.station_occupancy
        if item.station_id == seeded["station_id"]
    ]
    assert len(occupancy) == 1
    entry = occupancy[0]
    assert entry.request_id == seeded["neighbour_request_id"]
    assert entry.connector_id == seeded["connector_id"]
    assert entry.connector_type == ConnectorType.CCS2.value
    # Hai slot 60 kWh nằm trong cửa sổ quy hoạch.
    assert entry.remaining_energy_kwh == Decimal("120.000")
    assert entry.max_power_kw == Decimal("60.00")
    # Lịch mới CONFIRMED chứ chưa ACTIVE nên chưa coi là đang cắm sạc.
    assert entry.is_charging_now is False


@pytest.mark.asyncio
async def test_adapter_excludes_the_request_being_optimized(db_session: AsyncSession):
    seeded = await _seed(
        db_session, grid_power_limit_kw=Decimal("120"), reserved_power_kw=Decimal("0")
    )
    adapter = PostgreSQLOptimizationAdapter(db_session)
    request = await adapter.build_optimization_request(seeded["target_request_id"])

    assert all(
        item.request_id != seeded["target_request_id"]
        for item in request.station_occupancy
    )


@pytest.mark.asyncio
async def test_proposed_schedule_is_not_counted_as_occupancy(db_session: AsyncSession):
    seeded = await _seed(
        db_session, grid_power_limit_kw=Decimal("120"), reserved_power_kw=Decimal("0")
    )
    schedule = await db_session.scalar(
        select(ChargingSchedule).where(
            ChargingSchedule.request_id == seeded["neighbour_request_id"]
        )
    )
    assert schedule is not None
    schedule.status = ChargingScheduleStatus.PROPOSED
    await db_session.commit()

    adapter = PostgreSQLOptimizationAdapter(db_session)
    request = await adapter.build_optimization_request(seeded["target_request_id"])
    # Lịch chưa được xác nhận thì chưa giữ chỗ, không được trừ vào công suất.
    # Lọc theo trạm để test không phụ thuộc dữ liệu khác có sẵn trong database.
    assert [
        item
        for item in request.station_occupancy
        if item.station_id == seeded["station_id"]
    ] == []

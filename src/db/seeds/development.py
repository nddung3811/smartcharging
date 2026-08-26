"""Seed dữ liệu phát triển: tài khoản, xe và mạng lưới trạm sạc tại Hà Nội.

Trước đây file này rỗng và không được gọi ở đâu, nên một deployment mới chỉ có
đúng một trạm ``LEGACY-SITE`` do migration tạo ra. Bản đồ trống, không bấm thử
được gì. Toàn bộ dữ liệu demo trong ``eval/results/report.md`` là nhập tay nên
không tái tạo được từ repository.

Seed dùng lại chính service layer (``StationService.provision``,
``UserService.create``, ``VehicleService.create``) chứ không INSERT thẳng, để
dữ liệu sinh ra giống hệt dữ liệu do operator tạo qua UI.

Chạy::

    python -m src.db.seeds.development

Idempotent: chạy nhiều lần không tạo trùng. Ba tài khoản demo luôn được đồng bộ
về đúng vai trò và đặt lại mật khẩu chuẩn, kể cả khi deployment cũ đã có sẵn
email đó với vai trò khác.

Toạ độ lấy theo các địa điểm có thật ở Hà Nội. Số lượng và loại trụ là giả
định hợp lý cho môi trường phát triển, KHÔNG phải cấu hình thật của VinFast.
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from decimal import Decimal

from sqlalchemy import select

from src.core.event_loop import ensure_psycopg_event_loop_policy
from src.db.models.station import ChargingStation, StationStatus
from src.db.models.user import User, UserRole
from src.db.models.vehicle import Vehicle
from src.models.schemas.station import ChargerMixItem, StationProvisionCreate
from src.models.schemas.user import UserCreate
from src.models.schemas.vehicle import VehicleCreate

# Do migration d4f6a8b1c2e3 seed sẵn.
CHARGER_TYPE_DC_250 = uuid.UUID("00000000-0000-4000-8000-000000000201")
CHARGER_TYPE_DC_150 = uuid.UUID("00000000-0000-4000-8000-000000000202")
CHARGER_TYPE_DC_60 = uuid.UUID("00000000-0000-4000-8000-000000000203")
VEHICLE_MODEL_VF8_ECO = uuid.UUID("00000000-0000-4000-8000-000000000107")
VEHICLE_MODEL_VF5 = uuid.UUID("00000000-0000-4000-8000-000000000102")

DEV_PASSWORD = "Password123!"

ACCOUNTS = (
    ("admin@example.com", "Quản trị hệ thống", UserRole.ADMIN),
    ("operator@example.com", "Vận hành trạm", UserRole.OPERATOR),
    ("resident@example.com", "Cư dân Demo", UserRole.RESIDENT),
)

# (code, tên, địa chỉ, vĩ độ, kinh độ, trần lưới kW, công suất giữ lại kW, mix trụ)
STATIONS: tuple[tuple[str, str, str, str, str, str, str, tuple[tuple[uuid.UUID, int], ...]], ...] = (
    (
        "VHTL1", "Vinhomes Thăng Long", "Đại lộ Thăng Long, An Khánh, Hoài Đức, Hà Nội",
        "21.013240", "105.733620", "360", "40",
        ((CHARGER_TYPE_DC_60, 3), (CHARGER_TYPE_DC_150, 1)),
    ),
    (
        "VHSC1", "Vinhomes Smart City", "Tây Mỗ, Nam Từ Liêm, Hà Nội",
        "21.007560", "105.746820", "500", "50",
        ((CHARGER_TYPE_DC_60, 2), (CHARGER_TYPE_DC_150, 2)),
    ),
    (
        "VHOP1", "Vinhomes Ocean Park", "Đa Tốn, Gia Lâm, Hà Nội",
        "20.996390", "105.936080", "600", "60",
        ((CHARGER_TYPE_DC_150, 2), (CHARGER_TYPE_DC_250, 1)),
    ),
    (
        "VHTC1", "Vinhomes Times City", "458 Minh Khai, Hai Bà Trưng, Hà Nội",
        "20.994700", "105.867300", "300", "30",
        ((CHARGER_TYPE_DC_60, 4),),
    ),
    (
        "VCRH1", "Vincom Royal City", "72A Nguyễn Trãi, Thanh Xuân, Hà Nội",
        "21.002400", "105.815800", "240", "20",
        ((CHARGER_TYPE_DC_60, 2), (CHARGER_TYPE_DC_150, 1)),
    ),
    (
        "AEHD1", "AEON Mall Hà Đông", "Dương Nội, Hà Đông, Hà Nội",
        "20.982900", "105.752800", "180", "20",
        ((CHARGER_TYPE_DC_60, 3),),
    ),
    (
        "NIBA1", "Sân bay Nội Bài - Nhà xe P2", "Phú Minh, Sóc Sơn, Hà Nội",
        "21.216700", "105.799400", "750", "50",
        ((CHARGER_TYPE_DC_250, 2), (CHARGER_TYPE_DC_150, 2)),
    ),
    (
        "GLXA1", "Cổng Geleximco A", "Lê Trọng Tấn, Dương Nội, Hà Đông, Hà Nội",
        # Trạm nhỏ, trần lưới thấp hơn tổng công suất danh định của trụ:
        # dùng để thử cửa kiểm nhận MILP (2 x 60 kW = 120 kW > 90 kW).
        "20.996100", "105.744500", "90", "10",
        ((CHARGER_TYPE_DC_60, 2),),
    ),
)


async def seed() -> None:
    # Import muộn để module này nạp được mà chưa cần database.
    from src.core.database import AsyncSessionLocal
    from src.core.security import hash_password
    from src.services.station import StationService
    from src.services.user import UserService
    from src.services.vehicle import VehicleService

    async with AsyncSessionLocal() as session:
        # services.base.transaction() THAM GIA transaction sẵn có chứ không tự
        # commit — trong ứng dụng, get_db() commit ở cuối mỗi request. Script
        # phải tự đóng vai trò đó, nếu không mọi thứ bị rollback khi đóng
        # session và seed chạy xong nhưng database vẫn trống.
        users = await _seed_accounts(session, UserService(session, hash_password))
        await session.commit()
        await _seed_vehicles(session, VehicleService(session), users["resident"])
        await session.commit()
        await _seed_stations(session, StationService(session))
        await session.commit()
        print("Seed xong.")
        print(f"  Tài khoản: {', '.join(email for email, _, _ in ACCOUNTS)}")
        print(f"  Mật khẩu chung: {DEV_PASSWORD}")


async def _seed_accounts(session, service) -> dict[str, User]:
    created: dict[str, User] = {}
    for email, full_name, role in ACCOUNTS:
        existing = await session.scalar(select(User).where(User.email == email))
        if existing is not None:
            # Đồng bộ tài khoản demo có sẵn về đúng vai trò và mật khẩu chuẩn.
            # Một deployment cũ có thể đã có sẵn email này với vai trò khác và
            # mật khẩu không rõ (ví dụ operator@example.com từng là resident),
            # khiến phần demo đăng nhập theo vai trò không dùng được. Đặt lại để
            # ba tài khoản demo luôn đăng nhập được bằng DEV_PASSWORD.
            existing.role = role
            existing.full_name = full_name
            existing.is_active = True
            existing.password_hash = service.password_hasher(DEV_PASSWORD)
            created[role.value] = existing
            print(f"  [đồng bộ] {email} → {role.value}, đặt lại mật khẩu chuẩn")
            continue
        user = await service.create(
            UserCreate(
                email=email, password=DEV_PASSWORD, full_name=full_name, role=role
            )
        )
        created[role.value] = user
        print(f"  [tạo] tài khoản {email} ({role.value})")
    return created


async def _seed_vehicles(session, service, resident: User) -> None:
    # Migration c5e7a9b1d3f4 đã bỏ default_target_soc và note khỏi xe; schema
    # VehicleCreate dùng extra="forbid" nên chỉ được truyền đúng hai trường.
    wanted = (
        (VEHICLE_MODEL_VF8_ECO, "30E-88888"),
        (VEHICLE_MODEL_VF5, "30A-55555"),
    )
    for model_id, plate in wanted:
        existing = await session.scalar(
            select(Vehicle).where(
                Vehicle.user_id == resident.id, Vehicle.license_plate == plate
            )
        )
        if existing is not None:
            print(f"  [bỏ qua] xe {plate} đã tồn tại")
            continue
        await service.create(
            resident.id,
            VehicleCreate(vehicle_model_id=model_id, license_plate=plate),
        )
        print(f"  [tạo] xe {plate}")


async def _seed_stations(session, service) -> None:
    for (
        code,
        name,
        address,
        latitude,
        longitude,
        grid_limit,
        reserved,
        mix,
    ) in STATIONS:
        existing = await session.scalar(
            select(ChargingStation).where(ChargingStation.code == code)
        )
        if existing is not None:
            print(f"  [bỏ qua] trạm {code} đã tồn tại")
            continue
        await service.provision(
            StationProvisionCreate(
                code=code,
                name=name,
                address=address,
                latitude=Decimal(latitude),
                longitude=Decimal(longitude),
                grid_power_limit_kw=Decimal(grid_limit),
                reserved_power_kw=Decimal(reserved),
                charger_mix=[
                    ChargerMixItem(charger_type_id=type_id, quantity=quantity)
                    for type_id, quantity in mix
                ],
                # Trạm phải ACTIVE thì optimizer và bản đồ mới nhìn thấy.
                status=StationStatus.ACTIVE,
            )
        )
        total = sum(quantity for _, quantity in mix)
        print(f"  [tạo] trạm {code} - {name} ({total} trụ)")


def main() -> None:
    # Console Windows mặc định là cp1252, không in được tiếng Việt và sẽ ném
    # UnicodeEncodeError giữa chừng. Ép UTF-8 tại điểm vào để script chạy được
    # trên máy của cả đội.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
    ensure_psycopg_event_loop_policy()
    asyncio.run(seed())


if __name__ == "__main__":
    main()

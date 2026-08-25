"""Ghép mô hình dự báo với trạng thái trạm thật trong database.

Đây là lớp mỏng nối hai thế giới: mô hình học ngoại tuyến từ dữ liệu lịch sử,
còn trạng thái "lúc này" thì đọc trực tiếp từ bảng ``charger_connectors``.

Chỉ ĐỌC. Không ghi, không đổi trạng thái cổng, không tạo phiên. Nên chức năng
cắm sạc, xếp lịch và vận hành trạm không bị ảnh hưởng gì.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.charger import Charger, ChargerConnector, ConnectorStatus
from src.db.models.charging_session import ChargingSession
from src.forecasting.predict import Forecast, forecast
from src.forecasting.store import ForecastBundle
from src.services.base import ResourceNotFoundError, utc_now

# Nạp một lần rồi giữ lại: đọc bundle từ đĩa mỗi request là lãng phí, và mô
# hình không đổi giữa các lần khởi động.
_BUNDLE: ForecastBundle | None = None


def _bundle() -> ForecastBundle:
    global _BUNDLE
    if _BUNDLE is None:
        _BUNDLE = ForecastBundle.load()
    return _BUNDLE


def model_metadata() -> dict:
    """Thông tin nguồn gốc mô hình, để API nói rõ dữ liệu ở đâu ra."""

    return dict(_bundle().metadata)


class StationForecastService:
    """Trả lời câu hỏi: tới nơi sau N phút thì trạm còn chỗ không."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _capacity_and_busy(self, station_id: uuid.UUID) -> tuple[int, int]:
        """Đếm tổng số cổng và số cổng đang bận của một trạm."""

        rows = await self.session.execute(
            select(ChargerConnector.status, func.count())
            .join(Charger, Charger.id == ChargerConnector.charger_id)
            .where(Charger.station_id == station_id)
            .group_by(ChargerConnector.status)
        )
        counts = dict(rows.all())
        capacity = sum(counts.values())
        # Mọi trạng thái khác AVAILABLE đều coi là không dùng được: đang sạc,
        # đã đặt trước, hỏng. Với tài xế thì kết quả như nhau — không cắm được.
        busy = capacity - counts.get(ConnectorStatus.AVAILABLE, 0)
        return capacity, busy

    async def _busy_one_hour_ago(self, station_id: uuid.UUID) -> int | None:
        """Số cổng bận một giờ trước, suy từ lịch sử phiên sạc.

        Trả ``None`` khi chưa có phiên nào — hệ thống mới triển khai hoặc môi
        trường demo. Khi đó phía dự báo tự coi như xu hướng đứng yên và đánh
        dấu là thiếu dữ liệu, thay vì bịa ra một con số.
        """

        moment = utc_now() - timedelta(hours=1)
        total = await self.session.scalar(
            select(func.count()).select_from(ChargingSession)
        )
        if not total:
            return None

        busy = await self.session.scalar(
            select(func.count())
            .select_from(ChargingSession)
            .where(
                and_(
                    ChargingSession.station_id == station_id,
                    ChargingSession.started_at <= moment,
                    or_(
                        ChargingSession.ended_at.is_(None),
                        ChargingSession.ended_at > moment,
                    ),
                )
            )
        )
        return int(busy or 0)

    async def forecast(
        self, station_id: uuid.UUID, lead_minutes: int
    ) -> tuple[Forecast, int]:
        """Dự báo cho một trạm. Trả kèm số cổng bận một giờ trước (để hiển thị)."""

        capacity, busy = await self._capacity_and_busy(station_id)
        if capacity == 0:
            raise ResourceNotFoundError(
                "Trạm không tồn tại hoặc chưa khai báo cổng sạc nào"
            )

        busy_before = await self._busy_one_hour_ago(station_id)
        result = forecast(
            _bundle(),
            capacity=capacity,
            busy_now=busy,
            lead_minutes=lead_minutes,
            at=utc_now(),
            busy_1h_ago=busy_before,
        )
        return result, busy

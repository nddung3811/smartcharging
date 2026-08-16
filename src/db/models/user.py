import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Numeric,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.db.base import Base

if TYPE_CHECKING:
    from src.db.models.approval_request import ApprovalRequest
    from src.db.models.charging_request import ChargingRequest
    from src.db.models.conversation import Conversation
    from src.db.models.notification import Notification
    from src.db.models.vehicle import Vehicle

class UserRole(str, enum.Enum):
    """Các vai trò được hỗ trợ trong hệ thống."""

    RESIDENT = "resident"
    OPERATOR = "operator"
    ADMIN = "admin"

class User(Base):
    """Tài khoản người dùng trong hệ thống."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "max_search_radius_km > 0 AND max_search_radius_km <= 10",
            name="user_max_search_radius_range",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        unique=True,
        index=True,
    )

    password_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    full_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    role: Mapped[UserRole] = mapped_column(
        Enum(
            UserRole,
            name="user_role",
            values_callable=lambda enum_class: [
                item.value for item in enum_class
            ],
        ),
        nullable=False,
        default=UserRole.RESIDENT,
        server_default=UserRole.RESIDENT.value,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    preferred_station_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("charging_stations.id", ondelete="SET NULL"),
        nullable=True,
    )

    max_search_radius_km: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        default=Decimal("10"),
        server_default="10",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    vehicles: Mapped[list["Vehicle"]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
    )

    charging_requests: Mapped[list["ChargingRequest"]] = relationship(
        back_populates="user",
    )

    approval_requests: Mapped[list["ApprovalRequest"]] = relationship(
        back_populates="user",
    )

    conversations: Mapped[list["Conversation"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )

    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )

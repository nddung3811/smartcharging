import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.db.base import Base

if TYPE_CHECKING:
    from src.db.models.charging_session import ChargingSession
    from src.db.models.user import User


class ApprovalActionType(str, enum.Enum):
    REDUCE_POWER = "reduce_power"
    PAUSE_CHARGING = "pause_charging"
    STOP_CHARGING = "stop_charging"
    CHANGE_CHARGER = "change_charger"
    RESCHEDULE = "reschedule"
    ACCEPT_PARTIAL_CHARGE = "accept_partial_charge"


class ApprovalStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class ApprovalRequest(Base):
    """Yêu cầu phê duyệt hành động ảnh hưởng tới phiên sạc."""

    __tablename__ = "approval_requests"

    __table_args__ = (
        Index(
            "ix_approval_requests_user_status",
            "user_id",
            "status",
        ),
        Index(
            "ix_approval_requests_session_status",
            "charging_session_id",
            "status",
        ),
        Index(
            "ix_approval_requests_expires_at",
            "expires_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "users.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    charging_session_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "charging_sessions.id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )

    station_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("charging_stations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    action_type: Mapped[ApprovalActionType] = mapped_column(
        Enum(
            ApprovalActionType,
            name="approval_action_type",
            values_callable=lambda enum_class: [
                item.value for item in enum_class
            ],
        ),
        nullable=False,
    )

    status: Mapped[ApprovalStatus] = mapped_column(
        Enum(
            ApprovalStatus,
            name="approval_status",
            values_callable=lambda enum_class: [
                item.value for item in enum_class
            ],
        ),
        nullable=False,
        default=ApprovalStatus.PENDING,
        server_default=ApprovalStatus.PENDING.value,
    )

    reason: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    old_value: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    proposed_value: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
    )

    response_note: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    requested_by: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="system",
        server_default="system",
    )

    trigger_source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="user", server_default="user"
    )

    trigger_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)

    trigger_context: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    responded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    executed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    user: Mapped["User"] = relationship(
        back_populates="approval_requests",
    )

    charging_session: Mapped["ChargingSession | None"] = relationship(
        back_populates="approval_requests",
    )

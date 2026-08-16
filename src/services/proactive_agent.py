import uuid
from decimal import Decimal
from typing import Any

from langchain_core.messages import AIMessage

from src.db.models.approval_request import ApprovalActionType
from src.db.models.conversation import MessageRole
from src.models.schemas.conversation import (
    ConversationCreate,
    ConversationMessageCreate,
)
from src.services.conversation import ConversationService


class ProactiveAgentService:
    """Internal entrypoint for trusted system events that require resident HITL."""

    def __init__(self, db, graph, llm) -> None:
        self.db = db
        self.graph = graph
        self.llm = llm

    async def trigger_system_approval(
        self,
        *,
        user_id: uuid.UUID,
        event_type: str,
        session_id: uuid.UUID,
        station_id: uuid.UUID,
        current_power_kw: Decimal,
        proposed_power_kw: Decimal,
        reason: str,
        context: dict[str, Any],
    ) -> tuple[uuid.UUID, uuid.UUID]:
        conversation_service = ConversationService(self.db)
        conversation = await conversation_service.create(
            user_id,
            ConversationCreate(title="Điều phối tải trạm sạc"),
        )
        config = {
            "configurable": {
                "thread_id": str(conversation.id),
                "db": self.db,
                "llm": self.llm,
            }
        }
        result = await self.graph.ainvoke(
            {
                "messages": [
                    AIMessage(
                        content=(
                            "Hệ thống phát hiện tải trạm cao và đề xuất điều chỉnh "
                            "công suất phiên sạc của bạn."
                        )
                    )
                ],
                "user_id": user_id,
                "user_role": "resident",
                "trigger_source": "system",
                "event_type": event_type,
                "trigger_context": context,
                "charging_session_id": session_id,
                "pending_action": {
                    "action_type": ApprovalActionType.REDUCE_POWER.value,
                    "charging_session_id": str(session_id),
                    "station_id": str(station_id),
                    "current_power_kw": str(current_power_kw),
                    "proposed_value": {
                        "current_power_kw": str(proposed_power_kw),
                    },
                    "reason": reason,
                },
                "awaiting_approval": False,
                "approval_request_id": None,
                "tool_result": None,
                "error_code": None,
                "error_message": None,
                "next_action": "create_approval_request",
            },
            config=config,
        )
        approval_id = uuid.UUID(str(result["approval_request_id"]))
        await conversation_service.append_message(
            conversation.id,
            user_id,
            ConversationMessageCreate(
                role=MessageRole.ASSISTANT,
                content=(
                    f"{reason}. Công suất đề xuất: {current_power_kw} kW → "
                    f"{proposed_power_kw} kW. Việc giảm này vẫn bảo đảm mức pin "
                    "đã cam kết trước hạn."
                ),
                message_metadata={
                    "event_type": event_type,
                    "approval_request_id": str(approval_id),
                },
            ),
            internal=True,
        )
        return conversation.id, approval_id

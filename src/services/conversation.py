import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.conversation import Conversation, Message, MessageRole
from src.models.schemas.conversation import (
    ConversationCreate,
    ConversationMessageCreate,
    ConversationUpdate,
)
from src.repositories.conversation import ConversationRepository, MessageRepository
from src.services.base import ForbiddenError, ResourceNotFoundError, transaction


class ConversationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.conversations = ConversationRepository(session)
        self.messages = MessageRepository(session)

    async def create(
        self,
        user_id: uuid.UUID,
        payload: ConversationCreate,
    ) -> Conversation:
        async with transaction(self.session):
            conversation = await self.conversations.create(
                {"user_id": user_id, **payload.model_dump()}
            )
            loaded = await self.conversations.get_with_messages_for_user(
                conversation.id, user_id
            )
            if loaded is None:
                raise ResourceNotFoundError("Created conversation not found")
            return loaded

    async def get_for_user(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Conversation:
        conversation = await self.conversations.get_with_messages_for_user(
            conversation_id, user_id
        )
        if conversation is None:
            raise ResourceNotFoundError("Conversation not found")
        return conversation

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        *,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Conversation]:
        return await self.conversations.list_by_user(
            user_id, offset=offset, limit=limit
        )

    async def update(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ConversationUpdate,
    ) -> Conversation:
        async with transaction(self.session):
            conversation = await self.conversations.get_with_messages_for_user(
                conversation_id, user_id
            )
            if conversation is None:
                raise ResourceNotFoundError("Conversation not found")
            return await self.conversations.update(
                conversation, payload.model_dump(exclude_unset=True)
            )

    async def append_message(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ConversationMessageCreate,
        *,
        internal: bool = False,
    ) -> Message:
        async with transaction(self.session):
            conversation = await self.conversations.get_with_messages_for_user(
                conversation_id, user_id
            )
            if conversation is None:
                raise ResourceNotFoundError("Conversation not found")
            if not internal and payload.role != MessageRole.USER:
                raise ForbiddenError("Client can only append user messages")
            message = await self.messages.create(
                {"conversation_id": conversation_id, **payload.model_dump()}
            )
            return message

import uuid

from fastapi import APIRouter, Query, status

from src.api.deps import CurrentUser, DatabaseSession
from src.models.schemas.conversation import (
    ConversationCreate,
    ConversationMessageCreate,
    ConversationMessageResponse,
    ConversationResponse,
    ConversationUpdate,
)
from src.services.conversation import ConversationService

router = APIRouter(prefix="/conversations", tags=["Conversations"])


@router.post("", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    payload: ConversationCreate,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> ConversationResponse:
    conversation = await ConversationService(db).create(current_user.id, payload)
    return ConversationResponse.model_validate(conversation)


@router.get("", response_model=list[ConversationResponse])
async def list_conversations(
    db: DatabaseSession,
    current_user: CurrentUser,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
) -> list[ConversationResponse]:
    conversations = await ConversationService(db).list_for_user(
        current_user.id, offset=offset, limit=limit
    )
    return [ConversationResponse.model_validate(item) for item in conversations]


@router.get("/{conversation_id}", response_model=ConversationResponse)
async def get_conversation(
    conversation_id: uuid.UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> ConversationResponse:
    conversation = await ConversationService(db).get_for_user(
        conversation_id, current_user.id
    )
    return ConversationResponse.model_validate(conversation)


@router.patch("/{conversation_id}", response_model=ConversationResponse)
async def update_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationUpdate,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> ConversationResponse:
    conversation = await ConversationService(db).update(
        conversation_id, current_user.id, payload
    )
    return ConversationResponse.model_validate(conversation)


@router.post(
    "/{conversation_id}/messages",
    response_model=ConversationMessageResponse,
    status_code=status.HTTP_201_CREATED,
)
async def append_message(
    conversation_id: uuid.UUID,
    payload: ConversationMessageCreate,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> ConversationMessageResponse:
    message = await ConversationService(db).append_message(
        conversation_id, current_user.id, payload
    )
    return ConversationMessageResponse.model_validate(message)

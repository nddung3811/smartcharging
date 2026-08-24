"""Authenticated HTTP surface for the verified P-036 decision workflow."""

import uuid

from fastapi import APIRouter

from src.api.deps import CurrentUser, DatabaseSession
from src.db.models.conversation import MessageRole
from src.models.schemas.charging_schedule import ChargingScheduleResponse
from src.models.schemas.conversation import ConversationMessageCreate
from src.models.schemas.verified_decision import (
    VerifiedAcceptanceResponse,
    VerifiedActionProposalResponse,
    VerifiedOfferAcceptanceRequest,
    VerifiedOfferResponse,
    VerifiedRecommendationResponse,
)
from src.services.conversation import ConversationService
from src.services.verified_decision import VerifiedDecisionService

router = APIRouter(prefix="/verified-decisions", tags=["Verified Decisions"])


@router.post(
    "/requests/{request_id}/recommend",
    response_model=VerifiedRecommendationResponse,
)
async def recommend_verified_offers(
    request_id: uuid.UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> VerifiedRecommendationResponse:
    verdict, message, offers = await VerifiedDecisionService(db).recommend(request_id, current_user)
    return VerifiedRecommendationResponse(
        request_id=request_id,
        verdict=verdict,
        grounded_message=message,
        offers=[VerifiedOfferResponse.model_validate(item) for item in offers],
    )


@router.get(
    "/requests/{request_id}/offers",
    response_model=list[VerifiedOfferResponse],
)
async def list_verified_offers(
    request_id: uuid.UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> list[VerifiedOfferResponse]:
    offers = await VerifiedDecisionService(db).list_offers(request_id, current_user)
    return [VerifiedOfferResponse.model_validate(item) for item in offers]


@router.post(
    "/offers/{offer_id}/accept",
    response_model=VerifiedAcceptanceResponse,
)
async def accept_verified_offer(
    offer_id: uuid.UUID,
    payload: VerifiedOfferAcceptanceRequest,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> VerifiedAcceptanceResponse:
    offer, proposal, schedule = await VerifiedDecisionService(db).accept(offer_id, current_user)
    if payload.conversation_id is not None:
        await ConversationService(db).append_message(
            payload.conversation_id,
            current_user.id,
            ConversationMessageCreate(
                role=MessageRole.ASSISTANT,
                content=(
                    f"Đã tạo lịch tại {offer.station_name}. "
                    "Phiên sạc sẽ bắt đầu khi xe được cắm vào cổng."
                ),
                message_metadata={
                    "charging_schedule_id": str(schedule.id),
                    "station_ids": [str(schedule.station_id)],
                    "station_focus_id": str(schedule.station_id),
                },
            ),
            internal=True,
        )
    return VerifiedAcceptanceResponse(
        offer=VerifiedOfferResponse.model_validate(offer),
        action_proposal=VerifiedActionProposalResponse.model_validate(proposal),
        schedule=ChargingScheduleResponse.model_validate(schedule),
    )

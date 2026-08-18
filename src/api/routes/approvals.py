import uuid

from fastapi import APIRouter, status

from src.api.deps import CurrentUser, DatabaseSession, OperatorUser
from src.models.schemas.approval_request import (
    ApprovalDecision,
    ApprovalRequestCreate,
    ApprovalRequestResponse,
)
from src.services.approval_request import ApprovalRequestService

router = APIRouter(prefix="/approvals", tags=["Approvals"])


@router.get("/pending/all", response_model=list[ApprovalRequestResponse])
async def list_all_pending_approvals(
    db: DatabaseSession,
    operator: OperatorUser,
) -> list[ApprovalRequestResponse]:
    approvals = await ApprovalRequestService(db).list_all_pending()
    return [ApprovalRequestResponse.model_validate(item) for item in approvals]


@router.post(
    "", response_model=ApprovalRequestResponse, status_code=status.HTTP_201_CREATED
)
async def create_approval(
    payload: ApprovalRequestCreate,
    db: DatabaseSession,
    operator: OperatorUser,
) -> ApprovalRequestResponse:
    approval = await ApprovalRequestService(db).create(payload)
    return ApprovalRequestResponse.model_validate(approval)


@router.get("/pending", response_model=list[ApprovalRequestResponse])
async def list_pending_approvals(
    db: DatabaseSession,
    current_user: CurrentUser,
) -> list[ApprovalRequestResponse]:
    approvals = await ApprovalRequestService(db).list_pending_for_user(
        current_user.id
    )
    return [ApprovalRequestResponse.model_validate(item) for item in approvals]


@router.post("/{approval_id}/decision", response_model=ApprovalRequestResponse)
async def decide_approval(
    approval_id: uuid.UUID,
    payload: ApprovalDecision,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> ApprovalRequestResponse:
    approval = await ApprovalRequestService(db).decide(
        approval_id, current_user.id, payload
    )
    return ApprovalRequestResponse.model_validate(approval)

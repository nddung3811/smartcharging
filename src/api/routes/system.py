from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

router = APIRouter(tags=["System"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)


@router.get("/status")
async def api_status() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/chat")
async def chat(payload: ChatRequest) -> None:
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="LangGraph chat integration is not implemented yet",
    )

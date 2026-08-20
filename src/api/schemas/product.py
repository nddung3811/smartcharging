from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ProductModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChatRequest(ProductModel):
    request_id: str = Field(pattern=r"[A-Za-z0-9][A-Za-z0-9._-]*")
    utterance: str = Field(min_length=1)


class AcceptRequest(ProductModel):
    utterance: str = Field(default="Accept this option", min_length=1)


class DemoControlRequest(ProductModel):
    action: Literal["reset", "fault"]

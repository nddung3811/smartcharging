from typing import Literal

from pydantic import Field, StrictInt

from src.api.schemas.product import ProductModel


class CreateDriverRequest(ProductModel):
    utterance: str = Field(min_length=1, max_length=2_000)


class ResetDriverDemo(ProductModel):
    confirmation: Literal["RESET_MY_DEMO"]


class SubmitDriverSelection(ProductModel):
    station_id: str = Field(pattern=r"[A-Za-z0-9][A-Za-z0-9._-]*", max_length=80)
    expected_version: StrictInt = Field(ge=1)

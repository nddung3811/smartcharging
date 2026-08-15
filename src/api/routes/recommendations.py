"""Stateless M2.3 HTTP route for M1 Top-K recommendations."""

from fastapi import APIRouter

from src.api.schemas.recommendations import RecommendationRequest, RecommendationsResponse
from src.application.recommendations import recommend_from_input

router = APIRouter(prefix="/api/v1/recommendations", tags=["recommendations"])


@router.post("", response_model=RecommendationsResponse)
def recommendations_endpoint(request: RecommendationRequest) -> RecommendationsResponse:
    """Return M1's exact read-only Top-K recommendation result."""

    options = recommend_from_input(request.to_application_input())
    return RecommendationsResponse.from_options(options)

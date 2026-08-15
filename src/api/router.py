"""Production P-036 product-router composition."""

from fastapi import APIRouter

from src.api.routes.health import router as health_router
from src.api.routes.recommendations import router as recommendations_router
from src.api.routes.scenarios import router as scenarios_router

router = APIRouter()
router.include_router(health_router)
router.include_router(recommendations_router)
router.include_router(scenarios_router)

from fastapi import APIRouter

from src.api.routes.approvals import router as approvals_router
from src.api.routes.audit_logs import router as audit_logs_router
from src.api.routes.auth import router as auth_router
from src.api.routes.catalogs import router as catalogs_router
from src.api.routes.chargers import router as chargers_router
from src.api.routes.charging_requests import router as charging_requests_router
from src.api.routes.charging_schedules import router as charging_schedules_router
from src.api.routes.charging_sessions import router as charging_sessions_router
from src.api.routes.conversations import router as conversations_router
from src.api.routes.geocoding import router as geocoding_router
from src.api.routes.notifications import router as notifications_router
from src.api.routes.optimization_runs import router as optimization_runs_router
from src.api.routes.station_discovery import router as station_discovery_router
from src.api.routes.stations import router as stations_router
from src.api.routes.system import router as system_router
from src.api.routes.telemetry import router as telemetry_router
from src.api.routes.users import router as users_router
from src.api.routes.vehicles import router as vehicles_router
from src.api.routes.verified_decisions import router as verified_decisions_router

api_v1_router = APIRouter()

api_v1_router.include_router(auth_router)
api_v1_router.include_router(geocoding_router)
api_v1_router.include_router(system_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(vehicles_router)
api_v1_router.include_router(catalogs_router)
api_v1_router.include_router(stations_router)
api_v1_router.include_router(station_discovery_router)
api_v1_router.include_router(verified_decisions_router)
api_v1_router.include_router(optimization_runs_router)
api_v1_router.include_router(chargers_router)
api_v1_router.include_router(charging_requests_router)
api_v1_router.include_router(charging_schedules_router)
api_v1_router.include_router(charging_sessions_router)
api_v1_router.include_router(approvals_router)
api_v1_router.include_router(telemetry_router)
api_v1_router.include_router(conversations_router)
api_v1_router.include_router(notifications_router)
api_v1_router.include_router(audit_logs_router)

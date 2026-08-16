from src.api.routes.approvals import router as approvals_router
from src.api.routes.audit_logs import router as audit_logs_router
from src.api.routes.auth import router as auth_router
from src.api.routes.chargers import router as chargers_router
from src.api.routes.charging_requests import router as charging_requests_router
from src.api.routes.charging_schedules import router as charging_schedules_router
from src.api.routes.charging_sessions import router as charging_sessions_router
from src.api.routes.conversations import router as conversations_router
from src.api.routes.grid import router as grid_router
from src.api.routes.health import router as health_router
from src.api.routes.notifications import router as notifications_router
from src.api.routes.system import router as system_router
from src.api.routes.tariffs import router as tariffs_router
from src.api.routes.telemetry import router as telemetry_router
from src.api.routes.users import router as users_router
from src.api.routes.vehicles import router as vehicles_router

__all__ = [
    "approvals_router",
    "audit_logs_router",
    "auth_router",
    "chargers_router",
    "charging_requests_router",
    "charging_schedules_router",
    "charging_sessions_router",
    "conversations_router",
    "grid_router",
    "health_router",
    "notifications_router",
    "system_router",
    "tariffs_router",
    "telemetry_router",
    "users_router",
    "vehicles_router",
]

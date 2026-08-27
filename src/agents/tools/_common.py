import logging
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar, Union

from pydantic import BaseModel, ValidationError

from src.optimization.exceptions import (
    ConstraintViolationError,
    InfeasibleScheduleError,
    InvalidOptimizationInputError,
    MissingTariffError,
    OptimizationError,
)
from src.services.base import ServiceError

ResultT = TypeVar("ResultT")
logger = logging.getLogger(__name__)


def success(
    data: Union[BaseModel, list[BaseModel | dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """Convert tool results to JSON-compatible values for LangGraph messages."""

    if isinstance(data, BaseModel):
        value: Any = data.model_dump(mode="json")
    elif isinstance(data, list):
        value = [item.model_dump(mode="json") if isinstance(item, BaseModel) else item for item in data]
    else:
        value = data
    return {"ok": True, "data": value}


def failure(exc: Exception) -> dict[str, Any]:
    """Return stable, non-sensitive errors instead of raising into the tool loop."""

    if isinstance(exc, ServiceError):
        return {
            "ok": False,
            "error": {
                "code": exc.detail_code or exc.code,
                "category": exc.code,
                "message": str(exc),
            },
        }
    if isinstance(exc, ValidationError):
        return {
            "ok": False,
            "error": {"code": "validation_error", "message": str(exc)},
        }
    if isinstance(exc, InfeasibleScheduleError):
        return {
            "ok": False,
            "error": {"code": "infeasible_schedule", "message": str(exc)},
        }
    if isinstance(exc, (InvalidOptimizationInputError, MissingTariffError)):
        return {
            "ok": False,
            "error": {
                "code": getattr(exc, "detail_code", None) or "invalid_optimization_input",
                "category": "invalid_optimization_input",
                "message": str(exc),
            },
        }
    if isinstance(exc, ConstraintViolationError):
        return {
            "ok": False,
            "error": {
                "code": "optimizer_constraint_violation",
                "message": str(exc),
            },
        }
    if isinstance(exc, OptimizationError):
        return {
            "ok": False,
            "error": {"code": "optimization_error", "message": str(exc)},
        }
    return {
        "ok": False,
        "error": {
            "code": "internal_error",
            "message": "Không thể hoàn thành thao tác. Vui lòng thử lại.",
        },
    }


async def run_tool(operation: Callable[[], Awaitable[ResultT]]) -> Union[ResultT, dict[str, Any]]:
    try:
        return await operation()
    except ServiceError as exc:
        # Expected domain outcomes (for example a stale/missing station) are
        # normal tool observations, not infrastructure failures requiring a
        # traceback in production logs.
        logger.info(
            "Agent tool rejected operation code=%s detail_code=%s",
            exc.code,
            exc.detail_code,
        )
        return failure(exc)
    except Exception as exc:  # Tool boundary: errors must be observations for the agent.
        logger.exception("Agent tool operation failed")
        return failure(exc)

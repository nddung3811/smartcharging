from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from src.optimization.exceptions import (
    ConstraintViolationError,
    InfeasibleScheduleError,
    InvalidOptimizationInputError,
    MissingTariffError,
    OptimizationError,
)
from src.services.auth import AuthenticationError
from src.services.base import (
    BusinessRuleError,
    ConflictError,
    ForbiddenError,
    InvalidStateError,
    ProvenInfeasibleError,
    ResourceNotFoundError,
    RevalidationRequiredError,
    ServiceError,
    StaleDecisionError,
    VerificationUnresolvedError,
)

STATUS_BY_EXCEPTION: dict[type[ServiceError], int] = {
    AuthenticationError: status.HTTP_401_UNAUTHORIZED,
    ResourceNotFoundError: status.HTTP_404_NOT_FOUND,
    ForbiddenError: status.HTTP_403_FORBIDDEN,
    ConflictError: status.HTTP_409_CONFLICT,
    InvalidStateError: status.HTTP_409_CONFLICT,
    BusinessRuleError: status.HTTP_422_UNPROCESSABLE_CONTENT,
    VerificationUnresolvedError: status.HTTP_503_SERVICE_UNAVAILABLE,
    ProvenInfeasibleError: status.HTTP_409_CONFLICT,
    StaleDecisionError: status.HTTP_409_CONFLICT,
    RevalidationRequiredError: status.HTTP_409_CONFLICT,
}


async def service_error_handler(
    request: Request,
    exc: ServiceError,
) -> JSONResponse:
    status_code = next(
        (
            code
            for exception_type, code in STATUS_BY_EXCEPTION.items()
            if isinstance(exc, exception_type)
        ),
        status.HTTP_400_BAD_REQUEST,
    )
    headers = (
        {"WWW-Authenticate": "Bearer"}
        if isinstance(exc, AuthenticationError)
        else None
    )
    return JSONResponse(
        status_code=status_code,
        content={
            "detail": str(exc),
            "code": exc.code,
            "detail_code": exc.detail_code,
        },
        headers=headers,
    )


def register_exception_handlers(application: FastAPI) -> None:
    application.add_exception_handler(ServiceError, service_error_handler)
    application.add_exception_handler(OptimizationError, optimization_error_handler)


async def optimization_error_handler(
    request: Request,
    exc: OptimizationError,
) -> JSONResponse:
    if isinstance(exc, InfeasibleScheduleError):
        status_code = status.HTTP_409_CONFLICT
        code = "infeasible_schedule"
    elif isinstance(exc, (InvalidOptimizationInputError, MissingTariffError)):
        status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
        code = "invalid_optimization_input"
    elif isinstance(exc, ConstraintViolationError):
        status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        code = "optimizer_constraint_violation"
    else:
        status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        code = "optimization_error"
    return JSONResponse(
        status_code=status_code,
        content={
            "detail": str(exc),
            "code": code,
            "detail_code": exc.detail_code,
        },
    )

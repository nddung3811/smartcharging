import logging

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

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
    ResourceNotFoundError,
    ServiceError,
)

STATUS_BY_EXCEPTION: dict[type[ServiceError], int] = {
    AuthenticationError: status.HTTP_401_UNAUTHORIZED,
    ResourceNotFoundError: status.HTTP_404_NOT_FOUND,
    ForbiddenError: status.HTTP_403_FORBIDDEN,
    ConflictError: status.HTTP_409_CONFLICT,
    InvalidStateError: status.HTTP_409_CONFLICT,
    BusinessRuleError: status.HTTP_422_UNPROCESSABLE_CONTENT,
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
        content={"detail": str(exc), "code": exc.code},
        headers=headers,
    )


logger = logging.getLogger(__name__)


class UnhandledErrorMiddleware(BaseHTTPMiddleware):
    """Đổi lỗi chưa bắt thành JSON 500 ngay bên trong lớp CORS.

    Không có lớp này, exception chưa bắt (ví dụ lỗi schema từ SQLAlchemy) sẽ
    nổi lên ``ServerErrorMiddleware`` của Starlette — nằm NGOÀI CORSMiddleware
    — nên response 500 không mang header CORS. Trình duyệt chặn response đó và
    frontend chỉ hiện "Failed to fetch", giấu mất nguyên nhân thật.

    Phải được đăng ký TRƯỚC CORSMiddleware để CORS nằm ngoài và bọc được nó.
    """

    async def dispatch(self, request: Request, call_next):
        try:
            return await call_next(request)
        except Exception:
            logger.exception("Unhandled error on %s %s", request.method, request.url.path)
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={"detail": "Lỗi hệ thống không xác định.", "code": "internal_error"},
            )


def register_exception_handlers(application: FastAPI) -> None:
    application.add_exception_handler(ServiceError, service_error_handler)
    application.add_exception_handler(OptimizationError, optimization_error_handler)
    application.add_middleware(UnhandledErrorMiddleware)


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
        content={"detail": str(exc), "code": code},
    )

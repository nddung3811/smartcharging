"""HTTP-only error-envelope mapping for the P-036 product API."""

from enum import StrEnum

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from src.application.errors import ApplicationInputError, ApplicationInvariantError


class ErrorCode(StrEnum):
    """Approved public error-code vocabulary for the M2.1 foundation."""

    INVALID_INPUT = "INVALID_INPUT"
    INTERNAL_INVARIANT_ERROR = "INTERNAL_INVARIANT_ERROR"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class ErrorDetail(BaseModel):
    """Public, non-leaking error detail."""

    code: ErrorCode
    message: str


class ErrorEnvelope(BaseModel):
    """Canonical M2.1 public error response."""

    error: ErrorDetail


INVALID_INPUT_MESSAGE = "Request input is invalid."
INTERNAL_INVARIANT_MESSAGE = "An internal invariant error occurred."
INTERNAL_ERROR_MESSAGE = "An internal error occurred."


def _error_response(status_code: int, code: ErrorCode, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=ErrorEnvelope(error=ErrorDetail(code=code, message=message)).model_dump(mode="json"),
    )


async def request_validation_error_handler(_: Request, __: Exception) -> JSONResponse:
    """Normalize FastAPI/Pydantic validation details into the public envelope."""

    return _error_response(422, ErrorCode.INVALID_INPUT, INVALID_INPUT_MESSAGE)


async def application_input_error_handler(_: Request, __: Exception) -> JSONResponse:
    """Map product-input errors without exposing their internal detail."""

    return _error_response(422, ErrorCode.INVALID_INPUT, INVALID_INPUT_MESSAGE)


async def application_invariant_error_handler(_: Request, __: Exception) -> JSONResponse:
    """Map invariant errors to a generic, non-leaking server response."""

    return _error_response(500, ErrorCode.INTERNAL_INVARIANT_ERROR, INTERNAL_INVARIANT_MESSAGE)


async def unexpected_error_handler(_: Request, __: Exception) -> JSONResponse:
    """Map unexpected errors without leaking exception details."""

    return _error_response(500, ErrorCode.INTERNAL_ERROR, INTERNAL_ERROR_MESSAGE)


def install_exception_handlers(app: FastAPI) -> None:
    """Register the approved M2.1 error mapping on one FastAPI app."""

    app.add_exception_handler(RequestValidationError, request_validation_error_handler)
    app.add_exception_handler(ApplicationInputError, application_input_error_handler)
    app.add_exception_handler(ApplicationInvariantError, application_invariant_error_handler)
    app.add_exception_handler(Exception, unexpected_error_handler)

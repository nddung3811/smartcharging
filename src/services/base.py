from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession


class ServiceError(Exception):
    """Lỗi nghiệp vụ có thể ánh xạ sang HTTP response."""

    code = "service_error"

    def __init__(self, message: str, *, detail_code: str | None = None) -> None:
        super().__init__(message)
        self.detail_code = detail_code


class ResourceNotFoundError(ServiceError):
    code = "resource_not_found"


class ConflictError(ServiceError):
    code = "conflict"


class ForbiddenError(ServiceError):
    code = "forbidden"


class InvalidStateError(ServiceError):
    code = "invalid_state"


class BusinessRuleError(ServiceError):
    code = "business_rule_violation"


class VerificationUnresolvedError(ServiceError):
    """The optimizer stopped before it could produce a safe verdict."""

    code = "verification_unresolved"


class ProvenInfeasibleError(ServiceError):
    """The evaluated hard constraints were conclusively infeasible."""

    code = "proven_infeasible"


class StaleDecisionError(ServiceError):
    """A previously verified decision is no longer valid for mutation."""

    code = "stale_decision"


class RevalidationRequiredError(ServiceError):
    """Fresh authoritative state no longer supports an accepted offer."""

    code = "revalidation_required"


@asynccontextmanager
async def transaction(session: AsyncSession) -> AsyncGenerator[None, None]:
    """Mở transaction mới hoặc tham gia transaction hiện tại của request."""

    if session.in_transaction():
        yield
        return

    async with session.begin():
        yield


def utc_now() -> datetime:
    return datetime.now(timezone.utc)  # noqa: UP017

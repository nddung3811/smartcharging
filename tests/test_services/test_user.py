import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError

from src.core.security import hash_password
from src.db.models.station import StationStatus
from src.models.schemas.user import UserUpdate
from src.services.base import ForbiddenError, ResourceNotFoundError
from src.services.user import UserService


@pytest.mark.asyncio
async def test_profile_saves_active_preferred_station() -> None:
    session = MagicMock()
    session.in_transaction.return_value = True
    session.get = AsyncMock(
        return_value=SimpleNamespace(
            status=StationStatus.ACTIVE,
            deleted_at=None,
        )
    )
    service = UserService(session, lambda value: value)
    user = SimpleNamespace(id=uuid.uuid4())
    station_id = uuid.uuid4()
    service.users.get_by_id = AsyncMock(return_value=user)
    service.users.update = AsyncMock(return_value=user)

    result = await service.update_profile(
        user.id,
        UserUpdate(
            preferred_station_id=station_id,
            max_search_radius_km=10,
        ),
    )

    assert result is user
    values = service.users.update.await_args.args[1]
    assert values["preferred_station_id"] == station_id
    assert values["max_search_radius_km"] == 10


@pytest.mark.asyncio
async def test_profile_rejects_inactive_preferred_station() -> None:
    session = MagicMock()
    session.in_transaction.return_value = True
    session.get = AsyncMock(
        return_value=SimpleNamespace(
            status=StationStatus.INACTIVE,
            deleted_at=None,
        )
    )
    service = UserService(session, lambda value: value)
    user = SimpleNamespace(id=uuid.uuid4())
    service.users.get_by_id = AsyncMock(return_value=user)

    with pytest.raises(ResourceNotFoundError, match="Preferred active station"):
        await service.update_profile(
            user.id,
            UserUpdate(preferred_station_id=uuid.uuid4()),
        )


def test_profile_search_radius_cannot_exceed_ten_kilometres() -> None:
    with pytest.raises(ValidationError):
        UserUpdate(max_search_radius_km=11)


def test_profile_password_change_requires_both_passwords() -> None:
    with pytest.raises(ValidationError, match="must be provided together"):
        UserUpdate(new_password="a-new-password")


@pytest.mark.asyncio
async def test_profile_changes_password_after_verifying_current_password() -> None:
    session = MagicMock()
    session.in_transaction.return_value = True
    user = SimpleNamespace(
        id=uuid.uuid4(),
        password_hash=hash_password("current-password"),
    )
    service = UserService(session, lambda value: f"hashed:{value}")
    service.users.get_by_id = AsyncMock(return_value=user)
    service.users.update = AsyncMock(return_value=user)

    result = await service.update_profile(
        user.id,
        UserUpdate(
            current_password="current-password",
            new_password="new-password",
        ),
    )

    assert result is user
    assert service.users.update.await_args.args[1] == {
        "password_hash": "hashed:new-password"
    }


@pytest.mark.asyncio
async def test_profile_rejects_wrong_current_password() -> None:
    session = MagicMock()
    session.in_transaction.return_value = True
    user = SimpleNamespace(
        id=uuid.uuid4(),
        password_hash=hash_password("current-password"),
    )
    service = UserService(session, lambda value: f"hashed:{value}")
    service.users.get_by_id = AsyncMock(return_value=user)

    with pytest.raises(ForbiddenError, match="Mật khẩu hiện tại không đúng"):
        await service.update_profile(
            user.id,
            UserUpdate(
                current_password="wrong-password",
                new_password="new-password",
            ),
        )

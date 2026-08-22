import uuid
from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import verify_password
from src.db.models.station import ChargingStation, StationStatus
from src.db.models.user import User
from src.models.schemas.user import UserAdminUpdate, UserCreate, UserUpdate
from src.repositories.user import UserRepository
from src.services.base import (
    ConflictError,
    ForbiddenError,
    ResourceNotFoundError,
    transaction,
)


class UserService:
    def __init__(
        self,
        session: AsyncSession,
        password_hasher: Callable[[str], str],
    ) -> None:
        self.session = session
        self.users = UserRepository(session)
        self.password_hasher = password_hasher

    async def create(self, payload: UserCreate) -> User:
        async with transaction(self.session):
            if await self.users.email_exists(str(payload.email)):
                raise ConflictError("Email is already registered")
            values = payload.model_dump(exclude={"password"})
            values["email"] = str(payload.email).lower()
            values["password_hash"] = self.password_hasher(payload.password)
            return await self.users.create(values)

    async def get(self, user_id: uuid.UUID) -> User:
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise ResourceNotFoundError("User not found")
        return user

    async def list_all(self) -> list[User]:
        return await self.users.list_all()

    async def update_profile(self, user_id: uuid.UUID, payload: UserUpdate) -> User:
        async with transaction(self.session):
            user = await self.users.get_by_id(user_id)
            if user is None:
                raise ResourceNotFoundError("User not found")
            values = payload.model_dump(exclude_unset=True)
            current_password = values.pop("current_password", None)
            new_password = values.pop("new_password", None)
            if new_password is not None:
                if current_password is None or not verify_password(
                    current_password, user.password_hash
                ):
                    raise ForbiddenError("Mật khẩu hiện tại không đúng")
                values["password_hash"] = self.password_hasher(new_password)
            await self._validate_preferred_station(values)
            return await self.users.update(user, values)

    async def admin_update(
        self,
        user_id: uuid.UUID,
        payload: UserAdminUpdate,
    ) -> User:
        async with transaction(self.session):
            user = await self.users.get_by_id(user_id)
            if user is None:
                raise ResourceNotFoundError("User not found")
            values = payload.model_dump(exclude_unset=True)
            await self._validate_preferred_station(values)
            return await self.users.update(user, values)

    async def _validate_preferred_station(self, values: dict) -> None:
        station_id = values.get("preferred_station_id")
        if station_id is None:
            return
        station = await self.session.get(ChargingStation, station_id)
        if station is None or station.status != StationStatus.ACTIVE or station.deleted_at is not None:
            raise ResourceNotFoundError("Preferred active station not found")

import uuid

from fastapi import APIRouter, status

from src.api.deps import AdminUser, CurrentUser, DatabaseSession
from src.core.security import hash_password
from src.models.schemas.user import (
    UserAdminUpdate,
    UserCreate,
    UserResponse,
    UserUpdate,
)
from src.services.user import UserService

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("", response_model=list[UserResponse])
async def list_users(
    db: DatabaseSession,
    admin: AdminUser,
) -> list[UserResponse]:
    users = await UserService(db, hash_password).list_all()
    return [UserResponse.model_validate(user) for user in users]


@router.patch("/me", response_model=UserResponse)
async def update_me(
    payload: UserUpdate,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> UserResponse:
    user = await UserService(db, hash_password).update_profile(
        current_user.id, payload
    )
    return UserResponse.model_validate(user)


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: UserCreate,
    db: DatabaseSession,
    admin: AdminUser,
) -> UserResponse:
    user = await UserService(db, hash_password).create(payload)
    return UserResponse.model_validate(user)


@router.get("/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: uuid.UUID,
    db: DatabaseSession,
    admin: AdminUser,
) -> UserResponse:
    return UserResponse.model_validate(await UserService(db, hash_password).get(user_id))


@router.patch("/{user_id}", response_model=UserResponse)
async def admin_update_user(
    user_id: uuid.UUID,
    payload: UserAdminUpdate,
    db: DatabaseSession,
    admin: AdminUser,
) -> UserResponse:
    user = await UserService(db, hash_password).admin_update(user_id, payload)
    return UserResponse.model_validate(user)

from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from src.api.deps import CurrentUser, DatabaseSession
from src.models.schemas.auth import AuthResponse
from src.models.schemas.user import UserRegister, UserResponse
from src.services.auth import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: UserRegister, db: DatabaseSession) -> AuthResponse:
    return await AuthService(db).register(payload)


@router.post("/login", response_model=AuthResponse)
async def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: DatabaseSession,
) -> AuthResponse:
    return await AuthService(db).authenticate(form.username, form.password)


@router.get("/me", response_model=UserResponse)
async def me(current_user: CurrentUser) -> UserResponse:
    return UserResponse.model_validate(current_user)

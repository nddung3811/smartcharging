from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import create_access_token, hash_password, verify_password
from src.db.models.user import User, UserRole
from src.models.schemas.auth import AuthResponse
from src.models.schemas.user import UserRegister, UserResponse
from src.repositories.user import UserRepository
from src.services.base import ConflictError, ForbiddenError, transaction


class AuthenticationError(ForbiddenError):
    code = "invalid_credentials"


class AuthService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.users = UserRepository(session)

    async def register(self, payload: UserRegister) -> AuthResponse:
        async with transaction(self.session):
            email = str(payload.email).lower()
            if await self.users.email_exists(email):
                raise ConflictError("Email is already registered")
            user = await self.users.create(
                {
                    "email": email,
                    "password_hash": hash_password(payload.password),
                    "full_name": payload.full_name,
                    "role": UserRole.RESIDENT,
                }
            )
            return self._build_auth_response(user)

    async def authenticate(self, email: str, password: str) -> AuthResponse:
        user = await self.users.get_by_email(email)
        if user is None or not verify_password(password, user.password_hash):
            raise AuthenticationError("Incorrect email or password")
        if not user.is_active:
            raise AuthenticationError("User account is inactive")
        return self._build_auth_response(user)

    @staticmethod
    def _build_auth_response(user: User) -> AuthResponse:
        token = create_access_token(
            str(user.id),
            extra_claims={"role": user.role.value},
        )
        return AuthResponse(
            access_token=token,
            user=UserResponse.model_validate(user),
        )

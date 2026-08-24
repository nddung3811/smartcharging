from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.product.persistence.database import Database
from src.product.persistence.models import DriverSessionRow, UserAccountRow, utc_now

EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PASSWORD_ITERATIONS = 310_000
DUMMY_PASSWORD_HASH = f"pbkdf2_sha256${PASSWORD_ITERATIONS}${'00' * 16}${'00' * 32}"


class AccountConflictError(ValueError):
    pass


class InvalidCredentialsError(ValueError):
    pass


@dataclass(frozen=True)
class DriverAccount:
    account_id: str
    email: str
    display_name: str
    driver_session_id: str


def normalize_email(value: str) -> str:
    normalized = value.strip().casefold()
    if len(normalized) > 320 or EMAIL_PATTERN.fullmatch(normalized) is None:
        raise ValueError("invalid email address")
    return normalized


def hash_password(password: str) -> str:
    if len(password) < 10 or len(password) > 256:
        raise ValueError("password must contain between 10 and 256 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS)
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iterations),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


class AccountService:
    def __init__(self, database: Database) -> None:
        self.database = database

    def register_driver(
        self,
        *,
        email: str,
        display_name: str,
        password: str,
        existing_session_id: str | None = None,
    ) -> DriverAccount:
        normalized_email = normalize_email(email)
        normalized_name = " ".join(display_name.split())
        if len(normalized_name) < 2 or len(normalized_name) > 120:
            raise ValueError("display name must contain between 2 and 120 characters")
        password_hash = hash_password(password)
        account_id = str(uuid4())
        session_id = existing_session_id or str(uuid4())
        try:
            with self.database.transaction() as session:
                if existing_session_id:
                    if session.get(DriverSessionRow, session_id) is None:
                        raise ValueError("legacy driver session does not exist")
                else:
                    session.add(DriverSessionRow(session_id=session_id))
                    session.flush()
                session.add(
                    UserAccountRow(
                        account_id=account_id,
                        email=normalized_email,
                        display_name=normalized_name,
                        role="DRIVER",
                        password_hash=password_hash,
                        driver_session_id=session_id,
                    )
                )
                session.flush()
        except IntegrityError:
            raise AccountConflictError("email address is already registered") from None
        return DriverAccount(account_id, normalized_email, normalized_name, session_id)

    def authenticate_driver(self, *, email: str, password: str) -> DriverAccount:
        try:
            normalized_email = normalize_email(email)
        except ValueError:
            raise InvalidCredentialsError("invalid credentials") from None
        with self.database.transaction() as session:
            row = session.scalar(
                select(UserAccountRow).where(
                    UserAccountRow.email == normalized_email,
                    UserAccountRow.role == "DRIVER",
                )
            )
            password_matches = verify_password(password, row.password_hash if row is not None else DUMMY_PASSWORD_HASH)
            if row is None or not row.is_active or not password_matches:
                raise InvalidCredentialsError("invalid credentials")
            if not row.driver_session_id:
                raise InvalidCredentialsError("invalid credentials")
            row.updated_at = utc_now()
            return DriverAccount(row.account_id, row.email, row.display_name, row.driver_session_id)

    def driver_for_session(self, session_id: str) -> DriverAccount | None:
        with self.database.transaction() as session:
            row = session.scalar(
                select(UserAccountRow).where(
                    UserAccountRow.driver_session_id == session_id,
                    UserAccountRow.role == "DRIVER",
                    UserAccountRow.is_active.is_(True),
                )
            )
            if row is None or not row.driver_session_id:
                return None
            return DriverAccount(row.account_id, row.email, row.display_name, row.driver_session_id)

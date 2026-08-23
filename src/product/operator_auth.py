from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass


class InvalidOperatorTokenError(ValueError):
    pass


def operator_auth_enabled() -> bool:
    explicit = os.getenv("P036_OPERATOR_AUTH_ENABLED")
    if explicit is not None:
        return explicit.strip().lower() in {"1", "true", "yes", "on"}
    return os.getenv("APP_ENV", "development").strip().lower() == "production"


@dataclass(frozen=True)
class OperatorTokenSigner:
    secret: bytes
    ttl_seconds: int = 8 * 60 * 60

    @classmethod
    def from_text(cls, secret: str, *, ttl_seconds: int = 8 * 60 * 60) -> OperatorTokenSigner:
        if len(secret.encode("utf-8")) < 32:
            raise ValueError("operator token signing key must contain at least 32 bytes")
        return cls(secret.encode("utf-8"), ttl_seconds=ttl_seconds)

    def sign(self, *, now: int | None = None) -> str:
        issued_at = int(time.time() if now is None else now)
        payload = json.dumps(
            {"role": "operator", "iat": issued_at, "exp": issued_at + self.ttl_seconds},
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        encoded = base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")
        signature = hmac.new(self.secret, encoded.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{encoded}.{signature}"

    def verify(self, token: str, *, now: int | None = None) -> None:
        try:
            encoded, signature = token.split(".", 1)
            expected = hmac.new(self.secret, encoded.encode("ascii"), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected):
                raise InvalidOperatorTokenError("invalid operator token")
            padded = encoded + "=" * (-len(encoded) % 4)
            payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        except (ValueError, TypeError, json.JSONDecodeError):
            raise InvalidOperatorTokenError("invalid operator token") from None
        current = int(time.time() if now is None else now)
        if payload.get("role") != "operator" or not isinstance(payload.get("exp"), int) or payload["exp"] <= current:
            raise InvalidOperatorTokenError("expired or invalid operator token")

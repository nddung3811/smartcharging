from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
from dataclasses import dataclass

SESSION_ID_PATTERN = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class InvalidSessionTokenError(ValueError):
    pass


@dataclass(frozen=True)
class AnonymousSessionSigner:
    secret: bytes

    @classmethod
    def from_text(cls, secret: str) -> AnonymousSessionSigner:
        if len(secret.encode("utf-8")) < 32:
            raise ValueError("session signing key must contain at least 32 bytes")
        return cls(secret.encode("utf-8"))

    def sign(self, session_id: str) -> str:
        if SESSION_ID_PATTERN.fullmatch(session_id) is None:
            raise ValueError("invalid anonymous session id")
        signature = hmac.new(self.secret, session_id.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{session_id}.{signature}"

    def verify(self, token: str) -> str:
        try:
            session_id, signature = token.split(".", 1)
        except ValueError:
            raise InvalidSessionTokenError("invalid anonymous session token") from None
        if SESSION_ID_PATTERN.fullmatch(session_id) is None:
            raise InvalidSessionTokenError("invalid anonymous session token")
        expected = hmac.new(self.secret, session_id.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise InvalidSessionTokenError("invalid anonymous session token")
        return session_id


@dataclass(frozen=True)
class DriverAccountSessionSigner:
    secret: bytes
    ttl_seconds: int = 8 * 60 * 60

    @classmethod
    def from_text(cls, secret: str, *, ttl_seconds: int = 8 * 60 * 60) -> DriverAccountSessionSigner:
        if len(secret.encode("utf-8")) < 32:
            raise ValueError("session signing key must contain at least 32 bytes")
        return cls(secret.encode("utf-8"), ttl_seconds=ttl_seconds)

    def sign(self, session_id: str, *, now: int | None = None) -> str:
        if SESSION_ID_PATTERN.fullmatch(session_id) is None:
            raise ValueError("invalid driver session id")
        issued_at = int(time.time() if now is None else now)
        payload = json.dumps(
            {"role": "driver", "session_id": session_id, "iat": issued_at, "exp": issued_at + self.ttl_seconds},
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        encoded = base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")
        signature = hmac.new(self.secret, encoded.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{encoded}.{signature}"

    def verify(self, token: str, *, now: int | None = None) -> str:
        try:
            encoded, signature = token.split(".", 1)
            expected = hmac.new(self.secret, encoded.encode("ascii"), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected):
                raise InvalidSessionTokenError("invalid driver account token")
            padded = encoded + "=" * (-len(encoded) % 4)
            payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        except (ValueError, TypeError, json.JSONDecodeError):
            raise InvalidSessionTokenError("invalid driver account token") from None
        current = int(time.time() if now is None else now)
        session_id = payload.get("session_id")
        if (
            payload.get("role") != "driver"
            or SESSION_ID_PATTERN.fullmatch(str(session_id)) is None
            or not isinstance(payload.get("exp"), int)
            or payload["exp"] <= current
        ):
            raise InvalidSessionTokenError("expired or invalid driver account token")
        return str(session_id)

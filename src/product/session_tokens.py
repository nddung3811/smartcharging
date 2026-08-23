from __future__ import annotations

import hashlib
import hmac
import re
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

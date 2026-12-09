"""HMAC request tokens.

A caller sends `X-Internal-Token: {timestamp}.{nonce}.{signature}` where
`signature = hex(HMAC_SHA256(secret, "{timestamp}.{nonce}"))` and `timestamp`
is Unix seconds. The service recomputes the signature and rejects tokens whose
timestamp is more than `max_skew` seconds from its own clock, so a captured
header is replayable only inside that window.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import time

logger = logging.getLogger(__name__)

HEADER = "X-Internal-Token"


class AuthError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def sign_token(secret: str, *, timestamp: int | None = None, nonce: str | None = None) -> str:
    """Builds a token for `secret`. Clients use the same recipe (see docs/clients)."""
    timestamp_text = str(int(time.time()) if timestamp is None else timestamp)
    nonce = nonce or secrets.token_hex(8)
    signature = hmac.new(secret.encode(), f"{timestamp_text}.{nonce}".encode(), hashlib.sha256).hexdigest()
    return f"{timestamp_text}.{nonce}.{signature}"


def verify_token(
    token: str | None,
    secret: str,
    *,
    max_skew: float = 60.0,
    allow_insecure_no_token: bool = False,
    now: float | None = None,
) -> None:
    """Raises AuthError (503 misconfigured, 401 bad token) or returns None."""
    if not secret:
        if allow_insecure_no_token:
            return
        logger.error("rejecting request: SERVICE_SECRET is not set")
        raise AuthError(503, "service misconfigured: no secret set")
    if not token:
        raise AuthError(401, "missing token")
    try:
        timestamp_text, nonce, signature = token.split(".", 2)
        timestamp = int(timestamp_text)
    except ValueError:
        raise AuthError(401, "malformed token") from None
    expected = hmac.new(secret.encode(), f"{timestamp_text}.{nonce}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise AuthError(401, "invalid token")
    if abs((time.time() if now is None else now) - timestamp) > max_skew:
        raise AuthError(401, "token expired")

"""
Context verification - the trust boundary between the backend and the AI (Phase AI-9).

Contract (the backend implements the signing side):

    token     = "v1." + B64URL(payload) + "." + B64URL(signature)
    signature = Ed25519_sign(backend_private_key, ASCII("v1." + B64URL(payload)))
    payload   = UTF-8 JSON object matching AuthContext (ai/security/context.py)
    B64URL    = base64url without padding

- Asymmetric on purpose: the AI holds only the backend's PUBLIC key, so even a
  compromised AI service cannot mint contexts.
- The backend builds the payload from its own authenticated session and its
  membership tables - never from the end user's request body.
- Tokens are short-lived (expires_at - issued_at <= max_lifetime_seconds) and
  bound to this service by `audience`.
- The token travels on the backend -> AI channel (e.g. a request header set by
  the backend), never inside the user's message.

Any failure raises AuthorizationError: AUTH_CONTEXT_MISSING, AUTH_CONTEXT_EXPIRED,
or AUTH_CONTEXT_INVALID (bad format, bad signature, wrong issuer/audience,
inconsistent payload, inactive user or organization). No partial trust.
"""
import base64
import binascii
import json
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional, Protocol, Union

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from pydantic import ValidationError

from ai.security.context import AuthContext, TrustedAuthContext, _mint_trusted_context
from ai.security.errors import AuthErrorCode, AuthorizationError

TOKEN_VERSION = "v1"
MAX_TOKEN_LENGTH = 16_384


def b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def signing_input(payload_b64: str) -> bytes:
    return f"{TOKEN_VERSION}.{payload_b64}".encode("ascii")


class ContextVerifier(Protocol):
    def verify(self, token: Optional[str]) -> TrustedAuthContext:
        """Return a TrustedAuthContext or raise AuthorizationError. Never returns an unverified context."""


class Ed25519ContextVerifier:
    method = "ed25519-v1"

    def __init__(
        self, public_key: Union[Ed25519PublicKey, bytes], issuer: str, audience: str,
        max_lifetime_seconds: int = 900, clock_skew_seconds: int = 30,
        clock: Optional[Callable[[], datetime]] = None,
    ):
        if isinstance(public_key, (bytes, bytearray)):
            public_key = load_pem_public_key(bytes(public_key))
        if not isinstance(public_key, Ed25519PublicKey):
            raise TypeError("public_key must be an Ed25519 public key")
        if not issuer or not audience:
            raise ValueError("issuer and audience are required")
        self._key, self._issuer, self._audience = public_key, issuer, audience
        self._max_lifetime = timedelta(seconds=max_lifetime_seconds)
        self._skew = timedelta(seconds=clock_skew_seconds)
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def verify(self, token: Optional[str]) -> TrustedAuthContext:
        if token is None or (isinstance(token, str) and not token.strip()):
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_MISSING, "no token")
        if not isinstance(token, str) or len(token) > MAX_TOKEN_LENGTH:
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, "token type or size")
        parts = token.strip().split(".")
        if len(parts) != 3 or parts[0] != TOKEN_VERSION:
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, "token format")
        try:
            payload_raw, signature = b64url_decode(parts[1]), b64url_decode(parts[2])
        except (binascii.Error, ValueError):
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, "token encoding") from None
        try:
            self._key.verify(signature, signing_input(parts[1]))
        except InvalidSignature:
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, "signature") from None

        try:
            data = json.loads(payload_raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("payload is not an object")
            context = AuthContext.model_validate(data)
        except (ValueError, ValidationError, UnicodeDecodeError) as exc:
            # ValidationError text can echo payload values: log only its type
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, f"payload ({type(exc).__name__})") from None

        if context.issuer != self._issuer or context.audience != self._audience:
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, "issuer or audience")
        now = self._clock()
        if context.issued_at > now + self._skew:
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, "issued in the future")
        if context.expires_at - context.issued_at > self._max_lifetime:
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, "lifetime too long")
        if now >= context.expires_at + self._skew:
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_EXPIRED, "expired")
        if context.user_status != "active" or context.organization_status != "active":
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, "user or organization not active")
        return _mint_trusted_context(context, now, self.method)

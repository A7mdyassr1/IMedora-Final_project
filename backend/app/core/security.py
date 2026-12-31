"""Password hashing (Argon2id) and JWT access tokens. No database access here."""
import hashlib
import hmac
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Optional, Tuple

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings
from app.core.exceptions import UnauthorizedError

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """False for a wrong password AND for a non-Argon2 value such as the
    placeholder hash the dev seeds put in users.password_hash."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


@lru_cache
def dummy_hash() -> str:
    """Verified against when the email is unknown, so 'no such user' and
    'wrong password' take about the same time."""
    return _hasher.hash("imedora-timing-equaliser")


# ---- password stamp (Decision 2) -------------------------------------------------------
# Every token carries `pst`, a fingerprint of the user's password hash at login time. The API
# recomputes it on every request, so changing or resetting a password invalidates every token
# issued before. It is an HMAC keyed by a value derived from JWT_SECRET_KEY: it reveals nothing
# about the hash and cannot be forged without the server secret. No database column is needed.
STAMP_CLAIM = "pst"


def password_stamp(password_hash: str) -> str:
    secret = get_settings().jwt_secret_key.get_secret_value().encode()
    key = hmac.new(secret, b"imedora:password-stamp:v1", hashlib.sha256).digest()
    return hmac.new(key, password_hash.encode(), hashlib.sha256).hexdigest()[:32]


def stamp_matches(token_stamp: Optional[str], password_hash: str) -> bool:
    """Constant-time comparison; a token without a stamp never matches."""
    if not token_stamp:
        return False
    # Compare bytes: compare_digest raises on non-ASCII str, which must never turn into a 500.
    return hmac.compare_digest(token_stamp.encode(), password_stamp(password_hash).encode())


# ---- read-only AI data token (Decision 7) ------------------------------------------------
# For one chat request the backend gives the AI service a token of the requesting user that can only READ
# a fixed list of routes (app/core/ai_data_access.py) through the normal endpoints and their scope checks.
# It is a normal token plus `scp = "read"`, `aud = imedora-ai-data`, a unique `jti` (call budget and
# revocation) and `cid` (the signed AI context's correlation id, which every callback must repeat in
# X-Correlation-ID). Short-lived, with a mandatory password stamp. Login tokens carry no `scp` and no `aud`;
# any other `scp` or `aud` value is rejected, so neither kind can pass for the other.
SCOPE_CLAIM = "scp"
READ_ONLY_SCOPE = "read"
AUDIENCE_CLAIM = "aud"
JTI_CLAIM = "jti"
CID_CLAIM = "cid"


@dataclass(frozen=True)
class TokenClaims:
    user_id: uuid.UUID
    password_stamp: Optional[str]
    scope: Optional[str] = None  # None = a normal (full) token; READ_ONLY_SCOPE = the AI data token
    jti: Optional[str] = None
    cid: Optional[str] = None
    expires_at: Optional[float] = None  # seconds since the epoch

    @property
    def read_only(self) -> bool:
        return self.scope == READ_ONLY_SCOPE


@dataclass(frozen=True)
class AiDataToken:
    token: str = field(repr=False)
    jti: str
    cid: str
    expires_in: int

    def __repr__(self) -> str:  # never the token
        return f"AiDataToken(jti={self.jti!r}, cid={self.cid!r}, expires_in={self.expires_in})"


def create_access_token(user_id: uuid.UUID, password_hash: Optional[str] = None) -> Tuple[str, int]:
    """Returns (token, expires_in_seconds). The token carries the user id and, when the
    password hash is given (always, at login), the password stamp. Role and active status
    are re-read from the database on every request."""
    s = get_settings()
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=s.access_token_expire_minutes)
    # `sid` makes every sign-in a token of its own: signing one out never ends another of the same second.
    claims = {"sub": str(user_id), "iat": now, "exp": exp, "sid": uuid.uuid4().hex}
    if password_hash is not None:
        claims[STAMP_CLAIM] = password_stamp(password_hash)
    token = jwt.encode(claims, s.jwt_secret_key.get_secret_value(), algorithm=s.jwt_algorithm)
    return token, s.access_token_expire_minutes * 60


def ai_data_token_ttl_seconds() -> int:
    """AI_DATA_TOKEN_TTL_SECONDS, never longer than the backend waits for the AI service."""
    s = get_settings()
    return max(1, min(s.ai_data_token_ttl_seconds, int(s.ai_service_timeout_seconds)))


def create_ai_token(user_id: uuid.UUID, password_hash: str, correlation_id: str) -> AiDataToken:
    """The read-only data token of `user_id` for ONE AI chat request (Decision 7). `correlation_id` is the
    signed AI context's. The password stamp is mandatory: a password change or reset invalidates it like any
    other token, and deactivation does too (checked on every request). The caller registers the `jti` in the
    ledger (app/core/ai_data_access.py) and revokes it when the chat ends."""
    from app.core.ai_data_access import CID_PATTERN, DATA_TOKEN_AUDIENCE
    if not CID_PATTERN.fullmatch(correlation_id or ""):
        raise ValueError("correlation_id must be a backend correlation id (bk-<32 hex>)")
    s = get_settings()
    now = datetime.now(timezone.utc)
    ttl = ai_data_token_ttl_seconds()
    jti = uuid.uuid4().hex
    claims = {"sub": str(user_id), "iat": now, "exp": now + timedelta(seconds=ttl),
              STAMP_CLAIM: password_stamp(password_hash), SCOPE_CLAIM: READ_ONLY_SCOPE,
              AUDIENCE_CLAIM: DATA_TOKEN_AUDIENCE, JTI_CLAIM: jti, CID_CLAIM: correlation_id}
    token = jwt.encode(claims, s.jwt_secret_key.get_secret_value(), algorithm=s.jwt_algorithm)
    return AiDataToken(token=token, jti=jti, cid=correlation_id, expires_in=ttl)


def decode_token(token: str) -> TokenClaims:
    from app.core.ai_data_access import CID_PATTERN, DATA_TOKEN_AUDIENCE, JTI_PATTERN
    s = get_settings()
    try:
        payload = jwt.decode(
            token,
            s.jwt_secret_key.get_secret_value(),
            algorithms=[s.jwt_algorithm],  # pinned: rejects alg=none and algorithm swaps
            options={"require": ["exp", "sub"], "verify_aud": False},  # audience checked below, per token kind
        )
        stamp = payload.get(STAMP_CLAIM)
        scope = payload.get(SCOPE_CLAIM)
        if scope is None:
            # A login token: none of the data-token claims may appear on it.
            if any(k in payload for k in (AUDIENCE_CLAIM, JTI_CLAIM, CID_CLAIM)):
                raise ValueError("unexpected claims on a login token")
            jti = cid = None
        elif scope == READ_ONLY_SCOPE:
            if payload.get(AUDIENCE_CLAIM) != DATA_TOKEN_AUDIENCE:
                raise ValueError("wrong audience")
            jti, cid = payload.get(JTI_CLAIM), payload.get(CID_CLAIM)
            if not (isinstance(jti, str) and JTI_PATTERN.fullmatch(jti)):
                raise ValueError("invalid jti")
            if not (isinstance(cid, str) and CID_PATTERN.fullmatch(cid)):
                raise ValueError("invalid cid")
        else:
            raise ValueError("unknown token scope")
        return TokenClaims(user_id=uuid.UUID(payload["sub"]), password_stamp=stamp if isinstance(stamp, str) else None,
                           scope=scope, jti=jti, cid=cid, expires_at=float(payload["exp"]))
    except (jwt.PyJWTError, ValueError, KeyError, TypeError, AttributeError):
        raise UnauthorizedError("Invalid or expired token.")


def decode_access_token(token: str) -> uuid.UUID:
    """The user id only (signature and expiry checked). Kept for existing callers."""
    return decode_token(token).user_id

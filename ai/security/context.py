"""
Authorization context (Phase AI-9).

Two layers:

AuthContext
    The identity and permission data issued by the backend for ONE request:
    who the user is, their organization, the hospitals they may access and what
    they may do in each. Immutable (frozen pydantic model, frozenset/tuple fields)
    and internally consistent (validated on construction).

TrustedAuthContext
    An AuthContext that a ContextVerifier has verified (signature, issuer,
    audience, expiry, status). It can only be created by a verifier - its
    constructor refuses everyone else - and it cannot be modified afterwards.
    The authorization engine accepts ONLY TrustedAuthContext. A context the AI
    built itself (from a prompt, chat history, tool output or LLM arguments) is
    never trusted, however it was filled in.

Note: inside one Python process, determined in-process code could still forge
objects. The real trust boundary is the signed token at the backend -> AI
interface (ai/security/verification.py); this class makes accidental trust of
an unverified object impossible, which is what matters for agents and tools.
"""
from datetime import datetime, timezone
from typing import FrozenSet, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ai.security.permissions import (
    HOSPITAL_PERMISSIONS, ORGANIZATION_PERMISSIONS, PLATFORM_PERMISSIONS,
)
from ai.tools.validation import ID_PATTERN

CONTEXT_VERSION = "1"


def _check_id(value: str, what: str) -> str:
    if not isinstance(value, str) or not ID_PATTERN.fullmatch(value):
        raise ValueError(f"{what} is not a valid identifier")
    return value


def _check_permissions(values: FrozenSet[str], allowed: frozenset, level: str) -> FrozenSet[str]:
    unknown = set(values) - set(allowed)
    if unknown:
        raise ValueError(f"unsupported {level} permission code(s): {sorted(unknown)}")
    return values


class HospitalGrant(BaseModel):
    """Access to one hospital: which permissions the user holds there."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    hospital_id: str
    organization_id: str
    permissions: FrozenSet[str] = Field(default_factory=frozenset)

    @field_validator("hospital_id", "organization_id")
    @classmethod
    def _ids(cls, v: str, info) -> str:
        return _check_id(v, info.field_name)

    @field_validator("permissions")
    @classmethod
    def _perms(cls, v: FrozenSet[str]) -> FrozenSet[str]:
        return _check_permissions(v, HOSPITAL_PERMISSIONS, "hospital")


class AuthContext(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # contract / metadata
    context_version: Literal["1"]
    issuer: str = Field(min_length=1, max_length=200)
    audience: str = Field(min_length=1, max_length=200)
    correlation_id: str
    issued_at: datetime
    expires_at: datetime

    # identity
    user_id: str
    user_status: Literal["active", "inactive"]
    platform_role: Literal["none", "platform_owner"] = "none"
    platform_permissions: FrozenSet[str] = Field(default_factory=frozenset)

    # organization
    organization_id: str
    organization_status: Literal["active", "inactive"]
    organization_permissions: FrozenSet[str] = Field(default_factory=frozenset)

    # hospitals
    hospitals: Tuple[HospitalGrant, ...] = ()
    active_hospital_id: Optional[str] = None

    @field_validator("correlation_id", "user_id", "organization_id")
    @classmethod
    def _ids(cls, v: str, info) -> str:
        return _check_id(v, info.field_name)

    @field_validator("issued_at", "expires_at")
    @classmethod
    def _aware(cls, v: datetime, info) -> datetime:
        if v.tzinfo is None:
            raise ValueError(f"{info.field_name} must include a timezone")
        return v.astimezone(timezone.utc)

    @field_validator("organization_permissions")
    @classmethod
    def _org_perms(cls, v: FrozenSet[str]) -> FrozenSet[str]:
        return _check_permissions(v, ORGANIZATION_PERMISSIONS, "organization")

    @field_validator("platform_permissions")
    @classmethod
    def _platform_perms(cls, v: FrozenSet[str]) -> FrozenSet[str]:
        return _check_permissions(v, PLATFORM_PERMISSIONS, "platform")

    @model_validator(mode="after")
    def _consistent(self) -> "AuthContext":
        if self.expires_at <= self.issued_at:
            raise ValueError("expires_at must be after issued_at")
        ids = [g.hospital_id for g in self.hospitals]
        if len(ids) != len(set(ids)):
            raise ValueError("a hospital appears more than once")
        foreign = [g.hospital_id for g in self.hospitals if g.organization_id != self.organization_id]
        if foreign:
            raise ValueError("hospital grant(s) belong to a different organization")
        if self.active_hospital_id is not None:
            _check_id(self.active_hospital_id, "active_hospital_id")
            if self.active_hospital_id not in ids:
                raise ValueError("active_hospital_id is not one of the authorized hospitals")
        if self.platform_role == "none" and self.platform_permissions:
            raise ValueError("platform permissions require a platform role")
        return self

    # ---- read helpers (no behaviour that could widen access) ----
    @property
    def authorized_hospital_ids(self) -> FrozenSet[str]:
        return frozenset(g.hospital_id for g in self.hospitals)

    def permissions_in(self, hospital_id: str) -> FrozenSet[str]:
        for g in self.hospitals:
            if g.hospital_id == hospital_id:
                return g.permissions
        return frozenset()

    def hospitals_with(self, permission: str) -> Tuple[str, ...]:
        return tuple(sorted(g.hospital_id for g in self.hospitals if permission in g.permissions))


_MINT_KEY = object()  # only ContextVerifier implementations in this package use it


class TrustedAuthContext:
    """A verified AuthContext. Created only by a ContextVerifier; immutable."""
    __slots__ = ("_context", "_verified_at", "_verified_by")

    def __init__(self, context: AuthContext, verified_at: datetime, verified_by: str, *, _mint_key: object = None):
        if _mint_key is not _MINT_KEY:
            raise TypeError("TrustedAuthContext can only be created by a ContextVerifier")
        if not isinstance(context, AuthContext):
            raise TypeError("context must be an AuthContext")
        object.__setattr__(self, "_context", context)
        object.__setattr__(self, "_verified_at", verified_at)
        object.__setattr__(self, "_verified_by", verified_by)

    def __setattr__(self, name, value):
        raise AttributeError("TrustedAuthContext is immutable")

    def __delattr__(self, name):
        raise AttributeError("TrustedAuthContext is immutable")

    def __reduce__(self):  # no pickling/copy round-trip that could bypass the constructor check
        raise TypeError("TrustedAuthContext cannot be serialized; pass the signed token instead")

    @property
    def context(self) -> AuthContext:
        return self._context

    @property
    def verified_at(self) -> datetime:
        return self._verified_at

    @property
    def verified_by(self) -> str:
        return self._verified_by

    @property
    def correlation_id(self) -> str:
        return self._context.correlation_id

    def is_expired(self, now: Optional[datetime] = None) -> bool:
        return (now or datetime.now(timezone.utc)) >= self._context.expires_at

    def __repr__(self) -> str:  # identifiers only - no permissions dump in logs/tracebacks
        c = self._context
        return f"TrustedAuthContext(user={c.user_id}, org={c.organization_id}, cid={c.correlation_id})"


def _mint_trusted_context(context: AuthContext, verified_at: datetime, verified_by: str) -> TrustedAuthContext:
    """Private to ai.security: called only by ContextVerifier implementations after full verification."""
    return TrustedAuthContext(context, verified_at, verified_by, _mint_key=_MINT_KEY)

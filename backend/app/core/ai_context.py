"""Signed request context for the AI service (integration of B9 with AI-11.2).

The AI service accepts a chat only with a context the backend signed for that one request
(`ai/security/verification.py`, `ai/runtime/trust.py`): an AI-9 "v1" token in the header
`X-IMedora-Context`. It says who asks and which hospitals' data the AI may read for them, and the AI
enforces exactly that scope on every tool call. Tokens are Ed25519-signed with the backend's PRIVATE
key; the AI holds only the public key. Each token is accepted once (replay protection) and only
until it expires, so a new one is signed for every HTTP request, retries included.

Token: "v1." + base64url(JSON payload) + "." + base64url(Ed25519 signature over "v1." + payload),
base64url WITHOUT padding - the only representation the AI accepts.

Scope (never wider than what the backend itself lets the user read - app/core/access.py and the
read rules of the services):

    role                 hospitals in the context              hospital permissions   organization
    -------------------  ------------------------------------  ---------------------  -------------------------
    admin                every active hospital of the org      all read permissions   knowledge, documents,
                                                                                      cross_hospital
    biomedical_engineer  own hospital                          all read permissions   knowledge, documents
    technician           own hospital                          all read permissions   knowledge, documents
    department_user      none                                  none                   knowledge, documents

The AI scopes hospital data by HOSPITAL only. A department user may read only their own department's
devices and their own tickets in the backend, which a hospital grant cannot express, so they get no
hospital grant at all: the assistant answers them from general device knowledge and documents only.

This module depends on the standard library and `cryptography` only (no `app.*` import), so the AI
test suite can check these tokens against the AI's real verifier.
"""
import base64
import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

CONTEXT_HEADER = "X-IMedora-Context"
TOKEN_VERSION = "v1"
CONTEXT_VERSION = "1"
# The AI refuses longer tokens (ai/security/verification.py MAX_TOKEN_LENGTH) and longer lifetimes
# (AI_AUTH max lifetime, default 900 s).
MAX_TOKEN_LENGTH = 16_384
MAX_LIFETIME_SECONDS = 900

# Permission codes of the AI (ai/security/permissions.py). All of them are read permissions.
HOSPITAL_READ_PERMISSIONS = ("analytics:read", "device:read", "inventory:read", "maintenance:read", "qa:read",
                             "risk:read", "ticket:read")
KNOWLEDGE_READ, DOCUMENTS_READ, CROSS_HOSPITAL_READ = "knowledge:read", "documents:read", "cross_hospital:read"

ADMIN, ENGINEER, TECHNICIAN, DEPARTMENT_USER = "admin", "biomedical_engineer", "technician", "department_user"
_HOSPITAL_STAFF = frozenset({ENGINEER, TECHNICIAN})


class AiContextKeyError(Exception):
    """The configured signing key cannot be used. The message never contains key material."""


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def build_context(*, role: str, user_id: str, organization_id: str, own_hospital_id: str,
                  organization_hospital_ids: Sequence[str], issuer: str, audience: str,
                  issued_at: datetime, ttl_seconds: int, correlation_id: Optional[str] = None) -> Dict:
    """The AI-9 context payload for one request (see the table above). Unknown roles grant nothing."""
    if issued_at.tzinfo is None:
        raise ValueError("issued_at must be timezone-aware")
    if not 1 <= ttl_seconds <= MAX_LIFETIME_SECONDS:
        raise ValueError(f"ttl_seconds must be between 1 and {MAX_LIFETIME_SECONDS}")
    organization_permissions: List[str] = [KNOWLEDGE_READ, DOCUMENTS_READ]
    if role == ADMIN:
        hospital_ids = sorted(set(organization_hospital_ids))
        organization_permissions.append(CROSS_HOSPITAL_READ)
    elif role in _HOSPITAL_STAFF:
        hospital_ids = [own_hospital_id]
    else:  # department_user, or a role this mapping does not know: no hospital data at all
        hospital_ids = []
        if role != DEPARTMENT_USER:
            organization_permissions = []
    issued_at = issued_at.astimezone(timezone.utc)
    return {
        "context_version": CONTEXT_VERSION,
        "issuer": issuer,
        "audience": audience,
        "correlation_id": correlation_id or f"bk-{uuid.uuid4().hex}",
        "issued_at": issued_at.isoformat(),
        "expires_at": (issued_at + timedelta(seconds=ttl_seconds)).isoformat(),
        "user_id": user_id,
        "user_status": "active",           # only an authenticated, active user reaches the chat
        "platform_role": "none",
        "platform_permissions": [],
        "organization_id": organization_id,
        "organization_status": "active",
        "organization_permissions": sorted(organization_permissions),
        "hospitals": [{"hospital_id": h, "organization_id": organization_id,
                       "permissions": list(HOSPITAL_READ_PERMISSIONS)} for h in hospital_ids],
        "active_hospital_id": own_hospital_id if own_hospital_id in hospital_ids else None,
    }


class AiContextSigner:
    """Signs AI-9 v1 context tokens with the backend's Ed25519 private key."""

    def __init__(self, private_key: Ed25519PrivateKey, issuer: str, audience: str, ttl_seconds: int,
                 clock: Optional[Callable[[], datetime]] = None):
        if not isinstance(private_key, Ed25519PrivateKey):
            raise AiContextKeyError("The AI context signing key is not an Ed25519 private key.")
        if not issuer or not audience:
            raise ValueError("issuer and audience are required")
        if not 1 <= ttl_seconds <= MAX_LIFETIME_SECONDS:
            raise ValueError(f"ttl_seconds must be between 1 and {MAX_LIFETIME_SECONDS}")
        self._key, self.issuer, self.audience, self.ttl_seconds = private_key, issuer, audience, ttl_seconds
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    @classmethod
    def from_pem_file(cls, path: Path, issuer: str, audience: str, ttl_seconds: int) -> "AiContextSigner":
        """Load an UNENCRYPTED PEM Ed25519 private key. Errors name the problem, never the content."""
        try:
            data = Path(path).read_bytes()
        except OSError:
            raise AiContextKeyError("The AI context signing key file could not be read.") from None
        try:
            key = load_pem_private_key(data, password=None)
        except TypeError:
            raise AiContextKeyError("The AI context signing key is encrypted; an unencrypted PEM key is required.") from None
        except Exception:  # noqa: BLE001 - any parse failure (ValueError, UnsupportedAlgorithm...): never echo it
            raise AiContextKeyError("The AI context signing key file is not a PEM private key.") from None
        if not isinstance(key, Ed25519PrivateKey):
            raise AiContextKeyError("The AI context signing key is not an Ed25519 private key.")
        return cls(key, issuer, audience, ttl_seconds)

    def sign(self, payload: Dict) -> str:
        payload_b64 = b64url(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
        signature = self._key.sign(f"{TOKEN_VERSION}.{payload_b64}".encode("ascii"))
        return f"{TOKEN_VERSION}.{payload_b64}.{b64url(signature)}"

    def token_for(self, *, role: str, user_id: str, organization_id: str, own_hospital_id: str,
                  organization_hospital_ids: Sequence[str] = (), correlation_id: Optional[str] = None) -> str:
        """A fresh, single-use token for one HTTP request to the AI service. `correlation_id`: the request's
        (bk-<hex>), shared with the Decision 7 data token; a new one is generated when omitted.

        If an administrator's organization has so many hospitals that the token would exceed what the
        AI accepts, the context is narrowed to their own hospital: never wider, and the chat still works."""
        common = dict(role=role, user_id=user_id, organization_id=organization_id, own_hospital_id=own_hospital_id,
                      issuer=self.issuer, audience=self.audience, issued_at=self._clock(),
                      ttl_seconds=self.ttl_seconds, correlation_id=correlation_id)
        token = self.sign(build_context(organization_hospital_ids=organization_hospital_ids, **common))
        if len(token) > MAX_TOKEN_LENGTH:
            token = self.sign(build_context(organization_hospital_ids=[own_hospital_id], **common))
        return token

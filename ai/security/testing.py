"""
Local context issuer - for TESTS and LOCAL DEVELOPMENT only (Phase AI-9).

It plays the backend's role: it creates its own throw-away Ed25519 key pair and
signs AuthContext payloads, so tests exercise the real verification path instead
of bypassing it. Tokens it signs verify only with ITS verifier (its own public
key); a production verifier configured with the backend's public key rejects them.

Nothing in the production code path imports this module.
"""
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, Optional

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ai.security.context import TrustedAuthContext
from ai.security.permissions import HOSPITAL_PERMISSIONS, ORGANIZATION_PERMISSIONS
from ai.security.verification import Ed25519ContextVerifier, b64url_encode, signing_input

TEST_ISSUER = "imedora-backend-local"
TEST_AUDIENCE = "imedora-ai"


def grant(hospital_id: str, permissions: Iterable[str] = HOSPITAL_PERMISSIONS, organization_id: str = "org-1") -> dict:
    return {"hospital_id": hospital_id, "organization_id": organization_id, "permissions": sorted(permissions)}


class LocalContextIssuer:
    def __init__(self, issuer: str = TEST_ISSUER, audience: str = TEST_AUDIENCE):
        self._private_key = Ed25519PrivateKey.generate()
        self.issuer, self.audience = issuer, audience

    def verifier(self, **options: Any) -> Ed25519ContextVerifier:
        return Ed25519ContextVerifier(self._private_key.public_key(), self.issuer, self.audience, **options)

    def payload(self, **overrides: Any) -> Dict[str, Any]:
        """Default: an active user of org-1 with every read permission in h1 and h2, no active hospital."""
        now = datetime.now(timezone.utc)
        base = {
            "context_version": "1", "issuer": self.issuer, "audience": self.audience,
            "correlation_id": f"req-{uuid.uuid4().hex[:12]}",
            "issued_at": now.isoformat(), "expires_at": (now + timedelta(minutes=5)).isoformat(),
            "user_id": "user-1", "user_status": "active", "platform_role": "none", "platform_permissions": [],
            "organization_id": "org-1", "organization_status": "active",
            "organization_permissions": sorted(ORGANIZATION_PERMISSIONS),
            "hospitals": [grant("h1"), grant("h2")], "active_hospital_id": None,
        }
        base.update(overrides)
        return base

    def sign(self, payload: Dict[str, Any]) -> str:
        payload_b64 = b64url_encode(json.dumps(payload, default=str).encode("utf-8"))
        signature = self._private_key.sign(signing_input(payload_b64))
        return f"v1.{payload_b64}.{b64url_encode(signature)}"

    def token(self, **overrides: Any) -> str:
        return self.sign(self.payload(**overrides))

    def trusted(self, verifier: Optional[Ed25519ContextVerifier] = None, **overrides: Any) -> TrustedAuthContext:
        return (verifier or self.verifier()).verify(self.token(**overrides))

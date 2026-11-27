"""B9 x AI-11.2 - the context the backend signs for the AI service (app/core/ai_context.py), without a
database. The AI side checks the same tokens with its real verifier in ai/tests/test_backend_context_contract.py.

What matters: the format is the one canonical AI-9 v1 form, every request gets a new context, and the scope
is never wider than what the backend itself lets the user read.
"""
import base64
import json
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, generate_private_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.core.ai_context import (
    CROSS_HOSPITAL_READ, DOCUMENTS_READ, HOSPITAL_READ_PERMISSIONS, KNOWLEDGE_READ, MAX_TOKEN_LENGTH,
    AiContextKeyError, AiContextSigner, build_context,
)
from app.core.roles import Role

KEY = Ed25519PrivateKey.generate()
NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)
ORG_HOSPITALS = ["h-1", "h-2", "h-3"]


def _ctx(role, **kw):
    base = dict(role=role, user_id="u-1", organization_id="o-1", own_hospital_id="h-1",
                organization_hospital_ids=ORG_HOSPITALS, issuer="imedora-backend", audience="imedora-ai",
                issued_at=NOW, ttl_seconds=60)
    return build_context(**{**base, **kw})


def _decode(token):
    version, payload, signature = token.split(".")
    pad = lambda s: s + "=" * (-len(s) % 4)  # noqa: E731
    KEY.public_key().verify(base64.urlsafe_b64decode(pad(signature)), f"{version}.{payload}".encode())
    return json.loads(base64.urlsafe_b64decode(pad(payload)))


def test_every_backend_role_is_mapped():
    assert {r.value for r in Role} == {"admin", "biomedical_engineer", "technician", "department_user"}


def test_admin_reads_every_active_hospital_of_the_organization():
    c = _ctx("admin")
    assert [h["hospital_id"] for h in c["hospitals"]] == ORG_HOSPITALS
    assert all(set(h["permissions"]) == set(HOSPITAL_READ_PERMISSIONS) and h["organization_id"] == "o-1"
               for h in c["hospitals"])
    assert set(c["organization_permissions"]) == {KNOWLEDGE_READ, DOCUMENTS_READ, CROSS_HOSPITAL_READ}
    assert c["active_hospital_id"] == "h-1"


@pytest.mark.parametrize("role", ["biomedical_engineer", "technician"])
def test_hospital_staff_read_their_own_hospital_only(role):
    c = _ctx(role)
    assert [h["hospital_id"] for h in c["hospitals"]] == ["h-1"]          # never another hospital of the org
    assert set(c["organization_permissions"]) == {KNOWLEDGE_READ, DOCUMENTS_READ}   # no cross-hospital
    assert c["active_hospital_id"] == "h-1"


def test_department_users_get_no_hospital_data():
    """The backend limits them to their department's devices and their own tickets; a hospital grant would be
    wider, so they get none: general knowledge and documents only."""
    c = _ctx("department_user")
    assert c["hospitals"] == [] and c["active_hospital_id"] is None
    assert set(c["organization_permissions"]) == {KNOWLEDGE_READ, DOCUMENTS_READ}


def test_an_unknown_role_grants_nothing():
    c = _ctx("viewer")
    assert (c["hospitals"], c["organization_permissions"], c["active_hospital_id"]) == ([], [], None)


def test_identity_lifetime_and_contract_fields():
    c = _ctx("technician", correlation_id="bk-fixed")
    assert {k: c[k] for k in ("context_version", "issuer", "audience", "correlation_id", "user_id", "user_status",
                              "platform_role", "platform_permissions", "organization_id", "organization_status")} == {
        "context_version": "1", "issuer": "imedora-backend", "audience": "imedora-ai", "correlation_id": "bk-fixed",
        "user_id": "u-1", "user_status": "active", "platform_role": "none", "platform_permissions": [],
        "organization_id": "o-1", "organization_status": "active"}
    assert datetime.fromisoformat(c["expires_at"]) - datetime.fromisoformat(c["issued_at"]) == timedelta(seconds=60)
    assert datetime.fromisoformat(c["issued_at"]).tzinfo is not None
    for bad in (dict(ttl_seconds=0), dict(ttl_seconds=901), dict(issued_at=NOW.replace(tzinfo=None))):
        with pytest.raises(ValueError):
            _ctx("technician", **bad)


def test_tokens_are_canonical_signed_and_single_use():
    signer = AiContextSigner(KEY, "imedora-backend", "imedora-ai", 60, clock=lambda: NOW)
    a = signer.token_for(role="technician", user_id="u-1", organization_id="o-1", own_hospital_id="h-1")
    b = signer.token_for(role="technician", user_id="u-1", organization_id="o-1", own_hospital_id="h-1")
    assert a != b                                                          # a new correlation id every time
    for token in (a, b):
        parts = token.split(".")
        assert len(parts) == 3 and parts[0] == "v1" and "=" not in token and token.strip() == token
        assert all(set(p) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_") for p in parts[1:])
        assert _decode(token)["user_id"] == "u-1"


def test_a_huge_organization_narrows_an_admin_to_their_own_hospital():
    signer = AiContextSigner(KEY, "imedora-backend", "imedora-ai", 60)
    many = [f"00000000-0000-0000-0000-{i:012d}" for i in range(200)]
    token = signer.token_for(role="admin", user_id="u-1", organization_id="o-1", own_hospital_id=many[7],
                             organization_hospital_ids=many)
    assert len(token) <= MAX_TOKEN_LENGTH
    assert [h["hospital_id"] for h in _decode(token)["hospitals"]] == [many[7]]   # narrower, never wider


def _pem(tmp_path, key, password=None, name="backend_context_private.pem"):
    enc = serialization.BestAvailableEncryption(password) if password else serialization.NoEncryption()
    path = tmp_path / name
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, enc))
    return path


def test_the_key_file_is_loaded_and_bad_keys_are_refused_without_echo(tmp_path):
    signer = AiContextSigner.from_pem_file(_pem(tmp_path, KEY), "imedora-backend", "imedora-ai", 60)
    assert _decode(signer.token_for(role="admin", user_id="u", organization_id="o", own_hospital_id="h",
                                    organization_hospital_ids=["h"]))["hospitals"][0]["hospital_id"] == "h"
    public = tmp_path / "public.pem"
    public.write_bytes(KEY.public_key().public_bytes(serialization.Encoding.PEM,
                                                     serialization.PublicFormat.SubjectPublicKeyInfo))
    garbage = tmp_path / "garbage.pem"
    garbage.write_text("-----BEGIN PRIVATE KEY-----\nSECRET-KEY-MATERIAL\n-----END PRIVATE KEY-----\n")
    for path, match in [(tmp_path / "missing.pem", "could not be read"), (public, "not a PEM private key"),
                        (garbage, "not a PEM private key"), (_pem(tmp_path, KEY, b"pw", "enc.pem"), "encrypted"),
                        (_pem(tmp_path, generate_private_key(SECP256R1()), name="ec.pem"), "not an Ed25519")]:
        with pytest.raises(AiContextKeyError, match=match) as e:
            AiContextSigner.from_pem_file(path, "imedora-backend", "imedora-ai", 60)
        assert "SECRET-KEY-MATERIAL" not in str(e.value) and e.value.__cause__ is None

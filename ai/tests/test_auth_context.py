"""
Phase AI-9 tests: AuthContext and context verification (the backend -> AI trust boundary).

Run with:
    python -m pytest ai/tests/test_auth_context.py -v

Every context here is signed with a real Ed25519 key by LocalContextIssuer and verified
by the production verifier - the tests go through the same path as real requests.
"""
import copy
import pickle
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from ai.security.authorization import AuthorizationEngine
from ai.security.context import AuthContext, TrustedAuthContext
from ai.security.errors import AuthConfigurationError, AuthErrorCode, AuthorizationError
from ai.security.settings import AuthSettings, build_verifier
from ai.security.testing import LocalContextIssuer, grant
from ai.security.verification import b64url_decode, b64url_encode

ISSUER = LocalContextIssuer()
NOW = datetime.now(timezone.utc)


def denied(code, token, verifier=None):
    with pytest.raises(AuthorizationError) as exc:
        (verifier or ISSUER.verifier()).verify(token)
    assert exc.value.code == code
    return exc.value


# ---------------------------------------------------------------------
# Valid contexts
# ---------------------------------------------------------------------
def test_a_signed_context_verifies_into_a_trusted_context():
    trusted = ISSUER.trusted()
    assert isinstance(trusted, TrustedAuthContext) and trusted.verified_by == "ed25519-v1"
    assert trusted.context.authorized_hospital_ids == {"h1", "h2"} and trusted.correlation_id.startswith("req-")


def test_multiple_hospitals_with_different_permissions():
    trusted = ISSUER.trusted(hospitals=[grant("h1", ["device:read", "ticket:read"]), grant("h2", ["device:read"])])
    c = trusted.context
    assert c.permissions_in("h1") == {"device:read", "ticket:read"} and c.permissions_in("h2") == {"device:read"}
    assert c.hospitals_with("ticket:read") == ("h1",) and c.permissions_in("h9") == frozenset()


def test_an_active_hospital_must_be_one_of_the_authorized_hospitals():
    assert ISSUER.trusted(active_hospital_id="h2").context.active_hospital_id == "h2"
    denied(AuthErrorCode.AUTH_CONTEXT_INVALID, ISSUER.token(active_hospital_id="h3"))


# ---------------------------------------------------------------------
# Missing / malformed / forged tokens
# ---------------------------------------------------------------------
@pytest.mark.parametrize("token", [None, "", "   "])
def test_missing_context(token):
    denied(AuthErrorCode.AUTH_CONTEXT_MISSING, token)


@pytest.mark.parametrize("token", ["garbage", "v1.only-two", "v2.abc.def", "v1.!!!.???", 123, "v1." + "a" * 20_000 + ".b"])
def test_malformed_tokens(token):
    denied(AuthErrorCode.AUTH_CONTEXT_INVALID, token)


def test_a_modified_payload_breaks_the_signature():
    version, payload, signature = ISSUER.token().split(".")
    raw = b64url_decode(payload).replace(b'"user-1"', b'"user-2"')
    denied(AuthErrorCode.AUTH_CONTEXT_INVALID, f"{version}.{b64url_encode(raw)}.{signature}")


def test_a_token_signed_by_another_key_is_rejected():
    impostor = LocalContextIssuer()  # same issuer name, different private key
    denied(AuthErrorCode.AUTH_CONTEXT_INVALID, impostor.token())


def test_an_unsigned_json_payload_is_never_trusted():
    payload = b64url_encode(b'{"context_version": "1"}')
    denied(AuthErrorCode.AUTH_CONTEXT_INVALID, f"v1.{payload}.")


@pytest.mark.parametrize("field, value", [("issuer", "someone-else"), ("audience", "another-service")])
def test_wrong_issuer_or_audience(field, value):
    denied(AuthErrorCode.AUTH_CONTEXT_INVALID, ISSUER.token(**{field: value}))


# ---------------------------------------------------------------------
# Time
# ---------------------------------------------------------------------
def test_expired_context():
    token = ISSUER.token(issued_at=(NOW - timedelta(minutes=10)).isoformat(),
                         expires_at=(NOW - timedelta(minutes=5)).isoformat())
    denied(AuthErrorCode.AUTH_CONTEXT_EXPIRED, token)


def test_a_context_that_lives_too_long_is_rejected():
    denied(AuthErrorCode.AUTH_CONTEXT_INVALID, ISSUER.token(expires_at=(NOW + timedelta(days=1)).isoformat()))


def test_a_context_issued_in_the_future_is_rejected():
    denied(AuthErrorCode.AUTH_CONTEXT_INVALID, ISSUER.token(issued_at=(NOW + timedelta(hours=1)).isoformat(),
                                                           expires_at=(NOW + timedelta(hours=1, minutes=5)).isoformat()))


def test_naive_timestamps_are_rejected():
    denied(AuthErrorCode.AUTH_CONTEXT_INVALID, ISSUER.token(issued_at=NOW.replace(tzinfo=None).isoformat()))


def test_a_context_that_expires_during_a_request_is_refused_by_the_engine():
    trusted = ISSUER.trusted()
    later = AuthorizationEngine(clock=lambda: trusted.context.expires_at + timedelta(seconds=1))
    assert later.check_context(trusted).code == AuthErrorCode.AUTH_CONTEXT_EXPIRED


# ---------------------------------------------------------------------
# Consistency of the payload
# ---------------------------------------------------------------------
@pytest.mark.parametrize("overrides", [
    {"user_status": "inactive"},
    {"organization_status": "inactive"},
    {"hospitals": [grant("h1"), grant("h3", organization_id="org-2")]},     # hospital of another organization
    {"hospitals": [grant("h1"), grant("h1")]},                              # duplicated hospital
    {"hospitals": [grant("h1", ["device:write"])]},                         # unsupported permission
    {"hospitals": [grant("h1", ["knowledge:read"])]},                       # organization permission at hospital level
    {"organization_permissions": ["device:read"]},                          # hospital permission at organization level
    {"platform_permissions": ["anything"]},                                 # no platform permissions are defined
    {"platform_role": "super_admin"},                                       # undefined role
    {"user_id": "../../etc"},                                               # bad identifier
    {"context_version": "2"},
    {"is_authenticated": True},                                             # unknown fields are not ignored
    {"is_admin": True},
])
def test_inconsistent_or_unsupported_contexts_fail_closed(overrides):
    denied(AuthErrorCode.AUTH_CONTEXT_INVALID, ISSUER.token(**overrides))


def test_a_platform_owner_without_hospitals_is_a_valid_context_with_no_hospital_access():
    c = ISSUER.trusted(platform_role="platform_owner", hospitals=[]).context
    assert c.platform_role == "platform_owner" and c.authorized_hospital_ids == frozenset()


# ---------------------------------------------------------------------
# Immutability and provenance
# ---------------------------------------------------------------------
def test_the_context_cannot_be_modified():
    trusted = ISSUER.trusted()
    with pytest.raises(Exception):
        trusted.context.organization_id = "org-2"
    with pytest.raises(AttributeError):
        trusted.context.hospitals[0].permissions.add("inventory:read")  # frozenset
    with pytest.raises(TypeError):
        trusted.context.hospitals[0] = grant("h9")  # tuple
    with pytest.raises(AttributeError):
        trusted._context = trusted.context  # type: ignore[misc]
    with pytest.raises(AttributeError):
        del trusted._context


def test_a_trusted_context_can_only_come_from_a_verifier():
    context = ISSUER.trusted().context
    with pytest.raises(TypeError):
        TrustedAuthContext(context, NOW, "me")
    with pytest.raises(TypeError):
        pickle.dumps(ISSUER.trusted())
    with pytest.raises(TypeError):
        copy.copy(ISSUER.trusted())


def test_a_self_built_or_copied_context_is_not_trusted_by_the_engine():
    engine = AuthorizationEngine()
    real = ISSUER.trusted()
    widened = real.context.model_copy(update={"hospitals": ()})
    hand_built = AuthContext.model_validate(ISSUER.payload())
    for candidate in (real.context, widened, hand_built, {"is_authenticated": True}):
        assert engine.check_context(candidate).code == AuthErrorCode.AUTH_CONTEXT_INVALID
    assert engine.check_context(None).code == AuthErrorCode.AUTH_CONTEXT_MISSING
    assert engine.check_context(real).allowed


def test_errors_never_echo_the_token_or_payload():
    token = ISSUER.token(user_id="../secret-user")
    error = denied(AuthErrorCode.AUTH_CONTEXT_INVALID, token)
    assert "secret-user" not in str(error) and token not in str(error) and "secret-user" not in error.detail


# ---------------------------------------------------------------------
# Configuration fails closed
# ---------------------------------------------------------------------
def test_without_a_configured_public_key_no_context_can_be_verified():
    with pytest.raises(AuthConfigurationError):
        build_verifier(AuthSettings(public_key_file=None))


def test_the_verifier_can_be_configured_from_a_public_key_file(tmp_path):
    key = Ed25519PrivateKey.generate()
    pem = tmp_path / "backend_public.pem"
    pem.write_bytes(key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    verifier = build_verifier(AuthSettings(public_key_file=pem, issuer=ISSUER.issuer, audience=ISSUER.audience))
    denied(AuthErrorCode.AUTH_CONTEXT_INVALID, ISSUER.token(), verifier)  # ISSUER's key is not the configured one

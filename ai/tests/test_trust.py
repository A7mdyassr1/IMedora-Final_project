"""Phase AI-11.2: key rotation and single-use (replay) protection around the AI-9 v1 verifier.

All keys are generated per test; no real key or .env is read. Tokens are signed exactly as the AI-9
contract describes (v1 + base64url payload + Ed25519 signature)."""
import hashlib
import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, cast

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from ai.runtime.errors import ConfigurationError, StartupError
from ai.runtime.startup import start_ai_runtime
from ai.runtime.trust import (
    MAX_PREVIOUS_KEYS, NON_CANONICAL_DETAIL, SIGNATURE_FAILURE_DETAIL, MultiKeyContextVerifier, ReplayCapacityExceeded,
    ReplayGuardVerifier, TokenReplayCache, TrustSettings, build_trusted_verifier, canonical_signed_portion,
)
from ai.agents.orchestrator import Orchestrator
from ai.models.agent import ExecutionStatus
from ai.security.errors import AuthConfigurationError, AuthErrorCode, AuthorizationError
from ai.security.settings import AuthSettings
from ai.security.testing import LocalContextIssuer
from ai.security.verification import Ed25519ContextVerifier, b64url_encode, signing_input

ISSUER, AUDIENCE = "imedora-backend", "imedora-ai"
T0 = datetime(2026, 11, 17, 12, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self, now=T0):
        self.now = now

    def __call__(self):
        return self.now


def sign(key: Ed25519PrivateKey, **overrides) -> str:
    payload = LocalContextIssuer(issuer=ISSUER, audience=AUDIENCE).payload(**overrides)
    body = b64url_encode(json.dumps(payload, default=str).encode("utf-8"))
    return f"v1.{body}.{b64url_encode(key.sign(signing_input(body)))}"


def at(minutes=0, **overrides):
    """Payload times relative to T0 (issued at T0, valid 5 minutes)."""
    return dict(issued_at=(T0 + timedelta(minutes=minutes)).isoformat(),
                expires_at=(T0 + timedelta(minutes=minutes + 5)).isoformat(), **overrides)


def public_pem(key: Ed25519PrivateKey, path: Path) -> Path:
    path.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
                                                   serialization.PublicFormat.SubjectPublicKeyInfo))
    return path


def private_pem(key: Ed25519PrivateKey, path: Path) -> Path:
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
    return path


@pytest.fixture(autouse=True)
def hermetic(tmp_path, monkeypatch):
    """Never read the repository's real .env / ai/.env - not even their key names."""
    from ai.runtime import environment
    (tmp_path / "cwd").mkdir(exist_ok=True)
    (tmp_path / "pkg").mkdir(exist_ok=True)
    monkeypatch.chdir(tmp_path / "cwd")
    monkeypatch.setattr(environment, "PACKAGE_DIR", tmp_path / "pkg")


@pytest.fixture
def keys():
    return {name: Ed25519PrivateKey.generate() for name in ("current", "previous", "older", "stranger")}


@pytest.fixture
def clock():
    return Clock()


def build(tmp_path, keys, clock, previous=("previous",), **trust):
    auth = AuthSettings(public_key_file=public_pem(keys["current"], tmp_path / "current.pem"),
                        issuer=ISSUER, audience=AUDIENCE)
    files = ",".join(str(public_pem(keys[n], tmp_path / f"{n}.pem")) for n in previous)
    verifier, cache = build_trusted_verifier(auth, TrustSettings(previous_public_key_files=files, **trust), clock=clock)
    return verifier, cache


def code(callable_):
    with pytest.raises(AuthorizationError) as exc:
        callable_()
    return exc.value.code, exc.value.detail


# ---------------------------------------------------------------------------
# key rotation
# ---------------------------------------------------------------------------
def test_current_and_previous_keys_are_accepted(tmp_path, keys, clock):
    verifier, _ = build(tmp_path, keys, clock)
    assert verifier.verify(sign(keys["current"], **at())).context.user_id == "user-1"
    assert verifier.verify(sign(keys["previous"], **at())).context.user_id == "user-1"


def test_an_unknown_key_is_rejected(tmp_path, keys, clock):
    verifier, cache = build(tmp_path, keys, clock)
    assert code(lambda: verifier.verify(sign(keys["stranger"], **at()))) == (AuthErrorCode.AUTH_CONTEXT_INVALID, "signature")
    assert len(cache) == 0  # an unverified token never reaches the replay cache


def test_after_rotation_completes_the_old_key_is_rejected(tmp_path, keys, clock):
    verifier, _ = build(tmp_path, keys, clock, previous=())
    assert code(lambda: verifier.verify(sign(keys["previous"], **at())))[0] is AuthErrorCode.AUTH_CONTEXT_INVALID


def test_only_a_signature_failure_falls_through_to_the_next_key(tmp_path, keys, clock):
    verifier, _ = build(tmp_path, keys, clock)
    clock.now = T0 + timedelta(minutes=10)                     # signed by the PREVIOUS key, but expired
    assert code(lambda: verifier.verify(sign(keys["previous"], **at())))[0] is AuthErrorCode.AUTH_CONTEXT_EXPIRED
    clock.now = T0
    wrong_audience = sign(keys["previous"], **at(audience="someone-else"))
    assert code(lambda: verifier.verify(wrong_audience)) == (AuthErrorCode.AUTH_CONTEXT_INVALID, "issuer or audience")


def test_the_ai9_signature_failure_detail_is_still_what_rotation_relies_on(keys):
    ai9 = Ed25519ContextVerifier(keys["current"].public_key(), ISSUER, AUDIENCE)
    assert code(lambda: ai9.verify(sign(keys["stranger"])))[1] == SIGNATURE_FAILURE_DETAIL


def test_every_key_applies_the_same_ai9_claims(tmp_path, keys, clock):
    verifier, _ = build(tmp_path, keys, clock)
    too_long = sign(keys["previous"], issued_at=T0.isoformat(), expires_at=(T0 + timedelta(hours=1)).isoformat())
    assert code(lambda: verifier.verify(too_long)) == (AuthErrorCode.AUTH_CONTEXT_INVALID, "lifetime too long")
    for bad in ("v2." + sign(keys["previous"], **at())[3:], "eyJhbGciOiJub25lIn0.e30.", "garbage", ""):
        assert code(lambda: verifier.verify(bad))[0] in (AuthErrorCode.AUTH_CONTEXT_INVALID,
                                                          AuthErrorCode.AUTH_CONTEXT_MISSING)


def test_private_keys_are_refused_as_trust_anchors(tmp_path, keys, clock):
    auth = AuthSettings(public_key_file=private_pem(keys["current"], tmp_path / "current_private.pem"),
                        issuer=ISSUER, audience=AUDIENCE)
    with pytest.raises(AuthConfigurationError, match="PRIVATE key") as exc:
        build_trusted_verifier(auth, TrustSettings(), clock=clock)
    assert "BEGIN" not in str(exc.value)
    auth = AuthSettings(public_key_file=public_pem(keys["current"], tmp_path / "c.pem"), issuer=ISSUER, audience=AUDIENCE)
    prev = private_pem(keys["previous"], tmp_path / "previous_private.pem")
    with pytest.raises(AuthConfigurationError, match="PRIVATE key"):
        build_trusted_verifier(auth, TrustSettings(previous_public_key_files=str(prev)), clock=clock)


def test_the_ai_holds_public_keys_only(tmp_path, keys, clock):
    verifier, _ = build(tmp_path, keys, clock)
    inner = verifier._inner._verifiers  # noqa: SLF001 - inspection only
    assert all(isinstance(v._key, Ed25519PublicKey) for v in inner) and len(inner) == 2  # noqa: SLF001
    assert not any(hasattr(v, "sign") for v in (verifier, verifier._inner, *inner))  # noqa: SLF001


@pytest.mark.parametrize("problem", ["missing", "not_pem", "same_as_current", "too_many"])
def test_bad_rotation_configuration_fails_closed(tmp_path, keys, clock, problem):
    auth = AuthSettings(public_key_file=public_pem(keys["current"], tmp_path / "current.pem"), issuer=ISSUER, audience=AUDIENCE)
    files = {
        "missing": str(tmp_path / "nope.pem"),
        "not_pem": str((tmp_path / "junk.pem").write_text("hello") and tmp_path / "junk.pem"),
        "same_as_current": str(tmp_path / "current.pem"),
        "too_many": ",".join(str(public_pem(Ed25519PrivateKey.generate(), tmp_path / f"k{i}.pem"))
                             for i in range(MAX_PREVIOUS_KEYS + 1)),
    }[problem]
    with pytest.raises(AuthConfigurationError):
        build_trusted_verifier(auth, TrustSettings(previous_public_key_files=files), clock=clock)


def test_previous_keys_come_from_the_environment(tmp_path, keys, monkeypatch):
    a, b = public_pem(keys["previous"], tmp_path / "a.pem"), public_pem(keys["older"], tmp_path / "b.pem")
    monkeypatch.setenv("AI_AUTH_PREVIOUS_PUBLIC_KEY_FILES", f" {a} , {b} ")
    assert TrustSettings().previous_key_paths() == [a, b]


def test_invalid_trust_settings_never_echo_values(monkeypatch, tmp_path, keys):
    monkeypatch.setenv("AI_AUTH_REPLAY_CACHE_MAX_ENTRIES", "not-a-number-SECRET")
    auth = AuthSettings(public_key_file=public_pem(keys["current"], tmp_path / "c.pem"), issuer=ISSUER, audience=AUDIENCE)
    with pytest.raises(ConfigurationError) as exc:
        build_trusted_verifier(auth)
    assert "AI_AUTH_REPLAY_CACHE_MAX_ENTRIES" in str(exc.value) and "SECRET" not in str(exc.value)
    assert exc.value.__context__ is None


# ---------------------------------------------------------------------------
# replay protection
# ---------------------------------------------------------------------------
def test_a_token_is_accepted_once(tmp_path, keys, clock):
    verifier, cache = build(tmp_path, keys, clock)
    token = sign(keys["current"], **at())
    verifier.verify(token)
    assert code(lambda: verifier.verify(token)) == (AuthErrorCode.AUTH_CONTEXT_INVALID, "replayed")
    assert len(cache) == 1


def test_the_cache_stores_only_a_digest_with_the_tokens_own_expiry(tmp_path, keys, clock):
    verifier, cache = build(tmp_path, keys, clock)
    token = sign(keys["current"], **at())
    verifier.verify(token)
    (digest, expiry), = cache._entries.items()  # noqa: SLF001 - inspection only
    assert isinstance(digest, bytes) and len(digest) == 32 and expiry == T0 + timedelta(minutes=5)
    assert token not in repr(vars(cache)) and token.encode() not in digest


def test_tokens_are_refused_from_their_expiry_without_the_ai9_skew(tmp_path, keys, clock):
    verifier, _ = build(tmp_path, keys, clock)
    token = sign(keys["current"], **at())
    clock.now = T0 + timedelta(minutes=5)                       # AI-9 alone would still accept (30 s skew)
    assert Ed25519ContextVerifier(keys["current"].public_key(), ISSUER, AUDIENCE, clock=clock).verify(token)
    assert code(lambda: verifier.verify(token))[0] is AuthErrorCode.AUTH_CONTEXT_EXPIRED


def test_expired_records_are_purged_and_the_token_stays_unusable(tmp_path, keys, clock):
    verifier, cache = build(tmp_path, keys, clock, replay_cache_max_entries=1)
    first = sign(keys["current"], **at())
    verifier.verify(first)
    clock.now = T0 + timedelta(minutes=6)
    verifier.verify(sign(keys["current"], **at(minutes=6)))     # capacity 1: the expired record was purged
    assert len(cache) == 1
    assert code(lambda: verifier.verify(first))[0] is AuthErrorCode.AUTH_CONTEXT_EXPIRED


def test_consumption_is_atomic_under_concurrency():
    cache = TokenReplayCache(10, clock=Clock())
    results, barrier = [], threading.Barrier(64)

    def attempt():
        barrier.wait()
        results.append(cache.consume("v1.same.token", T0 + timedelta(minutes=5)))

    threads = [threading.Thread(target=attempt) for _ in range(64)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 1 and results.count(False) == 63


def test_a_full_cache_fails_closed_and_recovers_after_expiry(tmp_path, keys, clock):
    verifier, cache = build(tmp_path, keys, clock, replay_cache_max_entries=3)
    for i in range(3):
        verifier.verify(sign(keys["current"], **at(correlation_id=f"req-{i}")))
    assert not cache.has_capacity()
    with pytest.raises(ReplayCapacityExceeded):
        verifier.verify(sign(keys["current"], **at(correlation_id="req-new")))
    clock.now = T0 + timedelta(minutes=5, seconds=1)
    assert cache.has_capacity()
    verifier.verify(sign(keys["current"], **at(minutes=5, correlation_id="req-after")))


def test_replay_guard_wraps_any_verifier(keys, clock):
    ai9 = Ed25519ContextVerifier(keys["current"].public_key(), ISSUER, AUDIENCE, clock=clock)
    guard = ReplayGuardVerifier(MultiKeyContextVerifier([ai9]), TokenReplayCache(5, clock=clock), clock=clock)
    token = sign(keys["current"], **at())
    guard.verify(token)
    assert code(lambda: guard.verify(token))[1] == "replayed"


def test_cache_rejects_a_non_positive_capacity():
    with pytest.raises(ValueError):
        TokenReplayCache(0)


# ---------------------------------------------------------------------------
# AI-11.2 remediation: one representation per token; replay identity = the signed portion
# ---------------------------------------------------------------------------
B64URL = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def unused_bit_variants(token: str):
    """Every other spelling of the signature's last character that decodes to the same 64 bytes (4 unused bits)."""
    head, sig = token.rsplit(".", 1)
    i = B64URL.index(sig[-1])
    return [f"{head}.{sig[:-1]}{B64URL[(i & ~0b1111) | low]}" for low in range(16) if (i & ~0b1111) | low != i]


def representations(token: str):
    """All alternative representations the audit found (or that lenient decoding would also accept)."""
    v, payload, sig = token.split(".")
    return {
        "leading space": " " + token, "trailing space": token + " ", "leading tab": "\t" + token,
        "trailing tab": token + "\t", "trailing NBSP": token + "\xa0", "trailing 0x85": token + "\x85",
        "trailing newline": token + "\n", "inner space in signature": f"{v}.{payload}.{sig[:8]} {sig[8:]}",
        "4 junk chars in signature": f"{v}.{payload}.{sig[:8]}!!!!{sig[8:]}", "padding": token + "==",
        **{f"unused bits #{n}": t for n, t in enumerate(unused_bit_variants(token))},
    }


def test_the_audit_bypass_variants_verify_under_plain_ai9_but_not_here(tmp_path, keys, clock):
    """Pins the root cause: AI-9 alone accepts these spellings; the service must not."""
    ai9 = Ed25519ContextVerifier(keys["current"].public_key(), ISSUER, AUDIENCE, clock=clock)
    token = sign(keys["current"], **at())
    lenient = [name for name, t in representations(token).items() if _accepts(ai9, t)]
    assert {"trailing space", "trailing NBSP", "trailing 0x85", "unused bits #0"} <= set(lenient)
    verifier, _ = build(tmp_path, keys, clock)
    assert [name for name, t in representations(token).items() if _accepts(verifier, t)] == []


def _accepts(verifier, token) -> bool:
    try:
        verifier.verify(token)
        return True
    except AuthorizationError:
        return False


@pytest.mark.parametrize("name", sorted(representations(sign(Ed25519PrivateKey.generate(), **at())).keys()))
def test_every_alternative_representation_is_refused_after_the_first_use(tmp_path, keys, clock, name):
    verifier, cache = build(tmp_path, keys, clock)
    token = sign(keys["current"], **at())
    verifier.verify(token)                                                    # the one successful use
    variant = representations(token)[name]
    assert code(lambda: verifier.verify(variant)) == (AuthErrorCode.AUTH_CONTEXT_INVALID, NON_CANONICAL_DETAIL)
    assert code(lambda: verifier.verify(token)) == (AuthErrorCode.AUTH_CONTEXT_INVALID, "replayed")
    assert len(cache) == 1


def test_non_canonical_spellings_are_refused_before_verification_and_never_consume(tmp_path, keys, clock):
    verifier, cache = build(tmp_path, keys, clock)
    token = sign(keys["previous"], **at())                                     # also under a previous key
    for name, variant in representations(token).items():
        assert code(lambda: verifier.verify(variant))[1] == NON_CANONICAL_DETAIL, name
    assert len(cache) == 0
    assert verifier.verify(token).context.user_id == "user-1"                  # the real token is still usable once


def test_the_replay_identity_is_the_signed_portion(tmp_path, keys, clock):
    verifier, cache = build(tmp_path, keys, clock)
    token = sign(keys["current"], **at())
    verifier.verify(token)
    (digest, _), = cache._entries.items()  # noqa: SLF001 - inspection only
    signed_portion = token.rsplit(".", 1)[0]
    assert digest == hashlib.sha256(signed_portion.encode()).digest()
    assert digest != hashlib.sha256(token.encode()).digest()


def test_concurrent_duplicates_and_variants_yield_exactly_one_success(tmp_path, keys, clock):
    verifier, cache = build(tmp_path, keys, clock)
    token = sign(keys["current"], **at())
    attempts = [token] * 16 + list(representations(token).values())
    results, barrier = [], threading.Barrier(len(attempts))

    def attempt(t):
        barrier.wait()
        results.append(_accepts(verifier, t))

    threads = [threading.Thread(target=attempt, args=(t,)) for t in attempts]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 1 and len(cache) == 1


def test_canonical_signed_portion():
    key = Ed25519PrivateKey.generate()
    token = sign(key, **at())
    assert canonical_signed_portion(token) == token.rsplit(".", 1)[0]
    for bad in ("v2." + token[3:], token.replace("v1.", "V1.", 1), token + ".extra", "v1..sig", "v1.a.b=", "garbage"):
        assert canonical_signed_portion(bad) is None, bad


def test_missing_blank_and_oversized_tokens_keep_their_ai9_answers(tmp_path, keys, clock):
    verifier, _ = build(tmp_path, keys, clock)
    assert code(lambda: verifier.verify(None))[0] is AuthErrorCode.AUTH_CONTEXT_MISSING
    assert code(lambda: verifier.verify("   "))[0] is AuthErrorCode.AUTH_CONTEXT_MISSING
    assert code(lambda: verifier.verify("v1." + "A" * 20_000 + ".x")) == (AuthErrorCode.AUTH_CONTEXT_INVALID,
                                                                           "token type or size")
    assert code(lambda: verifier.verify(cast(Any, 12345)))[0] is AuthErrorCode.AUTH_CONTEXT_INVALID  # not a str


# ---------------------------------------------------------------------------
# AI-11.2 remediation (L-1): the guard fails closed even around a lenient verifier
# ---------------------------------------------------------------------------
class AcceptsEverything:
    """A deliberately broken inner verifier: returns a trusted context for ANY input."""

    def __init__(self):
        self.issuer = LocalContextIssuer()
        self.calls = 0

    def verify(self, token):
        self.calls += 1
        return self.issuer.trusted()


class ReturnsAnObject:
    def verify(self, token):
        return object()


INVALID_INPUTS = {
    "None": None, "empty": "", "blank": "   ", "tab only": "\t", "oversized": "v1." + "A" * 20_000 + ".AA",
    "bytes": b"v1.abc.def", "int": 12345, "non-canonical": "v1.abc.def ",
}


@pytest.mark.parametrize("name", sorted(INVALID_INPUTS))
def test_a_lenient_inner_verifier_cannot_let_an_invalid_token_through(clock, name):
    inner = AcceptsEverything()
    guard = ReplayGuardVerifier(inner, TokenReplayCache(10, clock=clock), clock=clock)
    for _ in range(3):
        with pytest.raises(AuthorizationError) as exc:
            guard.verify(INVALID_INPUTS[name])
        assert exc.value.code in (AuthErrorCode.AUTH_CONTEXT_MISSING, AuthErrorCode.AUTH_CONTEXT_INVALID)
    assert len(guard.replay_cache) == 0


def test_missing_and_blank_tokens_keep_the_missing_code_even_with_a_lenient_inner(clock):
    guard = ReplayGuardVerifier(AcceptsEverything(), TokenReplayCache(10, clock=clock), clock=clock)
    for token in (None, "", "   "):
        assert code(lambda: guard.verify(token)) == (AuthErrorCode.AUTH_CONTEXT_MISSING, "no token")
    for bad in (12345, "v1." + "A" * 20_000 + ".AA"):  # 12345: deliberately not a str
        assert code(lambda: guard.verify(cast(Any, bad))) == (AuthErrorCode.AUTH_CONTEXT_INVALID, "token type or size")


def test_a_verifier_that_returns_something_other_than_a_trusted_context_is_refused(keys, clock):
    guard = ReplayGuardVerifier(ReturnsAnObject(), TokenReplayCache(10, clock=clock), clock=clock)
    canonical = sign(keys["current"], **at())
    assert code(lambda: guard.verify(canonical)) == (AuthErrorCode.AUTH_CONTEXT_INVALID,
                                                     "verifier returned no trusted context")
    assert len(guard.replay_cache) == 0


def test_a_lenient_inner_still_gets_single_use_and_expiry_for_canonical_tokens(keys, clock):
    guard = ReplayGuardVerifier(AcceptsEverything(), TokenReplayCache(10, clock=clock), clock=clock)
    token = sign(keys["stranger"], **at())                      # canonical form, but nobody checks its signature
    guard.verify(token)                                         # the lenient inner accepts it once ...
    assert code(lambda: guard.verify(token))[1] == "replayed"   # ... but never twice


def test_a_lenient_injected_verifier_cannot_admit_a_blank_token_through_the_handler():
    result = start_ai_runtime(AcceptsEverything())             # development/test injection (production refuses it)
    for token in (None, "", "   ", "v1.x.y\n"):
        outcome = result.handler.handle({"question": "hi"}, token)
        assert outcome.status is ExecutionStatus.DENIED and outcome.error_code in ("AUTH_CONTEXT_MISSING",
                                                                                  "AUTH_CONTEXT_INVALID")
    assert len(result.replay_cache) == 0


# ---------------------------------------------------------------------------
# AI-11.2 remediation: key paths and key types
# ---------------------------------------------------------------------------
def test_relative_key_paths_are_refused(tmp_path, keys, clock, monkeypatch):
    public_pem(keys["current"], tmp_path / "cwd" / "current.pem")
    public_pem(keys["previous"], tmp_path / "cwd" / "previous.pem")
    monkeypatch.chdir(tmp_path / "cwd")                       # the relative paths WOULD resolve here
    with pytest.raises(AuthConfigurationError, match="AI_AUTH_PUBLIC_KEY_FILE must contain absolute paths"):
        build_trusted_verifier(AuthSettings(public_key_file=Path("current.pem"), issuer=ISSUER, audience=AUDIENCE),
                               TrustSettings(), clock=clock)
    with pytest.raises(AuthConfigurationError, match="AI_AUTH_PREVIOUS_PUBLIC_KEY_FILES must contain absolute paths"):
        build_trusted_verifier(AuthSettings(public_key_file=tmp_path / "cwd" / "current.pem", issuer=ISSUER,
                                            audience=AUDIENCE),
                               TrustSettings(previous_public_key_files="previous.pem"), clock=clock)
    verifier, _ = build_trusted_verifier(                     # the same files by absolute path are fine
        AuthSettings(public_key_file=tmp_path / "cwd" / "current.pem", issuer=ISSUER, audience=AUDIENCE),
        TrustSettings(previous_public_key_files=str(tmp_path / "cwd" / "previous.pem")), clock=clock)
    assert verifier.verify(sign(keys["previous"], **at())).context.user_id == "user-1"


def test_a_non_ed25519_public_key_is_a_safe_configuration_error(tmp_path, clock):
    from cryptography.hazmat.primitives.asymmetric import ec
    pem = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    (tmp_path / "ec.pem").write_bytes(pem)
    with pytest.raises(AuthConfigurationError, match="not an Ed25519 public key") as exc:
        build_trusted_verifier(AuthSettings(public_key_file=tmp_path / "ec.pem", issuer=ISSUER, audience=AUDIENCE),
                               TrustSettings(), clock=clock)
    assert "BEGIN" not in str(exc.value) and str(tmp_path) not in str(exc.value)


@pytest.mark.parametrize("problem", ["relative", "ec_key"])
def test_bad_keys_stop_the_guarded_startup_with_auth_not_configured(tmp_path, monkeypatch, problem):
    from cryptography.hazmat.primitives.asymmetric import ec
    if problem == "relative":
        public_pem(Ed25519PrivateKey.generate(), tmp_path / "cwd" / "k.pem")
        monkeypatch.setenv("AI_AUTH_PUBLIC_KEY_FILE", "k.pem")
    else:
        (tmp_path / "ec.pem").write_bytes(ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
        monkeypatch.setenv("AI_AUTH_PUBLIC_KEY_FILE", str(tmp_path / "ec.pem"))
    with pytest.raises(StartupError) as exc:
        start_ai_runtime()
    assert exc.value.code == "AUTH_NOT_CONFIGURED" and exc.value.__cause__ is None
    assert exc.value.__suppress_context__  # `from None`: no chained traceback is displayed
    assert "BEGIN" not in str(exc.value) and str(tmp_path) not in str(exc.value)


# ---------------------------------------------------------------------------
# wired into the guarded startup (AI-11.1)
# ---------------------------------------------------------------------------
def test_the_guarded_startup_builds_rotation_and_replay_from_configuration(tmp_path, keys, monkeypatch):
    monkeypatch.setenv("AI_AUTH_PUBLIC_KEY_FILE", str(public_pem(keys["current"], tmp_path / "current.pem")))
    monkeypatch.setenv("AI_AUTH_PREVIOUS_PUBLIC_KEY_FILES", str(public_pem(keys["previous"], tmp_path / "prev.pem")))
    monkeypatch.setenv("AI_AUTH_ISSUER", ISSUER)
    result = start_ai_runtime()
    now = datetime.now(timezone.utc)
    window = dict(issued_at=now.isoformat(), expires_at=(now + timedelta(minutes=5)).isoformat())
    token = sign(keys["previous"], **window)
    first = result.handler.handle({"question": "hello"}, token)
    replay = result.handler.handle({"question": "hello"}, token)
    assert first.status is not ExecutionStatus.DENIED
    assert (replay.status, replay.error_code) == (ExecutionStatus.DENIED, "AUTH_CONTEXT_INVALID")
    assert len(result.replay_cache) == 1


def test_an_injected_development_verifier_is_also_single_use():
    issuer = LocalContextIssuer()
    result = start_ai_runtime(issuer.verifier())
    token = issuer.token()
    assert result.handler.handle({"question": "hi"}, token).status is not ExecutionStatus.DENIED
    assert result.handler.handle({"question": "hi"}, token).status is ExecutionStatus.DENIED


def test_a_private_key_configured_for_the_service_stops_startup(tmp_path, keys, monkeypatch):
    monkeypatch.setenv("AI_AUTH_PUBLIC_KEY_FILE", str(private_pem(keys["current"], tmp_path / "private.pem")))
    with pytest.raises(StartupError) as exc:
        start_ai_runtime()
    assert exc.value.code == "AUTH_NOT_CONFIGURED" and "BEGIN" not in str(exc.value)


# ---------------------------------------------------------------------------
# Review M-1: admission -> claim -> redemption (the HTTP service's path), always single use
# ---------------------------------------------------------------------------
from ai.runtime.trust import Admission, is_configured_verifier  # noqa: E402


def test_admission_checks_without_consuming_and_a_claim_is_redeemed_exactly_once(tmp_path, keys, clock):
    verifier, cache = build(tmp_path, keys, clock)
    token = sign(keys["current"], **at())
    admission = verifier.admit(token)
    assert len(cache) == 0 and verifier.pending_claims == 0          # admitted: nothing consumed yet
    verifier.claim(admission)
    assert len(cache) == 1 and verifier.pending_claims == 1          # claimed: the token is used up
    assert code(lambda: verifier.admit(token))[1] == "replayed"      # no second admission
    assert verifier.verify(token).context.user_id == "user-1"        # the handler redeems the claim ...
    assert verifier.pending_claims == 0
    assert code(lambda: verifier.verify(token))[1] == "replayed"     # ... exactly once
    verifier.discard(admission)                                      # idempotent after redemption
    assert code(lambda: verifier.verify(token))[1] == "replayed"


def test_a_discarded_claim_leaves_the_token_used(tmp_path, keys, clock):
    verifier, _ = build(tmp_path, keys, clock)
    token = sign(keys["current"], **at())
    admission = verifier.admit(token)
    verifier.claim(admission)
    verifier.discard(admission)                                      # request failed before the handler
    assert verifier.pending_claims == 0
    assert code(lambda: verifier.admit(token))[1] == "replayed"
    assert code(lambda: verifier.verify(token))[1] == "replayed"


def test_two_admissions_of_one_token_yield_one_claim(tmp_path, keys, clock):
    verifier, _ = build(tmp_path, keys, clock)
    token = sign(keys["current"], **at())
    first, second = verifier.admit(token), verifier.admit(token)     # both pass the read-only check
    verifier.claim(first)
    assert code(lambda: verifier.claim(second))[1] == "replayed"
    verifier.verify(token)
    assert code(lambda: verifier.verify(token))[1] == "replayed"


def test_claims_are_exactly_once_under_concurrency(tmp_path, keys, clock):
    verifier, _ = build(tmp_path, keys, clock)
    token = sign(keys["current"], **at())
    barrier, outcomes = threading.Barrier(32), []

    def attempt():
        admission = verifier.admit(token)
        barrier.wait()
        try:
            verifier.claim(admission)
            outcomes.append("claimed")
        except AuthorizationError as exc:
            outcomes.append(exc.detail)

    threads = [threading.Thread(target=attempt) for _ in range(32)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outcomes.count("claimed") == 1 and outcomes.count("replayed") == 31
    verifier.verify(token)
    assert code(lambda: verifier.verify(token))[1] == "replayed"


def test_a_direct_verify_and_a_claim_still_accept_a_token_once(tmp_path, keys, clock):
    verifier, _ = build(tmp_path, keys, clock)
    token = sign(keys["current"], **at())
    admission = verifier.admit(token)
    verifier.verify(token)                                           # used by another caller first
    assert code(lambda: verifier.claim(admission))[1] == "replayed"


def test_a_token_expiring_between_admission_and_claim_is_refused(tmp_path, keys, clock):
    verifier, _ = build(tmp_path, keys, clock)
    admission = verifier.admit(sign(keys["current"], **at()))
    clock.now = T0 + timedelta(minutes=5)
    assert code(lambda: verifier.claim(admission))[0] is AuthErrorCode.AUTH_CONTEXT_EXPIRED
    assert verifier.pending_claims == 0


def test_a_redemption_reruns_every_check(tmp_path, keys, clock):
    verifier, _ = build(tmp_path, keys, clock)
    token = sign(keys["current"], **at())
    verifier.claim(verifier.admit(token))
    clock.now = T0 + timedelta(minutes=5)                            # expired after its claim
    assert code(lambda: verifier.verify(token))[0] is AuthErrorCode.AUTH_CONTEXT_EXPIRED


def test_admissions_cannot_be_forged_or_crossed(tmp_path, keys, clock):
    verifier, _ = build(tmp_path, keys, clock)
    other, _ = build(tmp_path, keys, clock)
    with pytest.raises(TypeError):
        Admission(b"x" * 32, T0 + timedelta(minutes=5), verifier)
    foreign = other.admit(sign(keys["current"], **at()))
    assert code(lambda: verifier.claim(foreign))[1] == "admission not issued by this verifier"
    assert code(lambda: verifier.claim(cast(Any, object())))[1] == "admission not issued by this verifier"
    verifier.discard(foreign)                                        # never touches another verifier's state


def test_a_claim_fails_closed_when_replay_storage_is_full(tmp_path, keys, clock):
    verifier, _ = build(tmp_path, keys, clock, replay_cache_max_entries=1)
    verifier.verify(sign(keys["current"], **at(correlation_id="req-1")))
    with pytest.raises(ReplayCapacityExceeded):
        verifier.claim(verifier.admit(sign(keys["current"], **at(correlation_id="req-2"))))
    assert verifier.pending_claims == 0


def test_stale_claims_are_purged(tmp_path, keys, clock):
    verifier, _ = build(tmp_path, keys, clock)
    verifier.claim(verifier.admit(sign(keys["current"], **at(correlation_id="never-redeemed"))))
    clock.now = T0 + timedelta(minutes=6)
    verifier.claim(verifier.admit(sign(keys["current"], **at(minutes=6, correlation_id="later"))))
    assert verifier.pending_claims == 1


# ---------------------------------------------------------------------------
# Review M-2: the handler accepts only the configured verifier in production, whatever the entry point
# ---------------------------------------------------------------------------
class _NoOrchestrator:
    def handle(self, request):
        raise AssertionError("never reached")


def no_orchestrator() -> Orchestrator:
    return cast(Orchestrator, _NoOrchestrator())  # duck-typed stand-in


class _SubclassedGuard(ReplayGuardVerifier):
    pass


INJECTED = {
    "test-issuer": lambda keys, clock: LocalContextIssuer().verifier(),
    "lenient": lambda keys, clock: AcceptsEverything(),
    "bare-ai9-no-replay": lambda keys, clock: Ed25519ContextVerifier(keys["current"].public_key(), ISSUER, AUDIENCE),
    "wrapped-lenient": lambda keys, clock: ReplayGuardVerifier(AcceptsEverything(), TokenReplayCache(10, clock=clock),
                                                               clock=clock),
    "subclassed-guard": lambda keys, clock: _SubclassedGuard(
        MultiKeyContextVerifier([Ed25519ContextVerifier(keys["current"].public_key(), ISSUER, AUDIENCE)]),
        TokenReplayCache(10, clock=clock), clock=clock),
}


@pytest.mark.parametrize("make", INJECTED.values(), ids=INJECTED.keys())
def test_production_refuses_an_injected_verifier_in_build_request_handler(monkeypatch, keys, clock, make):
    from ai.integration.handler import build_request_handler
    from ai.runtime.errors import ProductionGuardError
    built = []
    monkeypatch.setattr("ai.services.llm.factory.get_llm_service", lambda: built.append("llm"))
    monkeypatch.setattr("ai.services.data.factory.get_data_provider", lambda: built.append("data"))
    verifier = make(keys, clock)
    monkeypatch.setenv("AI_ENVIRONMENT", "production")
    with pytest.raises(ProductionGuardError) as exc:
        build_request_handler(verifier)
    assert exc.value.codes == ("UNTRUSTED_VERIFIER",) and built == []  # refused before anything is built


@pytest.mark.parametrize("make", INJECTED.values(), ids=INJECTED.keys())
def test_production_refuses_an_injected_verifier_in_the_handler_itself(monkeypatch, keys, clock, make):
    from ai.integration.handler import AIRequestHandler
    from ai.runtime.errors import ProductionGuardError
    verifier = make(keys, clock)
    monkeypatch.setenv("AI_ENVIRONMENT", "production")
    with pytest.raises(ProductionGuardError) as exc:
        AIRequestHandler(verifier, no_orchestrator())
    assert exc.value.codes == ("UNTRUSTED_VERIFIER",)


def configure_env(monkeypatch, tmp_path, keys, issuer=ISSUER):
    monkeypatch.setenv("AI_AUTH_PUBLIC_KEY_FILE", str(public_pem(keys["current"], tmp_path / "env-current.pem")))
    monkeypatch.setenv("AI_AUTH_ISSUER", issuer)
    monkeypatch.setenv("AI_AUTH_AUDIENCE", AUDIENCE)


def test_production_accepts_the_verifier_built_from_the_environment(tmp_path, keys, monkeypatch):
    from ai.integration.handler import AIRequestHandler
    configure_env(monkeypatch, tmp_path, keys)
    monkeypatch.setenv("AI_ENVIRONMENT", "production")
    verifier, _ = build_trusted_verifier()                          # no override: AI_AUTH_* only
    assert is_configured_verifier(verifier)
    AIRequestHandler(verifier, no_orchestrator())                   # accepted


def test_only_an_environment_built_verifier_counts_as_configured(tmp_path, keys, clock, monkeypatch):
    configure_env(monkeypatch, tmp_path, keys)
    assert is_configured_verifier(build_trusted_verifier()[0])
    assert not is_configured_verifier(build(tmp_path, keys, clock)[0])          # overrides: never configured
    for make in INJECTED.values():
        assert not is_configured_verifier(make(keys, clock))


# Review round 3 (M-2 residual): build_trusted_verifier()'s development/test overrides - another key or issuer
# (the local test issuer), another trust setting, an injected clock - must never reach production.
def _test_issuer_settings(tmp_path):
    issuer = LocalContextIssuer()
    pem = tmp_path / "test-issuer.pem"
    pem.write_bytes(issuer._private_key.public_key().public_bytes(  # noqa: SLF001 - the test issuer's PUBLIC key
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    return issuer, AuthSettings(public_key_file=pem, issuer=issuer.issuer, audience=issuer.audience)


FROZEN = datetime(2020, 1, 1, tzinfo=timezone.utc)
OVERRIDES = {
    "test-issuer-and-frozen-clock": lambda tmp, keys: dict(auth_settings=_test_issuer_settings(tmp)[1],
                                                           clock=lambda: FROZEN),
    "test-issuer-settings": lambda tmp, keys: dict(auth_settings=_test_issuer_settings(tmp)[1]),
    "other-key-settings": lambda tmp, keys: dict(auth_settings=AuthSettings(
        public_key_file=public_pem(keys["stranger"], tmp / "stranger.pem"), issuer=ISSUER, audience=AUDIENCE)),
    "trust-settings": lambda tmp, keys: dict(trust_settings=TrustSettings(replay_cache_max_entries=10**6)),
    "clock-only": lambda tmp, keys: dict(clock=lambda: FROZEN),
}


@pytest.mark.parametrize("override", OVERRIDES.values(), ids=OVERRIDES.keys())
def test_production_refuses_verifier_overrides_at_build_time(tmp_path, keys, monkeypatch, override):
    from ai.runtime.errors import ProductionGuardError
    configure_env(monkeypatch, tmp_path, keys)
    kwargs = override(tmp_path, keys)
    monkeypatch.setenv("AI_ENVIRONMENT", "production")
    with pytest.raises(ProductionGuardError) as exc:
        build_trusted_verifier(**kwargs)
    assert exc.value.codes == ("VERIFIER_OVERRIDE",)


@pytest.mark.parametrize("override", OVERRIDES.values(), ids=OVERRIDES.keys())
def test_an_override_built_verifier_never_reaches_a_production_handler(tmp_path, keys, monkeypatch, override):
    """Built while still in development (overrides allowed there), then handed to production: refused by the
    handler itself and by the factory - and the factory refuses before anything is built."""
    from ai.integration.handler import AIRequestHandler, build_request_handler
    from ai.runtime.errors import ProductionGuardError
    configure_env(monkeypatch, tmp_path, keys)
    verifier, _ = build_trusted_verifier(**override(tmp_path, keys))
    assert type(verifier) is ReplayGuardVerifier and not is_configured_verifier(verifier)
    built = []
    monkeypatch.setattr("ai.services.llm.factory.get_llm_service", lambda: built.append("llm"))
    monkeypatch.setattr("ai.services.data.factory.get_data_provider", lambda: built.append("data"))
    monkeypatch.setenv("AI_ENVIRONMENT", "production")
    with pytest.raises(ProductionGuardError) as direct:
        AIRequestHandler(verifier, no_orchestrator())
    with pytest.raises(ProductionGuardError) as factory:
        build_request_handler(verifier)
    assert direct.value.codes == factory.value.codes == ("UNTRUSTED_VERIFIER",) and built == []


def test_the_round3_probe_test_issuer_and_expired_token_is_refused_in_production(tmp_path, keys, monkeypatch):
    """The audit's exact probe: a test-issuer verifier with a frozen clock accepted a token expired since 2020."""
    from ai.integration.handler import AIRequestHandler
    from ai.runtime.errors import ProductionGuardError
    issuer, auth = _test_issuer_settings(tmp_path)
    verifier, _ = build_trusted_verifier(auth, clock=lambda: FROZEN)   # development: allowed, never registered
    token = issuer.token(issued_at=(FROZEN - timedelta(minutes=1)).isoformat(),
                         expires_at=(FROZEN + timedelta(minutes=5)).isoformat())
    monkeypatch.setenv("AI_ENVIRONMENT", "production")
    with pytest.raises(ProductionGuardError):
        AIRequestHandler(verifier, no_orchestrator())
    with pytest.raises(ProductionGuardError):
        build_trusted_verifier(auth, clock=lambda: FROZEN)
    assert token  # the token exists, but no production handler can be built to accept it


def test_the_guarded_startup_refuses_any_verifier_in_production(tmp_path, keys, monkeypatch):
    """start_ai_runtime() in production refuses an injected verifier - even one built from the environment."""
    from ai.runtime.errors import ProductionGuardError
    configure_env(monkeypatch, tmp_path, keys)
    verifier, _ = build_trusted_verifier()
    monkeypatch.setenv("AI_ENVIRONMENT", "production")
    with pytest.raises(ProductionGuardError) as exc:
        start_ai_runtime(verifier)
    assert "INJECTED_VERIFIER" in exc.value.codes


def test_a_configured_verifier_cannot_be_modified_after_registration(tmp_path, keys, monkeypatch):
    configure_env(monkeypatch, tmp_path, keys)
    verifier, _ = build_trusted_verifier()
    for name, value in (("_inner", AcceptsEverything()), ("_clock", lambda: FROZEN),
                        ("_cache", TokenReplayCache(10)), ("anything", 1)):
        with pytest.raises(AttributeError):
            setattr(verifier, name, value)
    with pytest.raises(AttributeError):
        del verifier._inner  # noqa: SLF001
    assert is_configured_verifier(verifier) and isinstance(verifier._inner, MultiKeyContextVerifier)  # noqa: SLF001


def test_development_still_allows_overrides(tmp_path, keys, clock):
    verifier, cache = build(tmp_path, keys, clock)                  # AI_ENVIRONMENT unset: development
    token = sign(keys["current"], **at())
    assert verifier.verify(token).context.user_id and not is_configured_verifier(verifier)


def test_build_request_handler_defaults_to_the_replay_protected_verifier(tmp_path, keys, monkeypatch):
    from ai.integration.handler import build_request_handler
    from ai.services.data.mock_provider import MockDataProvider
    from ai.services.llm.mock_llm import MockLLMService
    monkeypatch.setenv("AI_AUTH_PUBLIC_KEY_FILE", str(public_pem(keys["current"], tmp_path / "current.pem")))
    monkeypatch.setenv("AI_AUTH_ISSUER", ISSUER)
    handler = build_request_handler(llm=MockLLMService(), provider=MockDataProvider())
    assert is_configured_verifier(handler._verifier)
    now = datetime.now(timezone.utc)
    token = sign(keys["current"], issued_at=now.isoformat(), expires_at=(now + timedelta(minutes=5)).isoformat())
    assert handler.handle({"question": "hi"}, token).status is not ExecutionStatus.DENIED
    replay = handler.handle({"question": "hi"}, token)
    assert (replay.status, replay.error_code) == (ExecutionStatus.DENIED, "AUTH_CONTEXT_INVALID")
    assert handler.handle({"question": "hi"}, " " + token).status is ExecutionStatus.DENIED   # non-canonical


def test_development_and_test_still_accept_an_injected_verifier(keys, clock):
    from ai.integration.handler import AIRequestHandler
    for make in INJECTED.values():
        AIRequestHandler(make(keys, clock), no_orchestrator())

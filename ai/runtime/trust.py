"""Trusted-context verification for the guarded service (Phase AI-11.2).

Builds, from configuration, the verifier the guarded startup (ai/runtime/startup.py) gives the
AI-9 request handler. It COMPOSES the AI-9 verifier (ai/security/verification.py, unchanged) -
same v1 token, same Ed25519 signature, same issuer / audience / lifetime / skew checks - and adds:

Key rotation (`MultiKeyContextVerifier`)
    AI_AUTH_PUBLIC_KEY_FILE                 the backend's CURRENT public key (AI-9, required)
    AI_AUTH_PREVIOUS_PUBLIC_KEY_FILES       optional, comma-separated: public keys the backend
                                            used before (overlap window during rotation)
    A token is accepted if its signature verifies under the current key or one previous key.
    Only PUBLIC keys are accepted (a private-key file is refused). The AI never signs anything,
    so a previous key can only ever verify tokens, never issue them; the backend must sign new
    tokens with its current key only. Tokens carry no key id (v1), so keys are tried in order.

    Key files must be ABSOLUTE paths to Ed25519 PUBLIC keys; anything else stops startup with
    AUTH_NOT_CONFIGURED (no file content is ever echoed).

Canonical form (`canonical_signed_portion`) - checked BEFORE verification and consumption
    The AI-9 verifier tolerates surrounding whitespace and Python's lenient base64 (ignored
    unused bits, discarded non-alphabet characters), so several different strings can verify
    as the same token. The service accepts exactly ONE representation: "v1." + payload + "." +
    signature, base64url without padding, nothing else around it, and each segment must
    re-encode to exactly itself. Anything else: AUTH_CONTEXT_INVALID ("non-canonical token").
    This is the encoding the AI-9 contract already specifies; a conforming backend is unaffected.

Replay protection (`ReplayGuardVerifier` + `TokenReplayCache`)
    Every verified token is consumed exactly once. Its replay identity is the SHA-256 digest of
    the exact SIGNED portion ("v1." + payload segment) - the bytes the signature covers, which
    no re-encoding can change - never the raw token string, and never the token itself. The
    digest is recorded until the token's `expires_at`; a second use is refused
    (AUTH_CONTEXT_INVALID, detail "replayed"). Check-and-record is atomic (one lock).
    A token is refused at its `expires_at` - the AI-9 post-expiry clock-skew tolerance is not
    applied here, so the record never needs to outlive the token.
    Storage is bounded (AI_AUTH_REPLAY_CACHE_MAX_ENTRIES). When it is full of unexpired records
    the request is refused (ReplayCapacityExceeded -> HTTP 503): fail closed, never "accept
    without recording".

    HTTP admission (M-2, review M-1): `admit` checks a token from the request header without
    consuming it; `claim` consumes it the moment the request takes a concurrency slot - so every
    request that holds a slot has used its token up, even if it then fails before the handler -
    and the handler's `verify` redeems that claim exactly once (see ReplayGuardVerifier).

Production accepts only verifiers built here (review M-2): `is_configured_verifier` is True for a
ReplayGuardVerifier returned by build_trusted_verifier() from the process environment with no override
(settings, clock), and for nothing else; the AI-9 handler (ai/integration/handler.py) refuses any other
verifier when AI_ENVIRONMENT=production, and build_trusted_verifier() refuses overrides there.

    LIMITS - stated plainly: the cache is in the memory of ONE process. It does not protect
    across several processes, workers, containers or replicas, and it is empty after a restart
    (a token captured before a restart can be used once more until it expires). Run one worker
    per service instance; distributed replay protection needs a shared store (not built).
"""
import binascii
import hashlib
import re
import threading
import weakref
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from pydantic import ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from ai.runtime.errors import ConfigurationError
from ai.security.context import TrustedAuthContext
from ai.security.errors import AuthConfigurationError, AuthErrorCode, AuthorizationError

MAX_PREVIOUS_KEYS = 3
SIGNATURE_FAILURE_DETAIL = "signature"  # AI-9 Ed25519ContextVerifier's detail for a bad signature (pinned by a test)
NON_CANONICAL_DETAIL = "non-canonical token"
_B64URL_SEGMENT = re.compile(r"[A-Za-z0-9_-]+")


def canonical_signed_portion(token: str) -> Optional[str]:
    """'v1.<payload>' if `token` is in the single canonical representation, else None. No cryptography here:
    the signature itself is checked by the AI-9 verifier afterwards."""
    from ai.security.verification import TOKEN_VERSION, b64url_decode, b64url_encode

    parts = token.split(".")
    if len(parts) != 3 or parts[0] != TOKEN_VERSION:
        return None
    for segment in parts[1:]:
        if not _B64URL_SEGMENT.fullmatch(segment):   # also excludes whitespace, padding and any other character
            return None
        try:
            if b64url_encode(b64url_decode(segment)) != segment:  # e.g. non-zero unused bits in the last character
                return None
        except (binascii.Error, ValueError):
            return None
    return f"{parts[0]}.{parts[1]}"


class TrustSettings(BaseSettings):
    """AI-11.2 additions to the AI-9 verifier settings. Process environment only, never an env file."""
    model_config = SettingsConfigDict(env_prefix="AI_AUTH_", env_file=None, extra="ignore", hide_input_in_errors=True)

    previous_public_key_files: str = ""          # comma-separated absolute paths
    replay_cache_max_entries: int = 100_000

    def previous_key_paths(self) -> List[Path]:
        return [Path(p.strip()) for p in self.previous_public_key_files.split(",") if p.strip()]


class ReplayCapacityExceeded(RuntimeError):
    """The replay cache is full of unexpired records: refuse the request (fail closed)."""


class TokenReplayCache:
    """Bounded, thread-safe set of consumed token digests, each kept until its token expires."""

    def __init__(self, max_entries: int = 100_000, clock: Optional[Callable[[], datetime]] = None):
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        self._max = max_entries
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._entries: Dict[bytes, datetime] = {}
        self._lock = threading.Lock()

    @staticmethod
    def digest(identity: str) -> bytes:
        return hashlib.sha256(identity.encode("utf-8")).digest()

    def consume(self, identity: str, expires_at: datetime) -> bool:
        """Record a token identity (its signed portion); True on first use, False if already used. Atomic."""
        return self.consume_key(self.digest(identity), expires_at)

    def consume_key(self, key: bytes, expires_at: datetime) -> bool:
        """`consume` for an identity already digested (`digest`)."""
        with self._lock:
            now = self._clock()
            seen = self._entries.get(key)
            if seen is not None and seen > now:
                return False
            if len(self._entries) >= self._max:
                self._purge(now)
                if len(self._entries) >= self._max:
                    raise ReplayCapacityExceeded("replay cache full")
            self._entries[key] = expires_at  # TTL == the token's own expiry, never longer
            return True

    def _purge(self, now: datetime) -> None:
        for key in [k for k, exp in self._entries.items() if exp <= now]:
            del self._entries[key]

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    @property
    def capacity(self) -> int:
        return self._max

    def seen(self, identity: str) -> bool:
        """Was this identity already consumed (and is its record still live)? Read-only: records nothing."""
        return self.seen_key(self.digest(identity))

    def seen_key(self, key: bytes) -> bool:
        """`seen` for an identity already digested (`digest`)."""
        with self._lock:
            expiry = self._entries.get(key)
            return expiry is not None and expiry > self._clock()

    def has_capacity(self) -> bool:
        with self._lock:
            if len(self._entries) < self._max:
                return True
            self._purge(self._clock())
            return len(self._entries) < self._max


class MultiKeyContextVerifier:
    """Current key first, then previous keys. Only a SIGNATURE failure moves on to the next key; any other
    failure (format, expiry, issuer, audience, payload) is final, because it does not depend on the key."""

    method = "ed25519-v1"

    def __init__(self, verifiers: Sequence):
        if not verifiers:
            raise ValueError("at least one verifier is required")
        self._verifiers = tuple(verifiers)

    @property
    def key_count(self) -> int:
        return len(self._verifiers)

    def verify(self, token: Optional[str]) -> TrustedAuthContext:
        last: Optional[AuthorizationError] = None
        for verifier in self._verifiers:
            try:
                return verifier.verify(token)
            except AuthorizationError as exc:
                if exc.code is AuthErrorCode.AUTH_CONTEXT_INVALID and exc.detail == SIGNATURE_FAILURE_DETAIL:
                    last = exc
                    continue
                raise
        if last is None:  # unreachable (at least one verifier is required); fail closed regardless
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, SIGNATURE_FAILURE_DETAIL)
        raise last


_ADMISSION_MINT = object()


class Admission:
    """A token that passed every check at admission (`ReplayGuardVerifier.admit`). Opaque: it holds the
    digest of the token's signed portion and its expiry - never the token - and only a verifier creates it."""
    __slots__ = ("_key", "_expires_at", "_verifier")

    def __init__(self, key: bytes, expires_at: datetime, verifier: "ReplayGuardVerifier", *, _mint_key=None):
        if _mint_key is not _ADMISSION_MINT:
            raise TypeError("an Admission can only be created by ReplayGuardVerifier.admit")
        self._key, self._expires_at, self._verifier = key, expires_at, verifier

    def __reduce__(self):
        raise TypeError("an Admission cannot be serialized")


class ReplayGuardVerifier:
    """Wraps a verifier: a verified token is accepted once, and never at or after its expires_at.

    Two ways to use a token, both single-use against the same replay cache:
      - `verify(token)` - the AI-9 handler's call: every check, then consumption.
      - the HTTP service (AI-11.2, M-2 / review M-1): `admit(token)` checks it from the header before
        anything is spent, `claim(admission)` consumes it as soon as the request holds a concurrency slot
        (so a request that takes a slot ALWAYS uses its token up, whatever happens next), and the handler's
        `verify(token)` then redeems that claim - exactly once, after re-running every check.
        `discard(admission)` drops a claim the handler never redeemed (the token stays used).
    """

    def __init__(self, inner, cache: TokenReplayCache, clock: Optional[Callable[[], datetime]] = None):
        self._inner, self._cache = inner, cache
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._claims: Dict[bytes, datetime] = {}   # consumed by claim(), not yet redeemed by verify()
        self._claims_lock = threading.Lock()
        self._sealed = True

    def __setattr__(self, name, value):
        # Review M-2: the configured verifier's inner verifier, cache and clock cannot be swapped afterwards
        # (a registered verifier with a lenient inner would otherwise still pass is_configured_verifier).
        if getattr(self, "_sealed", False):
            raise AttributeError("a ReplayGuardVerifier cannot be modified after construction")
        super().__setattr__(name, value)

    def __delattr__(self, name):
        raise AttributeError("a ReplayGuardVerifier cannot be modified after construction")

    @property
    def replay_cache(self) -> TokenReplayCache:
        return self._cache

    @property
    def pending_claims(self) -> int:
        with self._claims_lock:
            return len(self._claims)

    def verify(self, token: Optional[str]) -> TrustedAuthContext:
        """The authority (called by the AI-9 handler): every check, then the single-use consumption - or the
        redemption of this token's claim, which already consumed it."""
        trusted, signed_portion, expires_at = self._checked(token)
        key = self._cache.digest(signed_portion)      # 3. identity = the signed bytes, not the string
        with self._claims_lock:
            claimed = self._claims.pop(key, None) is not None
        if not claimed and not self._cache.consume_key(key, expires_at):
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, "replayed")
        return trusted

    def admit(self, token: Optional[str]) -> Admission:
        """Admission pre-check for the HTTP layer (AI-11.2, M-2): exactly the same checks as `verify` and refused
        if already used - but nothing is consumed yet. Lets the service authenticate a request from its header
        before it spends a concurrency slot or reads a body byte; a request refused as busy right after keeps its
        (still unused) token for a retry. The service then `claim`s the admission when it takes the slot."""
        _, signed_portion, expires_at = self._checked(token)
        key = self._cache.digest(signed_portion)
        if self._cache.seen_key(key):
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, "replayed")
        return Admission(key, expires_at, self, _mint_key=_ADMISSION_MINT)

    def claim(self, admission: Admission) -> None:
        """Consume an admitted token now (atomic). Refused if it was used meanwhile ("replayed") or has expired;
        ReplayCapacityExceeded if the replay storage is full (fail closed). After a claim, exactly one `verify` of
        that token is accepted (the handler's); every later use is a replay."""
        if not isinstance(admission, Admission) or admission._verifier is not self:
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, "admission not issued by this verifier")
        with self._claims_lock:
            now = self._clock()
            if now >= admission._expires_at:
                raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_EXPIRED, "expired (no post-expiry tolerance)")
            if not self._cache.consume_key(admission._key, admission._expires_at):
                raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, "replayed")
            for stale in [k for k, exp in self._claims.items() if exp <= now]:  # claims never outlive their token
                del self._claims[stale]
            self._claims[admission._key] = admission._expires_at

    def discard(self, admission: Optional[Admission]) -> None:
        """Forget an unredeemed claim (request refused or finished before the handler verified it). The token
        stays consumed. Idempotent; never raises."""
        if isinstance(admission, Admission) and admission._verifier is self:
            with self._claims_lock:
                self._claims.pop(admission._key, None)

    def _checked(self, token: Optional[str]):
        from ai.security.verification import MAX_TOKEN_LENGTH

        if token is None or (isinstance(token, str) and not token.strip()):
            refusal = (AuthErrorCode.AUTH_CONTEXT_MISSING, "no token")
        elif not isinstance(token, str) or len(token) > MAX_TOKEN_LENGTH:
            refusal = (AuthErrorCode.AUTH_CONTEXT_INVALID, "token type or size")
        else:
            refusal = None
        if refusal is not None:
            # AI-9 gives its own answer for these (it raises). This branch can NEVER accept: if an inner verifier
            # unexpectedly returns a context for a missing / blank / oversized / non-text token, refuse anyway.
            self._inner.verify(token)
            raise AuthorizationError(*refusal)
        if not isinstance(token, str):  # unreachable (refused above); narrows the type, fails closed
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, "token type or size")
        signed_portion = canonical_signed_portion(token)
        if signed_portion is None:            # 1. one representation only - before any verification or consumption
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, NON_CANONICAL_DETAIL)
        trusted = self._inner.verify(token)   # 2. signature and claims (AI-9): unverified tokens never fill the cache
        if not isinstance(trusted, TrustedAuthContext):  # only a verifier-minted context is ever accepted
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_INVALID, "verifier returned no trusted context")
        expires_at = trusted.context.expires_at
        if self._clock() >= expires_at:
            raise AuthorizationError(AuthErrorCode.AUTH_CONTEXT_EXPIRED, "expired (no post-expiry tolerance)")
        return trusted, signed_portion, expires_at


def _load_public_key(path: Path, setting: str) -> bytes:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    if not Path(path).is_absolute():  # a relative path would depend on the working directory
        raise AuthConfigurationError(f"{setting} must contain absolute paths only.")
    try:
        data = Path(path).read_bytes()
    except OSError:
        raise AuthConfigurationError("A configured backend public key file could not be read.") from None
    if b"PRIVATE KEY" in data:
        raise AuthConfigurationError("A configured backend key file contains a PRIVATE key; only public keys are accepted.")
    try:
        key = load_pem_public_key(data)
    except (ValueError, TypeError):
        key = None
    if key is None:
        raise AuthConfigurationError("A configured backend key file is not a valid PEM public key.")
    if not isinstance(key, Ed25519PublicKey):
        raise AuthConfigurationError("A configured backend key file is not an Ed25519 public key.")
    return data


def build_trusted_verifier(auth_settings=None, trust_settings: Optional[TrustSettings] = None,
                           clock: Optional[Callable[[], datetime]] = None) -> Tuple[ReplayGuardVerifier, TokenReplayCache]:
    """The production verifier: AI-9 Ed25519 checks under current + previous keys, then single-use consumption.

    Production builds it from the process environment ONLY. `auth_settings`, `trust_settings` and `clock` are
    development/test overrides (another key or issuer - e.g. the local test issuer -, another clock): with
    AI_ENVIRONMENT=production they are refused, and a verifier built with any of them is never registered as
    configured, so production refuses it even if it was built before the environment changed (review M-2)."""
    from ai.security.settings import AuthSettings
    from ai.security.verification import Ed25519ContextVerifier

    overrides = [name for name, value in (("auth_settings", auth_settings), ("trust_settings", trust_settings),
                                          ("clock", clock)) if value is not None]
    if overrides:
        from ai.runtime.errors import ProductionGuardError
        from ai.runtime.guard import GuardViolation, is_production
        if is_production():
            raise ProductionGuardError([GuardViolation(
                "VERIFIER_OVERRIDE", "verifier",
                f"Production builds its verifier from AI_AUTH_* settings only; overrides refused: {', '.join(overrides)}.")])

    auth = auth_settings or AuthSettings()
    invalid: List[str] = []
    trust: Optional[TrustSettings]
    try:
        trust = trust_settings or TrustSettings()
    except ValidationError as exc:
        trust = None
        invalid = sorted({"AI_AUTH_" + str(e["loc"][0]).upper() for e in exc.errors() if e.get("loc")}) or ["?"]
    if trust is None:  # raised outside the except block: no chained ValidationError
        raise ConfigurationError("INVALID_SETTINGS", f"Invalid verifier settings: {', '.join(invalid)} (values not shown).")
    if auth.public_key_file is None:
        raise AuthConfigurationError("AI_AUTH_PUBLIC_KEY_FILE is not set: no context can be verified.")
    previous = trust.previous_key_paths()
    if len(previous) > MAX_PREVIOUS_KEYS:
        raise AuthConfigurationError(f"At most {MAX_PREVIOUS_KEYS} previous public keys can be trusted.")
    current_key = _load_public_key(Path(auth.public_key_file), "AI_AUTH_PUBLIC_KEY_FILE")
    previous_keys = [_load_public_key(p, "AI_AUTH_PREVIOUS_PUBLIC_KEY_FILES") for p in previous]
    if any(k == current_key for k in previous_keys):
        raise AuthConfigurationError("A previous public key is the same as the current key.")

    options: Dict[str, Any] = dict(max_lifetime_seconds=auth.max_lifetime_seconds, clock_skew_seconds=auth.clock_skew_seconds)
    if clock is not None:
        options["clock"] = clock
    try:
        verifiers = [Ed25519ContextVerifier(k, auth.issuer, auth.audience, **options)
                     for k in [current_key, *previous_keys]]
    except (TypeError, ValueError):  # unexpected key/issuer problems: safe startup failure, no detail echoed
        verifiers = None
    if verifiers is None:
        raise AuthConfigurationError("The backend verification keys could not be configured.")
    cache = TokenReplayCache(trust.replay_cache_max_entries, clock=clock)
    guard = ReplayGuardVerifier(MultiKeyContextVerifier(verifiers), cache, clock=clock)
    if not overrides:
        _CONFIGURED_VERIFIERS.add(guard)
    return guard, cache


# Verifiers build_trusted_verifier() built from the process environment with no override - the only ones
# production accepts (review M-2).
_CONFIGURED_VERIFIERS: "weakref.WeakSet[ReplayGuardVerifier]" = weakref.WeakSet()


def is_configured_verifier(verifier) -> bool:
    """True only for a verifier that build_trusted_verifier() built from AI_AUTH_* configuration (AI-9 Ed25519
    under the configured keys + canonical form + single use) with no override. An injected, wrapped, subclassed
    or override-built one (test issuer, other key, injected clock) is False."""
    return type(verifier) is ReplayGuardVerifier and verifier in _CONFIGURED_VERIFIERS

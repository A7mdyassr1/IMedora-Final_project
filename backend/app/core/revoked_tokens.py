"""Signed-out login tokens (POST /auth/logout).

A login token is valid by its signature until it expires, so signing out must be remembered: this process keeps a hash of
each signed-out token until the token would have expired anyway. Nothing is written to the database.

Limits, accepted on 2026-12-26: a restart forgets the list (a token signed out before it works again until it expires, or
until the password changes), and every worker has a list of its own. The backend therefore runs with ONE worker, the
same rule as the AI data token ledger (app/core/ai_data_access.py).
"""
import hashlib
import threading
import time
from typing import Callable, Dict


def _key(token: str) -> str:
    # Without the signature: its last base64 character has unused bits, so the same signature can be written in several
    # ways. The signed part cannot be changed without breaking the signature. A hash, so that no token is kept.
    return hashlib.sha256(token.rsplit(".", 1)[0].encode()).hexdigest()


class RevokedTokens:
    """Thread-safe. When full, the entry that expires first makes room: the list never grows without bound."""

    def __init__(self, clock: Callable[[], float] = time.time, max_entries: int = 50_000):
        self._lock = threading.Lock()
        self._until: Dict[str, float] = {}
        self._clock = clock
        self._max = max_entries

    def add(self, token: str, expires_at: float) -> None:
        with self._lock:
            now = self._clock()
            for key in [k for k, until in self._until.items() if until <= now]:
                del self._until[key]
            if len(self._until) >= self._max:
                del self._until[min(self._until, key=self._until.__getitem__)]
            self._until[_key(token)] = expires_at

    def __contains__(self, token: str) -> bool:
        with self._lock:
            return _key(token) in self._until

    def __len__(self) -> int:
        with self._lock:
            return len(self._until)


_revoked = RevokedTokens()


def get_revoked_tokens() -> RevokedTokens:
    return _revoked

"""Determinism helpers: canonical JSON hashing and a version-independent seeded RNG.

Canonical JSON: keys sorted, no insignificant whitespace, UTF-8, non-ASCII kept as is. Every frozen artifact
(pool manifest, judge packet, judgment set, label set) is hashed over this form of its content *without* its
own hash field, so the hash can be recomputed from the artifact and any edit is detected.

SplitMix64 is used instead of `random.Random` so bootstrap resamples and packet shuffles are bit-identical on
every Python version and platform (the stdlib does not promise stable `randrange`/`shuffle` sequences).
"""
import hashlib
import json
from typing import Any, List, Mapping, Sequence, TypeVar

T = TypeVar("T")
_MASK64 = (1 << 64) - 1


def canonical_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def canonical_sha256(obj: Any) -> str:
    return hashlib.sha256(canonical_bytes(obj)).hexdigest()


def content_sha256(dumped: Mapping[str, Any], hash_field: str) -> str:
    """Hash of a model dump (mode="json") with its own hash field removed."""
    return canonical_sha256({k: v for k, v in dumped.items() if k != hash_field})


def derive_seed(base_seed: int, label: str) -> int:
    """Independent 64-bit stream seed for a named purpose (e.g. one judge's shuffle)."""
    digest = hashlib.sha256(f"{int(base_seed)}\x00{label}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


class SplitMix64:
    """Steele, Lea & Flood (2014) SplitMix64. Seed 0 yields 0xE220A8397B1DCDAF first."""

    def __init__(self, seed: int):
        self._state = int(seed) & _MASK64

    def next_u64(self) -> int:
        self._state = (self._state + 0x9E3779B97F4A7C15) & _MASK64
        z = self._state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & _MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & _MASK64
        return z ^ (z >> 31)

    def below(self, n: int) -> int:
        """Uniform integer in [0, n) by rejection sampling (no modulo bias)."""
        if n <= 0:
            raise ValueError("n must be positive")
        limit = (1 << 64) - ((1 << 64) % n)
        while True:
            x = self.next_u64()
            if x < limit:
                return x % n

    def shuffled(self, items: Sequence[T]) -> List[T]:
        """Fisher-Yates shuffle into a new list."""
        out = list(items)
        for i in range(len(out) - 1, 0, -1):
            j = self.below(i + 1)
            out[i], out[j] = out[j], out[i]
        return out

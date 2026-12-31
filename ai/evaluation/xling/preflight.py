"""Preflight shared by every evaluation command: network off, then the frozen-corpus hash check.

    @evaluation_command
    def my_command(corpus: CorpusInfo, ...) -> int: ...

The wrapped function receives the verified CorpusInfo as its first argument and runs entirely inside
`network_disabled()`. If the corpus hash does not match, the function body never runs.
"""
import functools
from pathlib import Path
from typing import Any, Callable, Optional, TypeVar

from ai.evaluation.xling.corpus import CorpusInfo, load_frozen_corpus
from ai.evaluation.xling.network import network_disabled

T = TypeVar("T")


def preflight(corpus_path: Optional[Path] = None) -> CorpusInfo:
    """Verify the frozen corpus (call inside network_disabled(); evaluation_command does both)."""
    return load_frozen_corpus(corpus_path)


def evaluation_command(func: Callable[..., T]) -> Callable[..., T]:
    @functools.wraps(func)
    def wrapper(*args: Any, corpus_path: Optional[Path] = None, **kwargs: Any) -> T:
        with network_disabled():
            corpus = preflight(corpus_path)
            return func(corpus, *args, **kwargs)

    wrapper.__evaluation_command__ = True  # type: ignore[attr-defined]
    return wrapper

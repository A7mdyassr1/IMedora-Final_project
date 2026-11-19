"""Network is OFF inside evaluation execution.

`network_disabled()` is entered by every evaluation command (see preflight.py). It:
  - sets the Hugging Face / transformers offline variables, so a library that would download a model fails instead;
  - refuses DNS resolution and socket connections to anything other than the loopback interface.

Loopback stays allowed because the Python runtime itself uses it (e.g. asyncio's socketpair on Windows).
There is deliberately no opt-in in Stage 1: fetching pinned model revisions is a later, separately approved step.
"""
import os
import socket
from contextlib import contextmanager
from typing import Any, Dict, Iterator, Optional

OFFLINE_ENVIRONMENT: Dict[str, str] = {
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "HF_DATASETS_OFFLINE": "1",
    "HF_HUB_DISABLE_TELEMETRY": "1",
}

_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1", "0:0:0:0:0:0:0:1"}


class NetworkAccessBlocked(RuntimeError):
    """Raised when evaluation code tries to reach the network."""


def _is_loopback(host: Any) -> bool:
    if host is None:
        return True  # getaddrinfo(None, port) resolves to the local host
    if isinstance(host, bytes):
        host = host.decode("ascii", "ignore")
    host = str(host).strip("[]").lower()
    return host in _LOOPBACK_HOSTS or host.startswith("127.")


def _check_address(address: Any) -> None:
    if isinstance(address, tuple) and address:
        if not _is_loopback(address[0]):
            raise NetworkAccessBlocked(f"network access is disabled during evaluation (attempted {address[0]!r})")
    # AF_UNIX paths and other non-IP addresses are local by definition.


@contextmanager
def network_disabled() -> Iterator[None]:
    saved_env: Dict[str, Optional[str]] = {k: os.environ.get(k) for k in OFFLINE_ENVIRONMENT}
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex
    original_getaddrinfo = socket.getaddrinfo
    original_create_connection = socket.create_connection

    def guarded_connect(self, address):  # type: ignore[no-untyped-def]
        _check_address(address)
        return original_connect(self, address)

    def guarded_connect_ex(self, address):  # type: ignore[no-untyped-def]
        _check_address(address)
        return original_connect_ex(self, address)

    def guarded_getaddrinfo(host, *args, **kwargs):  # type: ignore[no-untyped-def]
        if not _is_loopback(host):
            raise NetworkAccessBlocked(f"name resolution is disabled during evaluation (attempted {host!r})")
        return original_getaddrinfo(host, *args, **kwargs)

    def guarded_create_connection(address, *args, **kwargs):  # type: ignore[no-untyped-def]
        _check_address(address)
        return original_create_connection(address, *args, **kwargs)

    os.environ.update(OFFLINE_ENVIRONMENT)
    socket.socket.connect = guarded_connect  # type: ignore[method-assign]
    socket.socket.connect_ex = guarded_connect_ex  # type: ignore[method-assign]
    socket.getaddrinfo = guarded_getaddrinfo  # type: ignore[assignment]
    socket.create_connection = guarded_create_connection  # type: ignore[assignment]
    try:
        yield
    finally:
        socket.socket.connect = original_connect  # type: ignore[method-assign]
        socket.socket.connect_ex = original_connect_ex  # type: ignore[method-assign]
        socket.getaddrinfo = original_getaddrinfo  # type: ignore[assignment]
        socket.create_connection = original_create_connection  # type: ignore[assignment]
        for key, value in saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

"""Network is disabled during evaluation execution; the guard is checked before any packet could be sent."""
import os
import socket

import pytest

from ai.evaluation.xling.network import OFFLINE_ENVIRONMENT, NetworkAccessBlocked, network_disabled


def test_offline_environment_is_set_and_restored(monkeypatch):
    for key in OFFLINE_ENVIRONMENT:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HF_HUB_OFFLINE", "0")
    with network_disabled():
        for key, value in OFFLINE_ENVIRONMENT.items():
            assert os.environ[key] == value
    assert os.environ["HF_HUB_OFFLINE"] == "0"
    assert "TRANSFORMERS_OFFLINE" not in os.environ


def test_remote_name_resolution_is_blocked():
    with network_disabled():
        with pytest.raises(NetworkAccessBlocked):
            socket.getaddrinfo("huggingface.co", 443)


def test_remote_connections_are_blocked_before_connecting():
    with network_disabled():
        with pytest.raises(NetworkAccessBlocked):
            socket.create_connection(("example.com", 80), timeout=0.01)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            with pytest.raises(NetworkAccessBlocked):
                sock.connect(("192.0.2.1", 80))  # TEST-NET-1, never routed
            with pytest.raises(NetworkAccessBlocked):
                sock.connect_ex(("192.0.2.1", 80))
        finally:
            sock.close()


def test_loopback_still_works():
    with network_disabled():
        assert socket.getaddrinfo("localhost", 0)
        a, b = socket.socketpair()
        try:
            a.sendall(b"ok")
            assert b.recv(2) == b"ok"
        finally:
            a.close()
            b.close()


def test_socket_functions_are_restored():
    originals = (socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo, socket.create_connection)
    with network_disabled():
        assert socket.getaddrinfo is not originals[2]
    assert (socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo, socket.create_connection) == originals


def test_guard_restores_even_after_an_error():
    original = socket.getaddrinfo
    with pytest.raises(RuntimeError):
        with network_disabled():
            raise RuntimeError("boom")
    assert socket.getaddrinfo is original

"""Die Netzsperre aus conftest.py greift auch, wenn der Code den Fehler abfängt."""

from __future__ import annotations

import socket

import pytest


def test_verbindung_nach_aussen_wird_abgewiesen(netzversuche: list[str]) -> None:
    with (
        socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock,
        pytest.raises(RuntimeError, match="nach außen"),
    ):
        sock.connect(("192.0.2.1", 443))
    # Der Versuch bleibt vermerkt, die Sperre würde den Test am Ende scheitern lassen.
    assert netzversuche == ["('192.0.2.1', 443)"]
    netzversuche.clear()


def test_localhost_bleibt_erlaubt() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        with socket.create_connection(server.getsockname(), timeout=2):
            pass

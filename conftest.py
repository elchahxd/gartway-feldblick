"""Gemeinsame Regel für alle Python-Tests des Arbeitsbereichs: kein Netz nach außen.

Jede Verbindung über IPv4 oder IPv6 zu einer Adresse außerhalb dieses Rechners wird abgewiesen
und lässt den Test scheitern, auch wenn der Code unter Test den Fehler abfängt. Erlaubt sind
localhost und der Host der Testdatenbank aus TEST_DATABASE_URL.
"""

from __future__ import annotations

import ipaddress
import os
import socket
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlsplit

import pytest

_VERSUCHE: list[str] = []


def _erlaubte_namen() -> set[str]:
    namen = {"localhost"}
    host = urlsplit(os.environ.get("TEST_DATABASE_URL", "")).hostname
    if host:
        namen.add(host)
    return namen


def _lokal(address: Any, namen: set[str]) -> bool:
    host = address[0] if isinstance(address, tuple) else address
    if isinstance(host, bytes):
        host = host.decode()
    if not isinstance(host, str):
        return False
    if host in namen:
        return True
    try:
        ip = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return False
    return ip.is_loopback or ip.is_unspecified


class NetzImTestError(RuntimeError):
    """Ein Test hat versucht, eine Verbindung nach außen zu öffnen."""


def pytest_configure(config: pytest.Config) -> None:
    namen = _erlaubte_namen()
    verbinden = socket.socket.connect
    verbinden_ex = socket.socket.connect_ex

    def pruefen(sock: socket.socket, address: Any) -> None:
        if sock.family in (socket.AF_INET, socket.AF_INET6) and not _lokal(address, namen):
            _VERSUCHE.append(str(address))
            raise NetzImTestError(f"Verbindung nach außen im Test: {address}")

    def connect(self: socket.socket, address: Any) -> None:
        pruefen(self, address)
        verbinden(self, address)

    def connect_ex(self: socket.socket, address: Any) -> int:
        pruefen(self, address)
        return verbinden_ex(self, address)

    socket.socket.connect = connect  # type: ignore[method-assign]
    socket.socket.connect_ex = connect_ex  # type: ignore[method-assign]


@pytest.fixture(autouse=True)
def _kein_netz_nach_aussen() -> Iterator[None]:
    _VERSUCHE.clear()
    yield
    if _VERSUCHE:
        versuche = ", ".join(_VERSUCHE)
        _VERSUCHE.clear()
        pytest.fail(f"Der Test hat eine Verbindung nach außen versucht: {versuche}")


@pytest.fixture
def netzversuche() -> list[str]:
    """Vermerkte Versuche des laufenden Tests, für den Test der Sperre selbst."""
    return _VERSUCHE

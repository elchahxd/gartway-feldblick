"""Geheimnisse für den Betrieb in Containern."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from feldblick import geheimnisse
from feldblick.config import hash_token


@pytest.fixture(params=[0o022, 0o077], ids=["umask022", "umask077"])
def umask(request: pytest.FixtureRequest) -> Iterator[int]:
    vorher = os.umask(request.param)
    yield request.param
    os.umask(vorher)


def test_geheimnisse_einmal_anlegen(tmp_path: Path, umask: int) -> None:
    ziel = tmp_path / "geheim"
    neu = geheimnisse.create(ziel, host="datenbank", database="feldblick_demo")
    assert sorted(neu) == sorted(
        ["postgres_passwort", "database_url", "session_secret", "worker_token", "worker_tokens"]
    )
    passwort = (ziel / "postgres_passwort").read_text().strip()
    url = (ziel / "database_url").read_text().strip()
    assert url.startswith("postgresql://feldblick:")
    assert url.endswith("@datenbank:5432/feldblick_demo")
    assert passwort in url
    token = (ziel / "worker_token").read_text().strip()
    assert token.startswith("fbw_")
    assert (ziel / "worker_tokens").read_text().strip() == hash_token(token)
    assert len((ziel / "session_secret").read_text().strip()) >= 32
    # Die Gruppe darf lesen, gleich welche umask der Prozess hat.
    assert {p.stat().st_mode & 0o777 for p in ziel.iterdir()} == {0o640}
    assert ziel.stat().st_mode & 0o777 == 0o750
    inhalte = {p.name: p.read_text() for p in ziel.iterdir()}
    # Ein zweiter Lauf ändert nichts.
    assert geheimnisse.create(ziel) == []
    assert {p.name: p.read_text() for p in ziel.iterdir()} == inhalte
    assert {p.stat().st_mode & 0o777 for p in ziel.iterdir()} == {0o640}


def test_vorhandener_ordner_behaelt_seine_rechte(tmp_path: Path, umask: int) -> None:
    ziel = tmp_path / "geheim"
    ziel.mkdir()
    ziel.chmod(0o700)
    geheimnisse.create(ziel)
    assert ziel.stat().st_mode & 0o777 == 0o700
    assert {p.stat().st_mode & 0o777 for p in ziel.iterdir()} == {0o640}

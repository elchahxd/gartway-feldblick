"""Version und Commit aus der Umgebung des Abbilds."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from feldblick import __version__
from feldblick import version as modul


@pytest.fixture(autouse=True)
def frisch(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in ("FELDBLICK_COMMIT", "COMMIT_SHA", "FELDBLICK_VERSION"):
        monkeypatch.delenv(name, raising=False)
    modul.commit.cache_clear()
    modul.version.cache_clear()
    yield
    modul.commit.cache_clear()
    modul.version.cache_clear()


def test_commit_und_version_aus_dem_abbild(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FELDBLICK_COMMIT", "def73a5")
    monkeypatch.setenv("FELDBLICK_VERSION", "0.1.1")
    assert modul.commit() == "def73a5"
    assert modul.version() == "0.1.1"


def test_voreinstellung_unbekannt_faellt_auf_git_zurueck(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FELDBLICK_COMMIT", "unbekannt")
    monkeypatch.setattr(modul, "ROOT", tmp_path)
    assert modul.commit() is None
    sha = "a" * 40
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text(sha + "\n", encoding="utf-8")
    modul.commit.cache_clear()
    assert modul.commit() == sha


def test_commit_sha_bleibt_gueltig(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COMMIT_SHA", "B" * 40)
    assert modul.commit() == "b" * 40


def test_version_ohne_umgebung_aus_dem_paket(monkeypatch: pytest.MonkeyPatch) -> None:
    assert modul.version() == __version__
    modul.version.cache_clear()
    monkeypatch.setenv("FELDBLICK_VERSION", "0.1.1; rm -rf /")
    assert modul.version() == __version__

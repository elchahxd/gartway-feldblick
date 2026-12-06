"""Geheimnisse für den Betrieb in Containern."""

from pathlib import Path

from feldblick import geheimnisse
from feldblick.config import hash_token


def test_geheimnisse_einmal_anlegen(tmp_path: Path) -> None:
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
    assert {p.stat().st_mode & 0o777 for p in ziel.iterdir()} == {0o640}
    # Ein zweiter Lauf ändert nichts.
    assert geheimnisse.create(ziel) == []
    assert (ziel / "worker_token").read_text().strip() == token

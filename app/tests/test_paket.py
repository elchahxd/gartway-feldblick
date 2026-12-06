from typer.testing import CliRunner

from feldblick import __version__
from feldblick.cli import app


def test_version_auf_der_kommandozeile() -> None:
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == __version__


def test_worker_token_mit_hash() -> None:
    from feldblick.config import hash_token

    result = CliRunner().invoke(app, ["worker", "token"])
    assert result.exit_code == 0
    zeilen = result.stdout.strip().splitlines()
    token = zeilen[0].rsplit(" ", 1)[1]
    assert token.startswith("fbw_")
    assert zeilen[1].endswith(hash_token(token))

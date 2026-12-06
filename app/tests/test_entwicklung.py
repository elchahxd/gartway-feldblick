"""Zugänge des Entwicklungsbetriebs ohne festes Passwort im Code."""

from __future__ import annotations

import stat
from pathlib import Path

from feldblick import entwicklung


def test_kein_festes_passwort_im_code() -> None:
    quelle = Path(entwicklung.__file__).read_text(encoding="utf-8")
    assert not hasattr(entwicklung, "DEFAULT_PASSWORD")
    assert 'feldblick-entwicklung"' not in quelle


def test_zugang_nur_fuer_den_nutzer_lesbar(tmp_path: Path) -> None:
    pfad = entwicklung._note_access(
        tmp_path / "daten", ["leitung@feldblick.test", "pruefung@feldblick.test"], "zufall"
    )
    assert pfad.read_text(encoding="utf-8").splitlines() == [
        "leitung@feldblick.test zufall",
        "pruefung@feldblick.test zufall",
    ]
    assert stat.S_IMODE(pfad.stat().st_mode) == 0o600

"""Reifegrad je Arbeitsablauf: Verweise, Obergrenzen, Dokument und Fassungen."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.db.models import TrlAssessment
from feldblick.validation import maturity

ROOT = Path(__file__).resolve().parents[2]
CPU = "mit echtem Modell auf CPU gemessen"


def _datei() -> maturity.MaturityFile:
    return maturity.load(ROOT / maturity.DEFAULT_FILE)


def test_jeder_nachweis_zeigt_auf_vorhandenes() -> None:
    datei = _datei()
    assert maturity.problems(datei, ROOT) == []
    assert [a.ablauf for a in datei.ablaeufe] == list(maturity.WORKFLOWS)


def test_dokument_ist_aktuell() -> None:
    dokument = (ROOT / "docs/validierung/reifegrad.md").read_text(encoding="utf-8")
    block = maturity.render(_datei())
    assert maturity.replace_block(dokument, block) == dokument


def _nachweis(art: str, **extra: Any) -> dict[str, Any]:
    ziel = {"test": "app/tests/test_a.py::test_b", "lauf": "docs/validierung/laeufe/x"}
    return {"art": art, "ziel": ziel.get(art, "docs/a.md"), "beschreibung": "Ein Nachweis."} | extra


def _einstufung(stufe: int, nachweise: list[dict[str, Any]]) -> dict[str, Any]:
    erster = {
        "ablauf": "bildzuordnung",
        "stufe": stufe,
        "begruendung": "Begründung der Stufe.",
        "nachweise": nachweise,
        "fehlend": ["Ein fehlender Nachweis."],
        "risiken": ["Ein Risiko."],
    }
    weitere = [
        erster | {"ablauf": name, "stufe": 3, "nachweise": [_nachweis("test")]}
        for name in maturity.WORKFLOWS[1:]
    ]
    return {"version": 1, "stand": "2026-12-02", "ablaeufe": [erster, *weitere]}


@pytest.mark.parametrize(
    ("nachweise", "hoechstens"),
    [
        ([_nachweis("dokument")], 2),
        ([_nachweis("test")], 3),
        ([_nachweis("test"), _nachweis("lauf", pruefung="gegen den Simulator geprüft")], 3),
        ([_nachweis("test"), _nachweis("lauf", pruefung=CPU)], 4),
        ([_nachweis("test"), _nachweis("lauf", pruefung=CPU, pruefsatz_art="REVIEW")], 4),
        (
            [
                _nachweis("test"),
                _nachweis("lauf", pruefung=CPU, pruefsatz_art="REVIEW"),
                _nachweis("betrieb"),
            ],
            5,
        ),
        (
            [
                _nachweis("test"),
                _nachweis("lauf", pruefung="auf GPU gemessen", pruefsatz_art="REVIEW"),
                _nachweis("betrieb"),
                _nachweis("stichprobe"),
            ],
            6,
        ),
    ],
)
def test_keine_einstufung_ueber_den_nachweisen(
    nachweise: list[dict[str, Any]], hoechstens: int
) -> None:
    maturity.MaturityFile.model_validate(_einstufung(hoechstens, nachweise))
    with pytest.raises(ValidationError, match="höher eingestuft, als die Nachweise tragen"):
        maturity.MaturityFile.model_validate(_einstufung(hoechstens + 1, nachweise))


def test_unvollstaendige_datei_wird_abgewiesen() -> None:
    daten = _einstufung(3, [_nachweis("test")])
    daten["ablaeufe"] = daten["ablaeufe"][:-1]
    with pytest.raises(ValidationError, match="genau einmal"):
        maturity.MaturityFile.model_validate(daten)
    with pytest.raises(ValidationError, match="Art der Prüfung"):
        maturity.Evidence.model_validate(_nachweis("lauf"))
    with pytest.raises(ValidationError, match="Testname"):
        maturity.Evidence.model_validate(_nachweis("test") | {"ziel": "app/tests/test_a.py"})


def test_verweise_werden_aufgeloest(tmp_path: Path) -> None:
    (tmp_path / "app/tests").mkdir(parents=True)
    (tmp_path / "app/tests/test_a.py").write_text("async def test_b() -> None:\n    pass\n")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/a.md").write_text("# A\n")
    lauf = tmp_path / "docs/validierung/laeufe/x"
    lauf.mkdir(parents=True)
    (lauf / "lauf.json").write_text(
        json.dumps({"art_der_pruefung": CPU, "pruefsatz_art": "SPECIES"}), encoding="utf-8"
    )

    def befund(**daten: Any) -> str | None:
        return maturity.resolve(maturity.Evidence.model_validate(daten), tmp_path)

    assert befund(**_nachweis("test")) is None
    assert befund(**_nachweis("dokument")) is None
    assert "fehlt in" in str(befund(**_nachweis("test", ziel="app/tests/test_a.py::test_c")))
    assert "Testdatei" in str(befund(**_nachweis("test", ziel="app/tests/test_x.py::test_b")))
    assert "Dokument" in str(befund(**_nachweis("dokument", ziel="docs/b.md")))
    assert "keine Kennzahlen" in str(befund(**_nachweis("lauf", pruefung=CPU)))
    (lauf / "kennzahlen.json").write_text("{}", encoding="utf-8")
    assert befund(**_nachweis("lauf", pruefung=CPU, pruefsatz_art="SPECIES")) is None
    simulator = befund(**_nachweis("lauf", pruefung="gegen den Simulator geprüft"))
    assert f"ist {CPU}" in str(simulator)
    feld = befund(**_nachweis("lauf", pruefung=CPU, pruefsatz_art="REVIEW"))
    assert "der Art SPECIES" in str(feld)
    assert "nicht abgelegt" in str(
        befund(**_nachweis("lauf", ziel="docs/validierung/laeufe/y", pruefung=CPU))
    )


async def test_neue_fassung_nur_bei_aenderung(session: AsyncSession) -> None:
    datei = _datei()
    assert await maturity.store(session, datei) == list(maturity.WORKFLOWS)
    assert await maturity.store(session, datei) == []
    erster = datei.ablaeufe[0]
    geaendert = datei.model_copy(
        update={
            "ablaeufe": (
                erster.model_copy(update={"risiken": (*erster.risiken, "Ein weiteres Risiko.")}),
                *datei.ablaeufe[1:],
            )
        }
    )
    assert await maturity.store(session, geaendert) == [erster.ablauf]
    fassungen = list(
        await session.scalars(
            select(TrlAssessment)
            .where(TrlAssessment.workflow == erster.ablauf)
            .order_by(TrlAssessment.version)
        )
    )
    assert [f.version for f in fassungen] == [1, 2]
    assert fassungen[1].risks[-1] == "Ein weiteres Risiko."
    assert fassungen[0].rationale == erster.begruendung
    aktuell = await maturity.current(session)
    assert [a.workflow for a in aktuell] == list(maturity.WORKFLOWS)
    assert aktuell[0].version == 2

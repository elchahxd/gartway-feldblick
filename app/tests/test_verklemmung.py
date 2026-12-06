"""Wiederholung nach einer Verklemmung der Datenbank."""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy.exc import DBAPIError

from feldblick.db import retry


class UrsacheError(Exception):
    def __init__(self, sqlstate: str) -> None:
        super().__init__(sqlstate)
        self.sqlstate = sqlstate


class AdapterError(Exception):
    pass


def fehler(sqlstate: str) -> DBAPIError:
    adapter = AdapterError("Treiber")
    adapter.__cause__ = UrsacheError(sqlstate)
    return DBAPIError("update job", {}, adapter)


class Sitzung:
    def __init__(self) -> None:
        self.zurueckgerollt = 0

    async def rollback(self) -> None:
        self.zurueckgerollt += 1


def test_verklemmung_wird_in_der_ursachenkette_erkannt() -> None:
    assert retry.is_deadlock(fehler("40P01"))
    assert not retry.is_deadlock(fehler("23505"))
    assert not retry.is_deadlock(ValueError("kein Datenbankfehler"))


def test_nach_verklemmung_wird_wiederholt() -> None:
    sitzung = Sitzung()
    versuche: list[int] = []

    async def aktion() -> str:
        versuche.append(1)
        if len(versuche) < 3:
            raise fehler("40P01")
        return "angenommen"

    ergebnis = asyncio.run(retry.after_deadlock(sitzung, aktion))  # type: ignore[arg-type]
    assert ergebnis == "angenommen"
    assert len(versuche) == 3
    assert sitzung.zurueckgerollt == 2


def test_andere_fehler_und_letzter_versuch_werden_weitergereicht() -> None:
    sitzung = Sitzung()

    async def eindeutig() -> str:
        raise fehler("23505")

    with pytest.raises(DBAPIError):
        asyncio.run(retry.after_deadlock(sitzung, eindeutig))  # type: ignore[arg-type]
    assert sitzung.zurueckgerollt == 0

    async def immer() -> str:
        raise fehler("40P01")

    with pytest.raises(DBAPIError):
        asyncio.run(retry.after_deadlock(sitzung, immer))  # type: ignore[arg-type]
    assert sitzung.zurueckgerollt == 2

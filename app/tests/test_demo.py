"""Einrichtung der Demo und Demo-Paket mit vorberechneten Ergebnissen."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select

from feldblick import demo, instance_store
from feldblick.db import session as db_session
from feldblick.db.models import (
    Account,
    AccountRole,
    Job,
    JobStatus,
    Photo,
    Project,
    Role,
    Survey,
)

from .bilder import jpeg_mit_exif
from .hilfen import einstellungen
from .worker_hilfen import ergebnis

GEBIET = [[12.35, 51.3], [12.45, 51.3], [12.45, 51.4], [12.35, 51.4], [12.35, 51.3]]


def _foto(ordner: Path, name: str, saat: int) -> dict[str, Any]:
    inhalt = jpeg_mit_exif(ort=None, saat=saat)
    (ordner / "nah").mkdir(parents=True, exist_ok=True)
    (ordner / "nah" / name).write_bytes(inhalt)
    return {
        "datei": f"nah/{name}",
        "erhebung": "saum",
        "url": f"https://example.org/{name}",
        "sha256": hashlib.sha256(inhalt).hexdigest(),
        "bytes": len(inhalt),
        "lizenz": "CC-BY-4.0",
        "urheber": "Beispiel",
        "quelle": f"https://example.org/{name}",
        "datensatz": "beispiel",
        "ort": {"lat": 51.35, "lon": 12.4, "genauigkeit_m": 6000},
    }


def _manifest(fotos: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "version": 1,
        "projekt": {"name": "Demonstration", "beschreibung": "Fotos aus offenen Quellen."},
        "erhebungen": [
            {
                "schluessel": "saum",
                "name": "Säume",
                "beschreibung": "Nahaufnahmen.",
                "methode": "FREE",
                "gebiet": GEBIET,
                "probeflaechen": [],
            }
        ],
        "fotos": fotos,
    }


@pytest.mark.db
async def test_einrichtung_paket_und_nachtrag(db: None, tmp_path: Path) -> None:
    settings = einstellungen(DATA_DIR=str(tmp_path / "daten"))
    ordner = tmp_path / "fotos"
    erste = [_foto(ordner, "a.jpg", 1), _foto(ordner, "b.jpg", 2)]
    meldungen: list[str] = []

    ergebnis_einrichtung = await demo.setup(settings, _manifest(erste), ordner, meldungen.append)
    assert ergebnis_einrichtung.created
    assert ergebnis_einrichtung.photos == 2
    assert set(ergebnis_einrichtung.passwords) == {e for e, _, _ in demo.ACCOUNTS}
    async with db_session.session_scope() as session:
        projekt = await session.get(Project, ergebnis_einrichtung.project_id)
        assert projekt is not None
        assert projekt.settings[demo.MARKER] == {"manifest": 1}
        erhebung = await session.scalar(select(Survey).where(Survey.project_id == projekt.id))
        assert erhebung is not None
        assert erhebung.total_area_m2 is not None
        assert erhebung.total_area_m2 > 0
        fotos = (await session.scalars(select(Photo).where(Photo.project_id == projekt.id))).all()
        assert {f.license for f in fotos} == {"CC-BY-4.0"}
        assert {f.location_accuracy_m for f in fotos} == {6000}
        erfassung = await session.scalar(
            select(Account).where(Account.email == "erfassung@example.org")
        )
        assert erfassung is not None
        rollen = set(
            (
                await session.scalars(
                    select(AccountRole.role).where(AccountRole.account_id == erfassung.id)
                )
            ).all()
        )
        assert rollen >= {Role.CONTRIBUTOR, Role.REVIEWER}
        instanz = await instance_store.current(session)
        assert instanz.banner_text == demo.BANNER

    # Vorberechnete Ergebnisse gehen durch dieselbe Übernahme wie die eines Workers.
    paket = tmp_path / "paket"
    paket.mkdir()
    umschlag = ergebnis("demo-paket").model_dump(mode="json")
    eintraege = [
        {"foto_sha256": f["sha256"], "art": "capture_kind", "umschlag": umschlag, "dateien": {}}
        for f in erste
    ]
    (paket / "paket.json").write_text(
        json.dumps({"version": 1, "erstellt": "2026-12-02T00:00:00+00:00", "ergebnisse": eintraege})
    )
    eingespielt = await demo.replay(settings, paket, ergebnis_einrichtung.project_id)
    assert eingespielt == 2
    async with db_session.session_scope() as session:
        erledigt = (
            await session.scalars(
                select(Job).where(Job.kind == "capture_kind", Job.status == JobStatus.SUCCEEDED)
            )
        ).all()
    assert {j.worker_id for j in erledigt} == {"demo-paket"}
    assert len(erledigt) == 2

    # Der Export schreibt dieselben Ergebnisse wieder als Paket.
    ziel = tmp_path / "export"
    assert await demo.export_package(settings, ziel) == 2
    geschrieben = demo.load_package(ziel)
    assert set(geschrieben) == {(f["sha256"], "capture_kind") for f in erste}

    # Ein zweiter Lauf ändert nichts, nimmt aber neue Fotos des Manifests auf.
    neu = [*erste, _foto(ordner, "c.jpg", 3)]
    zweiter = await demo.setup(settings, _manifest(neu), ordner, meldungen.append)
    assert not zweiter.created
    assert zweiter.photos == 3
    assert zweiter.passwords == {}
    async with db_session.session_scope() as session:
        anzahl = await session.scalar(select(func.count()).select_from(Project))
    assert anzahl == 1


@pytest.mark.db
async def test_passwoerter_neu_setzen(db: None, tmp_path: Path) -> None:
    settings = einstellungen(DATA_DIR=str(tmp_path / "daten"))
    ordner = tmp_path / "fotos"
    erste = await demo.setup(settings, _manifest([_foto(ordner, "a.jpg", 1)]), ordner, print)
    neue = await demo.reset_passwords()
    assert set(neue) == set(erste.passwords)
    assert all(neue[e] != erste.passwords[e] for e in neue)


def test_manifest_der_demo() -> None:
    manifest = demo.load_manifest()
    assert len(manifest["fotos"]) == 30
    schluessel = {e["schluessel"] for e in manifest["erhebungen"]}
    assert {f["erhebung"] for f in manifest["fotos"]} <= schluessel
    for foto in manifest["fotos"]:
        assert len(foto["sha256"]) == 64
        assert foto["lizenz"]
        assert foto["urheber"]
    arten = {f["datei"].split("/")[0] for f in manifest["fotos"]}
    assert arten == {"nah", "drauf", "luft"}

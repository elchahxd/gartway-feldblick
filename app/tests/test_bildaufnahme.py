"""Bildaufnahme mit selbst erzeugten Bildern."""

from __future__ import annotations

import asyncio
import io
import shutil
import zipfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
import tifffile
from PIL import Image
from sqlalchemy import func, select, text
from typer.testing import CliRunner

from feldblick import cli
from feldblick.config import override_settings
from feldblick.db import session as db_session
from feldblick.db.models import Photo, Role

from .bilder import BESITZER, FOTOGRAF, SERIENNUMMER, _bild, geotiff, jpeg_mit_exif, png_bombe
from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung


@pytest.fixture
async def umgebung(
    db: None, tmp_path: Path
) -> AsyncIterator[tuple[Any, dict[str, str], str, Path]]:
    settings = einstellungen(DATA_DIR=str(tmp_path / "daten"), UPLOAD_MAX_BYTES="400000")
    app = baue_app(settings)
    person = await konto("erfassung@example.org", [Role.CONTRIBUTOR])
    eigenes = await projekt("Wiesen", [person])
    kopf = await sitzung(app, person)
    async with client_fuer(app) as client:
        yield client, kopf, str(eigenes.id), tmp_path / "daten"


async def _hochladen(
    client: Any, kopf: dict[str, str], projekt_id: str, *dateien: tuple[str, bytes]
) -> Any:
    antwort = await client.post(
        f"/api/v1/projects/{projekt_id}/photos",
        files=[("files", (name, inhalt)) for name, inhalt in dateien],
        headers=kopf,
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()


@pytest.mark.db
async def test_exif_mit_ort_und_datensparsamkeit(umgebung: Any) -> None:
    client, kopf, projekt_id, daten = umgebung
    ergebnis = await _hochladen(client, kopf, projekt_id, ("wiese.jpg", jpeg_mit_exif()))
    assert ergebnis["accepted"] == 1
    foto_id = ergebnis["results"][0]["photo_id"]
    foto = (await client.get(f"/api/v1/photos/{foto_id}", headers=kopf)).json()
    assert foto["location"]["lat"] == pytest.approx(52.512345, abs=1e-5)
    assert foto["location"]["lon"] == pytest.approx(13.401234, abs=1e-5)
    assert foto["location_source"] == "EXIF"
    assert foto["captured_at"].startswith("2026-06-14T08:15:00")
    assert foto["metadata"]["kameramodell"] == "Kamerahersteller Modell X"
    assert foto["metadata"]["brennweite_mm"] == pytest.approx(4.25)
    assert foto["metadata"]["kameraneigung_grad"] == pytest.approx(-90.0)
    assert foto["metadata"]["flughoehe_m"] == pytest.approx(30.5)
    assert foto["metadata"]["hoehe_m"] == pytest.approx(42.5)
    assert foto["license"] == "CC-BY-4.0"

    # Seriennummer und Besitzername stehen nirgends: weder in Dateien noch in der Datenbank.
    for pfad in daten.rglob("*"):
        if pfad.is_file():
            inhalt = pfad.read_bytes()
            for koeder in (SERIENNUMMER, BESITZER, FOTOGRAF, "Bildbearbeitung"):
                assert koeder.encode() not in inhalt, pfad
    async with db_session.session_scope() as session:
        abzug = (
            (await session.execute(text("SELECT row_to_json(p)::text FROM photo p")))
            .scalars()
            .all()
        )
    for zeile in abzug:
        for koeder in (SERIENNUMMER, BESITZER, FOTOGRAF):
            assert koeder not in zeile
    original = await client.get(f"/api/v1/photos/{foto_id}/image/original", headers=kopf)
    assert original.status_code == 200
    with Image.open(io.BytesIO(original.content)) as bild:
        exif = bild.getexif()
        assert exif.get(0x0110) == "Modell X"
        assert 0xA431 not in exif.get_ifd(0x8769)
        assert exif.get_ifd(0x8825)


@pytest.mark.db
async def test_ohne_ort_und_ort_auf_der_karte(umgebung: Any) -> None:
    client, kopf, projekt_id, _ = umgebung
    ergebnis = await _hochladen(client, kopf, projekt_id, ("ohne.jpg", jpeg_mit_exif(ort=None)))
    foto_id = ergebnis["results"][0]["photo_id"]
    foto = (await client.get(f"/api/v1/photos/{foto_id}", headers=kopf)).json()
    assert foto["location"] is None
    assert {"code": "ort_fehlt"} in foto["quality_findings"]
    gesetzt = await client.patch(
        f"/api/v1/photos/{foto_id}",
        json={"lat": 52.5, "lon": 14.1, "location_source": "MAP", "location_accuracy_m": 25},
        headers=kopf,
    )
    assert gesetzt.status_code == 200
    daten = gesetzt.json()
    assert daten["location"] == {"lon": 14.1, "lat": 52.5}
    assert daten["location_source"] == "MAP"
    assert daten["location_accuracy_m"] == 25
    assert {"code": "ort_fehlt"} not in daten["quality_findings"]


@pytest.mark.db
async def test_gedrehtes_bild(umgebung: Any) -> None:
    client, kopf, projekt_id, _ = umgebung
    inhalt = jpeg_mit_exif(ausrichtung=6, breite=400, hoehe=200)
    ergebnis = await _hochladen(client, kopf, projekt_id, ("hoch.jpg", inhalt))
    foto_id = ergebnis["results"][0]["photo_id"]
    foto = (await client.get(f"/api/v1/photos/{foto_id}", headers=kopf)).json()
    assert (foto["width"], foto["height"]) == (200, 400)
    vorschau = await client.get(f"/api/v1/photos/{foto_id}/image/mittel", headers=kopf)
    with Image.open(io.BytesIO(vorschau.content)) as bild:
        assert bild.format == "WEBP"
        assert bild.size == (200, 400)


@pytest.mark.db
async def test_dekompressionsbombe_und_falscher_typ(umgebung: Any) -> None:
    client, kopf, projekt_id, daten = umgebung
    ergebnis = await _hochladen(
        client,
        kopf,
        projekt_id,
        ("bombe.png", png_bombe()),
        ("programm.jpg", b"MZ\x90\x00" + b"\x00" * 200),
        ("bild.heic", b"\x00\x00\x00\x18ftypheic" + b"\x00" * 100),
    )
    codes = [r["code"] for r in ergebnis["results"]]
    assert codes == ["bild_zu_gross", "datei_typ", "datei_typ"]
    assert ergebnis["rejected"] == 3
    async with db_session.session_scope() as session:
        assert await session.scalar(select(func.count()).select_from(Photo)) == 0
    assert not list((daten / "originale").rglob("*")) if (daten / "originale").exists() else True


@pytest.mark.db
async def test_zip_mit_pfadausbruch_und_gueltiges_zip(umgebung: Any) -> None:
    client, kopf, projekt_id, daten = umgebung
    boese = io.BytesIO()
    with zipfile.ZipFile(boese, "w") as archiv:
        archiv.writestr("../../ausbruch.jpg", jpeg_mit_exif(saat=3))
    ergebnis = await _hochladen(client, kopf, projekt_id, ("boese.zip", boese.getvalue()))
    assert ergebnis["results"][0]["code"] == "archiv_abgelehnt"
    assert not (daten.parent / "ausbruch.jpg").exists()
    assert not list(daten.parent.rglob("ausbruch.jpg"))

    gut = io.BytesIO()
    with zipfile.ZipFile(gut, "w") as archiv:
        archiv.writestr("ordner/a.jpg", jpeg_mit_exif(saat=4))
        archiv.writestr("ordner/b.jpg", jpeg_mit_exif(saat=5))
        archiv.writestr("__MACOSX/._a.jpg", b"x")
        archiv.writestr("innen.zip", boese.getvalue())
    ergebnis = await _hochladen(client, kopf, projekt_id, ("stapel.zip", gut.getvalue()))
    status = sorted(r["status"] for r in ergebnis["results"])
    assert status == ["abgelehnt", "angenommen", "angenommen"]


@pytest.mark.db
async def test_uebergrosse_datei(umgebung: Any) -> None:
    client, kopf, projekt_id, _ = umgebung
    ergebnis = await _hochladen(
        client, kopf, projekt_id, ("gross.jpg", b"\xff\xd8\xff" + b"0" * 500_000)
    )
    assert ergebnis["results"][0]["code"] == "datei_zu_gross"


@pytest.mark.db
async def test_dubletten_exakt_und_aehnlich(umgebung: Any) -> None:
    client, kopf, projekt_id, _ = umgebung
    inhalt = jpeg_mit_exif(saat=9)
    erstes = await _hochladen(client, kopf, projekt_id, ("a.jpg", inhalt))
    zweites = await _hochladen(client, kopf, projekt_id, ("a-kopie.jpg", inhalt))
    assert zweites["results"][0]["status"] == "dublette"
    assert zweites["results"][0]["duplicate_of"] == erstes["results"][0]["photo_id"]
    with Image.open(io.BytesIO(inhalt)) as bild:
        puffer = io.BytesIO()
        bild.save(puffer, "JPEG", quality=60)
    aehnlich = await _hochladen(client, kopf, projekt_id, ("a-neu.jpg", puffer.getvalue()))
    ergebnis = aehnlich["results"][0]
    assert ergebnis["status"] == "angenommen"
    assert ergebnis["findings"][0]["code"] == "moegliche_dublette"
    assert ergebnis["findings"][0]["fotos"] == [erstes["results"][0]["photo_id"]]


@pytest.mark.db
@pytest.mark.parametrize("kompression", [None, "lzw"])
async def test_geotiff_mit_bekannter_aufloesung(
    umgebung: Any, tmp_path: Path, kompression: str | None
) -> None:
    client, kopf, projekt_id, daten = umgebung
    pfad = tmp_path / "ortho.tif"
    geotiff(pfad, kompression=kompression)
    ergebnis = await _hochladen(client, kopf, projekt_id, ("ortho.tif", pfad.read_bytes()))
    foto_id = ergebnis["results"][0]["photo_id"]
    foto = (await client.get(f"/api/v1/photos/{foto_id}", headers=kopf)).json()
    assert foto["geo"]["epsg"] == 25832
    assert foto["geo"]["bodenaufloesung_m"] == pytest.approx(0.5)
    assert foto["location_source"] == "GEOTIFF"
    async with db_session.session_scope() as session:
        flaeche = await session.scalar(
            select(func.ST_Area(func.ST_Transform(Photo.footprint, 25832)))
        )
    assert flaeche == pytest.approx(150 * 100, rel=1e-3)
    for pfad_im_speicher in (daten / "originale").rglob("*"):
        if pfad_im_speicher.is_file():
            assert SERIENNUMMER.encode() not in pfad_im_speicher.read_bytes()
            with tifffile.TiffFile(pfad_im_speicher) as tif:
                assert tif.pages.first.geotiff_tags["ProjectedCSTypeGeoKey"] == 25832


@pytest.mark.db
async def test_kachelpyramide_fuer_grosse_bilder(db: None, tmp_path: Path) -> None:
    settings = einstellungen(DATA_DIR=str(tmp_path / "daten"))
    app = baue_app(settings)
    person = await konto("gross@example.org", [Role.CONTRIBUTOR])
    eigenes = await projekt("Luftbilder", [person])
    kopf = await sitzung(app, person)
    puffer = io.BytesIO()
    _bild(4200, 300).save(puffer, "PNG")
    async with client_fuer(app) as client:
        ergebnis = await _hochladen(client, kopf, str(eigenes.id), ("breit.png", puffer.getvalue()))
        foto_id = ergebnis["results"][0]["photo_id"]
        pyramide = await client.get(f"/api/v1/photos/{foto_id}/pyramid", headers=kopf)
        assert pyramide.json()["Image"]["Size"] == {"Width": "4200", "Height": "300"}
        kachel = await client.get(f"/api/v1/photos/{foto_id}/tiles/13/0_0.webp", headers=kopf)
        assert kachel.status_code == 200
        assert kachel.headers["content-type"] == "image/webp"
        falsch = await client.get(f"/api/v1/photos/{foto_id}/tiles/13/..%2F0_0.webp", headers=kopf)
        assert falsch.status_code == 404


@pytest.mark.db
async def test_ableitungen_aus_den_originalen_erneuern(
    db: None, database_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Abgeleitete Dateien fehlen in der Sicherung und entstehen danach gleich wieder."""
    daten = tmp_path / "daten"
    app = baue_app(einstellungen(DATA_DIR=str(daten)))
    person = await konto("ableitungen@example.org", [Role.CONTRIBUTOR])
    eigenes = await projekt("Wiederherstellung", [person])
    kopf = await sitzung(app, person)
    breit = io.BytesIO()
    _bild(4200, 300).save(breit, "PNG")
    geotiff(tmp_path / "ortho.tif")
    async with client_fuer(app) as client:
        ergebnis = await _hochladen(
            client,
            kopf,
            str(eigenes.id),
            ("breit.png", breit.getvalue()),
            ("hoch.jpg", jpeg_mit_exif(ausrichtung=6, breite=400, hoehe=200)),
            ("ortho.tif", (tmp_path / "ortho.tif").read_bytes()),
        )
    assert ergebnis["accepted"] == 3
    abgeleitet = daten / "abgeleitet"

    def inhalt() -> dict[str, bytes]:
        return {
            str(pfad.relative_to(abgeleitet)): pfad.read_bytes()
            for pfad in sorted(abgeleitet.rglob("*"))
            if pfad.is_file()
        }

    vorher = inhalt()
    assert sum(name.endswith("kacheln/pyramide.json") for name in vorher) == 1
    shutil.rmtree(abgeleitet)

    for name, wert in {
        "APP_URL": "http://localhost:8000",
        "DATABASE_URL": database_url,
        "SESSION_SECRET": "s" * 40,
        "DATA_DIR": str(daten),
        "LLM_BASE_URL": "http://127.0.0.1:9/v1",
        "LLM_MODEL": "simulator",
        "LLM_CONTEXT_TOKENS": "8192",
    }.items():
        monkeypatch.setenv(name, wert)
    override_settings(None)

    async def erneuern() -> Any:
        return await asyncio.to_thread(CliRunner().invoke, cli.app, ["ableitungen", "erneuern"])

    try:
        erster = await erneuern()
        assert erster.exit_code == 0, erster.output
        assert "Abgeleitete Dateien für 3 von 3 Fotos neu geschrieben." in erster.output
        # Byte für Byte dieselben Dateien wie bei der Aufnahme.
        assert inhalt() == vorher

        # Fehlt die Beschreibung der Pyramide, gilt das Foto als unvollständig.
        next(abgeleitet.rglob("pyramide.json")).unlink()
        zweiter = await erneuern()
        assert "Abgeleitete Dateien für 1 von 3 Fotos neu geschrieben." in zweiter.output
        assert inhalt() == vorher

        # Ohne Original lässt sich nichts ableiten, der Befehl nennt das und endet mit Code 1.
        schluessel = next(abgeleitet.iterdir()).name
        shutil.rmtree(abgeleitet / schluessel)
        (daten / "originale" / schluessel[:2] / schluessel[2:4] / schluessel).unlink()
        dritter = await erneuern()
        assert dritter.exit_code == 1
        assert f"Das Original fehlt für 1 von 3 Fotos, etwa {schluessel}." in dritter.output
    finally:
        override_settings(None)
        db_session.configure(database_url)

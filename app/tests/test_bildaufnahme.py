"""Bildaufnahme mit selbst erzeugten Bildern."""

from __future__ import annotations

import asyncio
import hashlib
import io
import shutil
import struct
import uuid
import zipfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import tifffile
from PIL import Image, ImageCms
from sqlalchemy import func, select, text
from typer.testing import CliRunner

from feldblick import cli
from feldblick.config import override_settings
from feldblick.db import session as db_session
from feldblick.db.models import Photo, Role
from feldblick.photos import geotiff as geotiff_modul
from feldblick.photos import ingest, metadata
from feldblick.photos.storage import Storage
from feldblick_analyse.images import load_image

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


# Geo-Kennungen, die sich nicht auswerten lassen
BENUTZERDEFINIERT = [1, 1, 0, 4, 1024, 0, 1, 1, 1025, 0, 1, 1, 2048, 0, 1, 4258, 3072, 0, 1, 32767]
UNBEKANNTER_CODE = [1, 1, 0, 3, 1024, 0, 1, 1, 1025, 0, 1, 1, 3072, 0, 1, 30000]
PROJEKTION_ALS_GEOGRAFISCH = [1, 1, 0, 3, 1024, 0, 1, 2, 1025, 0, 1, 1, 2048, 0, 1, 25832]
OHNE_MODELLTYP = [1, 1, 0, 1, 1025, 0, 1, 1]


@pytest.mark.db
@pytest.mark.parametrize(
    ("schluessel", "skala"),
    [
        (BENUTZERDEFINIERT, (0.05, 0.05)),
        (UNBEKANNTER_CODE, (0.05, 0.05)),
        (PROJEKTION_ALS_GEOGRAFISCH, (0.05, 0.05)),
        (OHNE_MODELLTYP, (0.05, 0.05)),
        (None, (0.0, 0.5)),
    ],
    ids=["benutzerdefiniert", "unbekannter_code", "modelltyp", "ohne_modelltyp", "ohne_flaeche"],
)
async def test_fehlerhafte_georeferenz_lehnt_nur_das_geotiff_ab(
    umgebung: Any, tmp_path: Path, schluessel: list[int] | None, skala: tuple[float, float]
) -> None:
    client, kopf, projekt_id, _ = umgebung
    pfad = tmp_path / "ortho.tif"
    geotiff(pfad, schluessel=schluessel, skala=skala, ecke=(650000.0, 5780000.0))
    archiv = io.BytesIO()
    with zipfile.ZipFile(archiv, "w") as zip_datei:
        zip_datei.writestr("gut.jpg", jpeg_mit_exif(saat=9))
        zip_datei.writestr("ortho.tif", pfad.read_bytes())
    ergebnis = await _hochladen(client, kopf, projekt_id, ("fotos.zip", archiv.getvalue()))
    nach_name = {r["file_name"]: r for r in ergebnis["results"]}
    assert nach_name["gut.jpg"]["status"] == "angenommen"
    abgelehnt = nach_name["ortho.tif"]
    assert abgelehnt["status"] == "abgelehnt"
    assert abgelehnt["code"] == "georeferenz_ungueltig"
    assert "EPSG" in abgelehnt["message"]["de"]
    assert await _fotos_im_projekt() == 1


def _farbmuster() -> np.ndarray:
    """Farbflächen von 25 mal 15 Pixeln, darunter der Testwert (15, 150, 240)."""
    farben = [
        [(15, 150, 240), (200, 40, 30), (30, 160, 60)],
        [(240, 220, 20), (90, 20, 140), (128, 128, 128)],
        [(250, 250, 250), (10, 10, 10), (60, 200, 210)],
    ]
    return np.kron(np.asarray(farben, dtype=np.uint8), np.ones((15, 25, 1), dtype=np.uint8))


@pytest.mark.db
@pytest.mark.parametrize("planar", [False, True], ids=["verschachtelt", "planar"])
async def test_tiff_behaelt_seine_farben_fuer_vorschau_und_worker(
    umgebung: Any, tmp_path: Path, planar: bool
) -> None:
    client, kopf, projekt_id, daten = umgebung
    muster = _farbmuster()
    assert muster.shape == (45, 75, 3)
    pfad = tmp_path / "farben.tif"
    geotiff(pfad, daten=muster, planar=planar)
    assert np.array_equal(np.asarray(load_image(pfad, max_side=4096)), muster)
    ergebnis = await _hochladen(client, kopf, projekt_id, ("farben.tif", pfad.read_bytes()))
    eintrag = ergebnis["results"][0]
    assert eintrag["status"] == "angenommen", eintrag
    async with db_session.session_scope() as session:
        foto = await session.get(Photo, uuid.UUID(eintrag["photo_id"]))
        assert foto is not None
        schluessel = foto.storage_key
    ablage = Storage(daten)
    original = ablage.original_path(schluessel)
    assert np.array_equal(np.asarray(load_image(original, max_side=4096)), muster)
    assert np.array_equal(ingest._stored_image(original, "image/tiff", 10**8), muster)
    with Image.open(ablage.derived_path(schluessel, "klein.webp")) as bild:
        vorschau = np.asarray(bild.convert("RGB")).astype(int)
    assert vorschau.shape == muster.shape
    # Die Vorschau ist verlustbehaftet komprimiert, verglichen wird die Mitte jeder Farbfläche.
    for zeile in range(3):
        for spalte in range(3):
            y, x = 15 * zeile + 7, 25 * spalte + 12
            abweichung = np.abs(vorschau[y, x] - muster[y, x].astype(int)).max()
            assert abweichung <= 8, (zeile, spalte, vorschau[y, x], muster[y, x])


@pytest.mark.parametrize("farbmodell", ["palette", "cmyk", "graustufen", "weiss_als_null"])
def test_vorschau_liest_tiff_wie_der_worker(tmp_path: Path, farbmodell: str) -> None:
    muster = _farbmuster()
    pfad = tmp_path / f"{farbmodell}.tif"
    if farbmodell == "palette":
        stufen = np.arange(256, dtype=np.uint16)
        tabelle = np.stack([stufen * 257, (255 - stufen) * 257, np.full(256, 100 * 257)])
        tifffile.imwrite(pfad, muster[..., 0], photometric="palette", colormap=tabelle)
    elif farbmodell == "cmyk":
        schwarz = np.full((*muster.shape[:2], 1), 40, dtype=np.uint8)
        tifffile.imwrite(pfad, np.concatenate([muster, schwarz], -1), photometric="separated")
    elif farbmodell == "graustufen":
        tifffile.imwrite(pfad, muster[..., 1], photometric="minisblack")
    else:
        tifffile.imwrite(pfad, muster[..., 2], photometric="miniswhite")
    vorher = np.asarray(load_image(pfad, max_side=4096))
    geotiff_modul.sanitize_tiff(pfad)
    vorschau = geotiff_modul.read_rgb(pfad)
    assert np.array_equal(vorschau, vorher)
    assert np.array_equal(np.asarray(load_image(pfad, max_side=4096)), vorher)


@pytest.mark.parametrize("art", ["graustufen_16_bit", "rgb_16_bit", "rgb_gleitkomma"])
def test_vorschau_und_worker_sehen_bei_mehr_als_acht_bit_dieselben_werte(
    tmp_path: Path, art: str
) -> None:
    muster = _farbmuster()
    pfad = tmp_path / f"{art}.tif"
    if art == "graustufen_16_bit":
        tifffile.imwrite(pfad, muster[..., 1].astype(np.uint16) * 200 + 300)
    elif art == "rgb_16_bit":
        tifffile.imwrite(pfad, muster.astype(np.uint16) * 180 + 40, photometric="rgb")
    else:
        tifffile.imwrite(pfad, muster.astype(np.float32) / 300 + 0.1, photometric="rgb")
    erwartet = geotiff_modul.read_rgb(pfad)
    geotiff_modul.sanitize_tiff(pfad)
    assert np.array_equal(geotiff_modul.read_rgb(pfad), erwartet)
    assert np.array_equal(np.asarray(load_image(pfad, max_side=4096)), erwartet)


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


# --- Bereinigung der Originale ---------------------------------------------------

ANHANG_KOEDER = b"Koeder im Anhang"


def _segment(marker: int, nutzlast: bytes) -> bytes:
    return bytes((0xFF, marker)) + struct.pack(">H", len(nutzlast) + 2) + nutzlast


def _vor_dem_zweiten_scan(jpeg: bytes, *segmente: bytes) -> bytes:
    erster = jpeg.index(b"\xff\xda")
    zweiter = jpeg.index(b"\xff\xda", erster + 2)
    return jpeg[:zweiter] + b"".join(segmente) + jpeg[zweiter:]


def _pixel(inhalt: bytes) -> np.ndarray:
    with Image.open(io.BytesIO(inhalt)) as bild:
        return np.asarray(bild.convert("RGB"))


def _bereinigt(inhalt: bytes, typ: str, tmp_path: Path) -> bytes:
    pfad = tmp_path / "bild"
    pfad.write_bytes(inhalt)
    with Image.open(io.BytesIO(inhalt)) as quelle:
        metadata.sanitize_file(pfad, typ, quelle)
    return pfad.read_bytes()


def _zweitbild_hinter_dem_bildende() -> bytes:
    return jpeg_mit_exif(ort=None, saat=5) + jpeg_mit_exif(
        breite=32, hoehe=24, saat=6, ort=(48.137154, 11.576124)
    )


def _mpo_mit_index() -> bytes:
    puffer = io.BytesIO()
    _bild(64, 48, 7).save(
        puffer, "MPO", save_all=True, append_images=[_bild(32, 24, 8)], exif=b"", quality=90
    )
    return puffer.getvalue() + ANHANG_KOEDER


def _progressiv_mit_segmenten_zwischen_den_scans() -> bytes:
    puffer = io.BytesIO()
    _bild(96, 64, 9).save(puffer, "JPEG", progressive=True, restart_marker_blocks=1)
    return _vor_dem_zweiten_scan(
        puffer.getvalue(),
        _segment(0xFE, ANHANG_KOEDER),
        _segment(0xED, b"Photoshop 3.0\x00" + SERIENNUMMER.encode()),
    )


def _fremde_segmente_im_kopf() -> bytes:
    profil = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    puffer = io.BytesIO()
    _bild(64, 48, 10).save(puffer, "JPEG", icc_profile=profil, quality=90)
    jpeg = puffer.getvalue()
    fremd = b"".join(
        (
            _segment(0xE0, b"JFXX\x00\x10" + ANHANG_KOEDER),
            _segment(0xE2, b"MPF\x00" + BESITZER.encode()),
            _segment(0xEF, FOTOGRAF.encode()),
            _segment(0xFE, SERIENNUMMER.encode()),
        )
    )
    return jpeg[:2] + fremd + jpeg[2:] + b"\xff\xd9" + ANHANG_KOEDER


JPEG_FAELLE = {
    "zweitbild_hinter_dem_bildende": _zweitbild_hinter_dem_bildende,
    "mpo_mit_index": _mpo_mit_index,
    "progressiv_mit_segmenten_zwischen_den_scans": _progressiv_mit_segmenten_zwischen_den_scans,
    "fremde_segmente_im_kopf": _fremde_segmente_im_kopf,
}


@pytest.mark.parametrize("fall", list(JPEG_FAELLE))
def test_bereinigtes_jpeg_endet_mit_dem_ersten_bild(fall: str, tmp_path: Path) -> None:
    inhalt = JPEG_FAELLE[fall]()
    bereinigt = _bereinigt(inhalt, "image/jpeg", tmp_path)
    for koeder in (SERIENNUMMER, BESITZER, FOTOGRAF):
        assert koeder.encode() not in bereinigt
    assert ANHANG_KOEDER not in bereinigt
    assert b"MPF\x00" not in bereinigt
    assert bereinigt.endswith(b"\xff\xd9")
    assert b"\xff\xd8" not in bereinigt[2:]
    with Image.open(io.BytesIO(bereinigt)) as bild:
        assert bild.format == "JPEG"
        assert getattr(bild, "n_frames", 1) == 1
        assert not bild.getexif().get_ifd(0x8825)
    # Die Bilddaten bleiben Pixel für Pixel dieselben.
    assert np.array_equal(_pixel(bereinigt), _pixel(inhalt))


def test_bereinigung_behaelt_farbprofil_und_erlaubte_auswahl(tmp_path: Path) -> None:
    inhalt = _fremde_segmente_im_kopf()
    with Image.open(io.BytesIO(inhalt)) as quelle:
        profil = quelle.info["icc_profile"]
    bereinigt = _bereinigt(inhalt, "image/jpeg", tmp_path)
    with Image.open(io.BytesIO(bereinigt)) as bild:
        assert bild.info["icc_profile"] == profil
    mit_exif = _bereinigt(jpeg_mit_exif(), "image/jpeg", tmp_path)
    with Image.open(io.BytesIO(mit_exif)) as bild:
        exif = bild.getexif()
        assert exif.get(0x0110) == "Modell X"
        assert exif.get_ifd(0x8769).get(0x9003) == "2026:06:14 10:15:00"
        assert exif.get_ifd(0x8825)
    # Eine zweite Bereinigung ändert nichts mehr.
    assert _bereinigt(mit_exif, "image/jpeg", tmp_path) == mit_exif


def _png_mit_text_und_anhang() -> bytes:
    from PIL import PngImagePlugin

    text = PngImagePlugin.PngInfo()
    text.add_text("Author", FOTOGRAF)
    text.add_itxt("XML:com.adobe.xmp", f"<x>{SERIENNUMMER}</x>")
    puffer = io.BytesIO()
    _bild(64, 48, 11).save(puffer, "PNG", pnginfo=text)
    return puffer.getvalue() + ANHANG_KOEDER


def _webp_mit_fremden_abschnitten() -> bytes:
    puffer = io.BytesIO()
    _bild(64, 48, 12).save(puffer, "WEBP", xmp=f"<x>{SERIENNUMMER}</x>".encode(), lossless=True)
    daten = puffer.getvalue()
    fremd = b"KOED" + struct.pack("<I", len(BESITZER.encode())) + BESITZER.encode()
    if len(BESITZER.encode()) & 1:
        fremd += b"\x00"
    nutzlast = daten[8:] + fremd
    return b"RIFF" + struct.pack("<I", len(nutzlast)) + nutzlast + b"VP8 " + ANHANG_KOEDER


@pytest.mark.parametrize(
    ("typ", "erzeugen"),
    [("image/png", _png_mit_text_und_anhang), ("image/webp", _webp_mit_fremden_abschnitten)],
    ids=["png", "webp"],
)
def test_bereinigte_png_und_webp_enden_mit_dem_bild(
    typ: str, erzeugen: Any, tmp_path: Path
) -> None:
    inhalt = erzeugen()
    bereinigt = _bereinigt(inhalt, typ, tmp_path)
    for koeder in (SERIENNUMMER.encode(), BESITZER.encode(), FOTOGRAF.encode(), ANHANG_KOEDER):
        assert koeder not in bereinigt
    if typ == "image/webp":
        assert struct.unpack("<I", bereinigt[4:8])[0] == len(bereinigt) - 8
    else:
        assert bereinigt.endswith(b"IEND\xaeB`\x82")
    assert np.array_equal(_pixel(bereinigt), _pixel(inhalt))


@pytest.mark.db
@pytest.mark.parametrize("fehler", ["daten_hinter_dem_bild", "feld_ausserhalb_der_auswahl"])
async def test_bereinigung_prueft_ihr_ergebnis(
    umgebung: Any, monkeypatch: pytest.MonkeyPatch, fehler: str
) -> None:
    """Eine Bereinigung, die etwas übersieht, führt zur Ablehnung und legt nichts ab."""
    client, kopf, projekt_id, daten = umgebung
    if fehler == "daten_hinter_dem_bild":
        bereinigen, pruefen = metadata._CLEANERS["image/jpeg"]
        monkeypatch.setitem(
            metadata._CLEANERS,
            "image/jpeg",
            (lambda inhalt, exif: bereinigen(inhalt, exif) + ANHANG_KOEDER, pruefen),
        )
    else:
        auswahl = metadata._allowed_exif

        def mit_name(meta: Any, quelle: Image.Exif) -> bytes:
            exif = Image.Exif()
            exif.load(auswahl(meta, quelle))
            exif[0x013B] = FOTOGRAF
            return bytes(exif.tobytes())

        monkeypatch.setattr(metadata, "_allowed_exif", mit_name)
    ergebnis = await _hochladen(client, kopf, projekt_id, ("wiese.jpg", jpeg_mit_exif(saat=13)))
    assert ergebnis["results"][0]["status"] == "abgelehnt"
    assert ergebnis["results"][0]["code"] == "datei_abgelehnt"
    originale = daten / "originale"
    assert not originale.exists() or not any(p.is_file() for p in originale.rglob("*"))


@pytest.mark.db
async def test_original_endet_mit_dem_ersten_bild(umgebung: Any) -> None:
    """Ein angehängtes Zweitbild mit Ort und Namen erreicht weder Ablage noch Schnittstelle."""
    client, kopf, projekt_id, daten = umgebung
    ergebnis = await _hochladen(
        client, kopf, projekt_id, ("anhang.jpg", _zweitbild_hinter_dem_bildende())
    )
    assert ergebnis["accepted"] == 1
    foto_id = ergebnis["results"][0]["photo_id"]
    original = await client.get(f"/api/v1/photos/{foto_id}/image/original", headers=kopf)
    assert original.status_code == 200
    assert original.content.endswith(b"\xff\xd9")
    assert b"\xff\xd8" not in original.content[2:]
    with Image.open(io.BytesIO(original.content)) as bild:
        assert not bild.getexif().get_ifd(0x8825)
    for pfad in daten.rglob("*"):
        if pfad.is_file():
            inhalt = pfad.read_bytes()
            for koeder in (SERIENNUMMER, BESITZER, FOTOGRAF):
                assert koeder.encode() not in inhalt, pfad
    foto = (await client.get(f"/api/v1/photos/{foto_id}", headers=kopf)).json()
    assert foto["location"] is None


@pytest.mark.db
async def test_aeltere_originale_lassen_sich_nachbereinigen(umgebung: Any) -> None:
    client, kopf, projekt_id, daten = umgebung
    ergebnis = await _hochladen(client, kopf, projekt_id, ("wiese.jpg", jpeg_mit_exif(saat=14)))
    foto_id = ergebnis["results"][0]["photo_id"]
    storage = Storage(daten)
    # Stand einer früheren Version: dasselbe Original mit angehängtem Zweitbild
    async with db_session.session_scope() as session:
        foto = await session.get(Photo, uuid.UUID(foto_id))
        assert foto is not None
        neu = storage.original_path(foto.storage_key).read_bytes()
        alt = neu + jpeg_mit_exif(breite=32, hoehe=24, saat=15)
        alter_schluessel = hashlib.sha256(alt).hexdigest()
        storage.original_path(alter_schluessel).parent.mkdir(parents=True, exist_ok=True)
        storage.original_path(alter_schluessel).write_bytes(alt)
        storage.derived_dir(foto.storage_key).rename(storage.derived_dir(alter_schluessel))
        storage.original_path(foto.storage_key).unlink()
        neuer_schluessel = foto.storage_key
        foto.storage_key = alter_schluessel
    async with db_session.session_scope() as session:
        erster = await ingest.resanitize_originals(session, storage, 10_000_000)
    assert (erster.checked, erster.rewritten, erster.missing, erster.rejected) == (1, 1, [], [])
    async with db_session.session_scope() as session:
        foto = await session.get(Photo, uuid.UUID(foto_id))
        assert foto is not None
        assert foto.storage_key == neuer_schluessel
        assert foto.size_bytes == len(neu)
    assert storage.original_path(neuer_schluessel).read_bytes() == neu
    assert not storage.original_path(alter_schluessel).exists()
    assert not storage.derived_dir(alter_schluessel).exists()
    vorschau = await client.get(f"/api/v1/photos/{foto_id}/image/mittel", headers=kopf)
    assert vorschau.status_code == 200
    for koeder in (SERIENNUMMER, BESITZER, FOTOGRAF):
        assert all(
            koeder.encode() not in pfad.read_bytes() for pfad in daten.rglob("*") if pfad.is_file()
        )
    async with db_session.session_scope() as session:
        zweiter = await ingest.resanitize_originals(session, storage, 10_000_000)
    assert (zweiter.checked, zweiter.rewritten) == (1, 0)


# --- Zeitangaben ------------------------------------------------------------------


@pytest.mark.db
async def test_zeitversatz_ausserhalb_der_zeitzonen_laesst_das_foto_gelten(
    umgebung: Any,
) -> None:
    client, kopf, projekt_id, _ = umgebung
    ergebnis = await _hochladen(
        client,
        kopf,
        projekt_id,
        ("ungueltig.jpg", jpeg_mit_exif(versatz="+24:00", saat=16)),
        ("westlich.jpg", jpeg_mit_exif(versatz="-03:30", saat=17)),
    )
    assert ergebnis["accepted"] == 2
    ungueltig, westlich = (r["photo_id"] for r in ergebnis["results"])
    foto = (await client.get(f"/api/v1/photos/{ungueltig}", headers=kopf)).json()
    # Ohne gültigen Versatz gilt die Ortszeit der Instanz, im Juni MESZ.
    assert foto["captured_at"].startswith("2026-06-14T08:15:00")
    foto = (await client.get(f"/api/v1/photos/{westlich}", headers=kopf)).json()
    assert foto["captured_at"].startswith("2026-06-14T13:45:00")


@pytest.mark.db
@pytest.mark.parametrize(
    ("aufnahme", "versatz"),
    [
        ("0001:01:01 00:30:00", "+14:00"),
        ("0001:01:01 00:30:00", ""),
        ("9999:12:31 23:30:00", "-12:00"),
        ("1799:12:31 12:00:00", "+01:00"),
        ("3000:01:01 12:00:00", "+01:00"),
    ],
)
async def test_aufnahmezeit_ausserhalb_des_zeitraums_gilt_als_fehlend(
    umgebung: Any, aufnahme: str, versatz: str
) -> None:
    client, kopf, projekt_id, _ = umgebung
    ergebnis = await _hochladen(
        client,
        kopf,
        projekt_id,
        ("rand.jpg", jpeg_mit_exif(aufnahme=aufnahme, versatz=versatz, saat=18)),
        ("gueltig.jpg", jpeg_mit_exif(saat=19)),
    )
    assert ergebnis["accepted"] == 2
    rand, gueltig = (r["photo_id"] for r in ergebnis["results"])
    foto = (await client.get(f"/api/v1/photos/{rand}", headers=kopf)).json()
    assert foto["captured_at"] is None
    foto = (await client.get(f"/api/v1/photos/{gueltig}", headers=kopf)).json()
    assert foto["captured_at"].startswith("2026-06-14T08:15:00")


# --- Gleichzeitige Uploads ------------------------------------------------------------


def _nach_der_dublettenpruefung_warten(
    monkeypatch: pytest.MonkeyPatch, anzahl: int, betroffen: set[str]
) -> None:
    """Hält die ersten `anzahl` Prüfungen auf Dubletten an, bis alle sie hinter sich haben."""
    original = ingest._duplicate
    schranke = asyncio.Barrier(anzahl)
    gezaehlt = [0]

    async def pruefen(db: Any, projekt_id: uuid.UUID, pruefsumme: str) -> uuid.UUID | None:
        gefunden = await original(db, projekt_id, pruefsumme)
        if pruefsumme in betroffen and gezaehlt[0] < anzahl:
            gezaehlt[0] += 1
            await asyncio.wait_for(schranke.wait(), timeout=20)
        return gefunden

    monkeypatch.setattr(ingest, "_duplicate", pruefen)


async def _fotos_im_projekt() -> int:
    async with db_session.session_scope() as session:
        return int(await session.scalar(select(func.count()).select_from(Photo)) or 0)


@pytest.mark.db
async def test_gleichzeitige_uploads_derselben_datei(
    umgebung: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, kopf, projekt_id, _ = umgebung
    gleich, anders = jpeg_mit_exif(saat=18), jpeg_mit_exif(saat=19)
    _nach_der_dublettenpruefung_warten(monkeypatch, 2, {hashlib.sha256(gleich).hexdigest()})
    einzeln, mehrfach = await asyncio.gather(
        _hochladen(client, kopf, projekt_id, ("gleich.jpg", gleich)),
        _hochladen(client, kopf, projekt_id, ("gleich.jpg", gleich), ("anders.jpg", anders)),
    )
    ergebnisse = [einzeln["results"][0], mehrfach["results"][0]]
    angenommen = [r for r in ergebnisse if r["status"] == "angenommen"]
    dubletten = [r for r in ergebnisse if r["status"] == "dublette"]
    assert len(angenommen) == 1
    assert len(dubletten) == 1
    assert dubletten[0]["duplicate_of"] == angenommen[0]["photo_id"]
    assert mehrfach["results"][1]["status"] == "angenommen"
    assert await _fotos_im_projekt() == 2


@pytest.mark.db
async def test_gleichzeitige_uploads_in_verschiedener_reihenfolge(
    umgebung: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, kopf, projekt_id, _ = umgebung
    erste, zweite = jpeg_mit_exif(saat=20), jpeg_mit_exif(saat=21)
    pruefsummen = {hashlib.sha256(erste).hexdigest(), hashlib.sha256(zweite).hexdigest()}
    _nach_der_dublettenpruefung_warten(monkeypatch, 2, pruefsummen)
    vorwaerts, rueckwaerts = await asyncio.gather(
        _hochladen(client, kopf, projekt_id, ("a.jpg", erste), ("b.jpg", zweite)),
        _hochladen(client, kopf, projekt_id, ("b.jpg", zweite), ("a.jpg", erste)),
    )
    ergebnisse = vorwaerts["results"] + rueckwaerts["results"]
    angenommen = {r["file_name"]: r["photo_id"] for r in ergebnisse if r["status"] == "angenommen"}
    assert sorted(angenommen) == ["a.jpg", "b.jpg"]
    for r in ergebnisse:
        if r["status"] == "dublette":
            assert r["duplicate_of"] == angenommen[r["file_name"]]
        elif r["status"] == "abgelehnt":
            assert r["code"] == "gleichzeitig_hochgeladen"
    assert await _fotos_im_projekt() == 2

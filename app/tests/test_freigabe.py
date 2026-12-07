"""Sensible Taxa, öffentliche Freigabe einer Erhebung und unkenntlich gemachte Fotos.

Die Liste sensibler Taxa wird von Hand und aus Dateien gepflegt. Ein Taxon der Liste
verallgemeinert die Orte in der öffentlichen Leseansicht und im Export. Fotos der Leseansicht
kommen ohne Metadaten, Personen und Kennzeichen sind unkenntlich. Die Erkennung übernimmt hier
der Analyse-Simulator, der Flächen in den Markierungsfarben als Personen und Kennzeichen meldet.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import secrets
import uuid
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from PIL import Image, ImageDraw
from sqlalchemy import func, select
from typer.testing import CliRunner

from analyse_simulator.worker import Simulator
from feldblick import audit
from feldblick.cli import app as kommandozeile
from feldblick.config import hash_token, override_settings
from feldblick.db import session as db_session
from feldblick.db.models import (
    AuditEvent,
    CaptureKind,
    Job,
    Role,
    SamplingDesign,
    SensitiveTaxon,
    StructureCluster,
    StructureResult,
    Survey,
    SurveyMethod,
    SurveyShare,
    Taxon,
)
from feldblick.taxa import sensitive
from feldblick_protokoll import Capabilities
from feldblick_protokoll.client import WorkerClient
from feldblick_protokoll.loop import run

from .bilder import jpeg_mit_exif
from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung
from .test_erhebungen import GEBIET
from .test_export import EMAIL, _bestand, _exportieren, _foto, _zip
from .worker_hilfen import TOKEN, Anlage

# Flächen im Testfoto als x0, y0, x1, y1 in Pixeln. Jede trägt feine Streifen in zwei Tönen.
PERSON = (100, 150, 300, 450)
KENNZEICHEN = (600, 520, 800, 580)
VERGLEICH = (420, 100, 560, 300)
MAGENTA = ((255, 0, 255), (190, 0, 190))
CYAN = ((0, 255, 255), (0, 190, 190))
GRUEN = ((70, 125, 55), (25, 75, 15))


@pytest.fixture
async def anlage(db: None, tmp_path: Path) -> Anlage:
    settings = einstellungen(DATA_DIR=str(tmp_path / "daten"), WORKER_TOKENS=hash_token(TOKEN))
    app = baue_app(settings)
    person = await konto(EMAIL, [Role.CONTRIBUTOR, Role.REVIEWER, Role.MANAGER])
    eigenes = await projekt("Wiesenmonitoring", [person])
    kopf = await sitzung(app, person)
    return Anlage(app, settings, kopf, eigenes.id, httpx.ASGITransport(app=app))


async def _verwaltung(anlage: Anlage) -> dict[str, str]:
    return await sitzung(anlage.app, await konto("verwaltung@example.org", [Role.ADMIN]))


async def _anfrage(
    anlage: Anlage,
    methode: str,
    pfad: str,
    status: int,
    kopf: dict[str, str] | None = None,
    **werte: Any,
) -> Any:
    async with client_fuer(anlage.app) as client:
        antwort = await client.request(methode, f"/api/v1{pfad}", headers=kopf or {}, **werte)
    assert antwort.status_code == status, antwort.text
    return antwort.json() if antwort.content else None


def _zugang(freigabe: dict[str, Any]) -> str:
    pfad = str(freigabe["path"])
    assert pfad.startswith("/oeffentlich/")
    return pfad.removeprefix("/oeffentlich/")


def test_liste_aus_json_und_csv() -> None:
    aus_json = sensitive.parse(
        json.dumps({"taxa": [{"name": " Bellis   perennis "}, {"gbif_key": 5358748}]}).encode(),
        "liste.json",
    )
    assert aus_json == [sensitive.Entry("Bellis perennis"), sensitive.Entry(None, 5358748)]
    aus_csv = sensitive.parse(b"name,gbif_key\nBellis perennis,\n,5358748\n\n,5358748\n", "l.csv")
    assert aus_csv == aus_json
    for inhalt, name, code in (
        (b"art\nBellis\n", "l.csv", "spalte_fehlt"),
        (b"name\n", "l.csv", "datei_leer"),
        (b"gbif_key\nabc\n", "l.csv", "gbif_key_ungueltig"),
        ("name,gbif_key\nCypripedium calceolus,²\n".encode(), "l.csv", "gbif_key_ungueltig"),
        ("gbif_key\n٣\n".encode(), "l.csv", "gbif_key_ungueltig"),
        (f"gbif_key\n{2**63}\n".encode(), "l.csv", "gbif_key_ungueltig"),
        (b"gbif_key\n0\n", "l.csv", "gbif_key_ungueltig"),
        (json.dumps({"taxa": [{"gbif_key": "³"}]}).encode(), "l.json", "gbif_key_ungueltig"),
        (b"{kein json", "l.json", "datei_unlesbar"),
        (b"\xff\xfe\x00", "l.csv", "datei_unlesbar"),
        (b"x" * (sensitive.MAX_BYTES + 1), "l.csv", "datei_zu_gross"),
    ):
        with pytest.raises(sensitive.ListError) as fehler:
            sensitive.parse(inhalt, name)
        assert fehler.value.code == code


@pytest.mark.db
async def test_liste_freigabe_und_export(anlage: Anlage) -> None:
    bestand = await _bestand(anlage)
    verwaltung = await _verwaltung(anlage)
    erhebung = bestand.erhebung_id

    # Die Projektleitung legt eine Freigabe an. Für Fotos mit offener Lizenz wird die Erkennung
    # von Personen und Kennzeichen eingereiht, das interne Foto erscheint ohne Bild.
    freigabe = await _anfrage(anlage, "POST", f"/surveys/{erhebung}/shares", 201, anlage.kopf)
    assert freigabe["privacy_jobs"] == 2
    zugang = _zugang(freigabe)
    async with db_session.session_scope() as db:
        zeile = await db.get(SurveyShare, uuid.UUID(freigabe["id"]))
        assert zeile is not None
        assert zeile.token_hash == hash_token(zugang)
        assert zugang not in zeile.token_hash
    gelistet = await _anfrage(anlage, "GET", f"/surveys/{erhebung}/shares", 200, anlage.kopf)
    assert [f["id"] for f in gelistet] == [freigabe["id"]]
    assert "path" not in gelistet[0]

    async with client_fuer(anlage.app) as client:
        antwort = await client.get(f"/api/v1/public/{zugang}")
    assert antwort.status_code == 200
    assert "no-store" in antwort.headers["cache-control"]
    ansicht = antwort.json()
    assert ansicht["name"] == "Wiese am Auenwald"
    assert ansicht["license"] == "CC-BY-4.0"
    assert ansicht["generalized"] is False
    assert ansicht["area"]["type"] == "MultiPolygon"
    orte = {(p["place"]["lon"], p["place"]["lat"]) for p in ansicht["photos"]}
    assert (11.97005, 51.48005) in orte
    bilder = {p["id"]: p["image"] for p in ansicht["photos"]}
    assert bilder[str(bestand.fotos["F3"].id)] == "intern"
    assert {bilder[str(bestand.fotos[k].id)] for k in ("F1", "F2")} == {"wartet"}
    assert {t["canonical_name"] for t in ansicht["taxa"]} == {
        "Bellis perennis",
        "Trifolium pratense",
    }
    # Keine Dateinamen, keine EXIF-Angaben, keine Konten.
    text = antwort.text
    for verboten in ("wiese-10.jpg", "file_name", "camera", "exif", EMAIL, "storage_key"):
        assert verboten not in text
    for foto in ("F1", "F3"):
        bild = f"/public/{zugang}/photos/{bestand.fotos[foto].id}/image"
        await _anfrage(anlage, "GET", bild, 404)

    # Die Verwaltung nimmt das Gänseblümchen von Hand in die Liste auf.
    await _anfrage(anlage, "POST", "/admin/sensitive-taxa", 403, anlage.kopf, json={"name": "x"})
    eintrag = await _anfrage(
        anlage,
        "POST",
        "/admin/sensitive-taxa",
        201,
        verwaltung,
        json={"name": " bellis  PERENNIS ", "note": "Bestand  in der Region selten"},
    )
    assert (eintrag["canonical_name"], eintrag["origin"]) == ("Bellis perennis", "hand")
    assert eintrag["note"] == "Bestand in der Region selten"
    doppelt = await _anfrage(
        anlage, "POST", "/admin/sensitive-taxa", 409, verwaltung, json={"gbif_key": 3117424}
    )
    assert doppelt["error"]["code"] == "taxon_schon_sensibel"
    unbekannt = await _anfrage(
        anlage, "POST", "/admin/sensitive-taxa", 422, verwaltung, json={"name": "Nichtda art"}
    )
    assert unbekannt["error"]["fields"] == ["name"]
    zu_gross = await _anfrage(
        anlage, "POST", "/admin/sensitive-taxa", 422, verwaltung, json={"gbif_key": 2**63}
    )
    assert zu_gross["error"]["fields"] == ["gbif_key"]

    # Leseansicht und Export verallgemeinern nun alle Orte auf die Mitte der Rasterzelle.
    ansicht = await _anfrage(anlage, "GET", f"/public/{zugang}", 200)
    assert ansicht["generalized"] is True
    assert ansicht["grid_degrees"] == pytest.approx(0.1)
    assert ansicht["area"] is None
    assert {(p["place"]["lon"], p["place"]["lat"]) for p in ansicht["photos"]} == {(11.95, 51.45)}
    assert all(p["place"]["generalized"] for p in ansicht["photos"])
    assert all(p["place"]["uncertainty_m"] > 6_000 for p in ansicht["photos"])
    bellis = next(t for t in ansicht["taxa"] if t["canonical_name"] == "Bellis perennis")
    assert (bellis["sensitive"], bellis["confirmed"]) == (True, True)

    export = await _exportieren(
        anlage, f"/api/v1/surveys/{erhebung}/exports", format="csv", include_photos=False
    )
    assert "verallgemeinert_wegen_sensibler_taxa" in export["hints"]
    zeilen = list(csv.DictReader(io.StringIO(_zip(export["inhalt"]).read("fotos.csv").decode())))
    assert {(z["laenge"], z["breite"], z["verallgemeinert"]) for z in zeilen} == {
        ("11.95", "51.45", "True")
    }

    # Eine Liste aus einer Datei braucht Quelle und offene Lizenz.
    liste = b"gbif_key,name\n5358748,\n,Bellis perennis\n,Unbekannte art\n"
    eingelesen = await _anfrage(
        anlage,
        "POST",
        "/admin/sensitive-taxa/import",
        200,
        verwaltung,
        files={"file": ("liste.csv", liste, "text/csv")},
        data={"source": "Beispielliste der Region", "license": "CC-BY-4.0"},
    )
    assert eingelesen == {
        "added": ["Trifolium pratense"],
        "kept": ["Bellis perennis"],
        "unknown": ["Unbekannte art"],
    }
    for daten, feld in (
        ({"source": "Liste", "license": "CC-BY-NC-4.0"}, "license"),
        ({"source": "  ", "license": "CC0-1.0"}, "source"),
    ):
        abgelehnt = await _anfrage(
            anlage,
            "POST",
            "/admin/sensitive-taxa/import",
            422,
            verwaltung,
            files={"file": ("liste.csv", liste, "text/csv")},
            data=daten,
        )
        assert abgelehnt["error"]["fields"] == [feld]
    eintraege = await _anfrage(anlage, "GET", "/admin/sensitive-taxa", 200, verwaltung)
    assert [(e["canonical_name"], e["origin"]) for e in eintraege] == [
        ("Bellis perennis", "hand"),
        ("Trifolium pratense", "datei"),
    ]
    klee = eintraege[1]
    assert (klee["source"], klee["license"]) == ("Beispielliste der Region", "CC-BY-4.0")

    # Aus der Liste genommen, gelten die genauen Orte wieder.
    for e in eintraege:
        await _anfrage(anlage, "DELETE", f"/admin/sensitive-taxa/{e['id']}", 204, verwaltung)
    async with db_session.session_scope() as db:
        assert await db.scalar(select(SensitiveTaxon)) is None
        assert not any(t.sensitive for t in await db.scalars(select(Taxon)))
    ansicht = await _anfrage(anlage, "GET", f"/public/{zugang}", 200)
    assert ansicht["generalized"] is False

    # Widerrufen antwortet die Adresse mit 404, ebenso ein unbekannter oder zu kurzer Zugang.
    await _anfrage(anlage, "DELETE", f"/shares/{freigabe['id']}", 204, anlage.kopf)
    for falsch in (zugang, "x" * 32, "kurz"):
        await _anfrage(anlage, "GET", f"/public/{falsch}", 404)
    gelistet = await _anfrage(anlage, "GET", f"/surveys/{erhebung}/shares", 200, anlage.kopf)
    assert gelistet[0]["revoked_at"] is not None

    async with db_session.session_scope() as db:
        aktionen = set(await db.scalars(select(AuditEvent.action)))
    assert {
        "freigabe.anlegen",
        "freigabe.widerrufen",
        "sensibel.aufnehmen",
        "sensibel.einlesen",
        "sensibel.entfernen",
    } <= aktionen


def _streifen(zeichnen: ImageDraw.ImageDraw, flaeche: tuple[int, ...], toene: Any) -> None:
    """Senkrechte Streifen von 4 Pixeln Breite in zwei Tönen."""
    x0, y0, x1, y1 = flaeche
    for x in range(x0, x1, 4):
        zeichnen.rectangle((x, y0, min(x + 3, x1 - 1), y1 - 1), fill=toene[(x - x0) // 4 % 2])


def _testfoto(kennung: str = "") -> bytes:
    """Wiese mit einer Person, einem Kennzeichen und einer Vergleichsfläche, samt EXIF mit Ort.

    Eine Kennung ändert ein Pixel in der Ecke, damit mehrere Fotos keine Dubletten sind."""
    bild = Image.new("RGB", (960, 720), (70, 125, 55))
    zeichnen = ImageDraw.Draw(bild)
    for flaeche, toene in ((PERSON, MAGENTA), (KENNZEICHEN, CYAN), (VERGLEICH, GRUEN)):
        _streifen(zeichnen, flaeche, toene)
    if kennung:
        zeichnen.rectangle((0, 0, 7, 7), fill=(sum(kennung.encode()) % 256, 0, 0))
    exif = Image.open(BytesIO(jpeg_mit_exif())).getexif()
    puffer = BytesIO()
    bild.save(puffer, "JPEG", quality=95, exif=exif.tobytes())
    return puffer.getvalue()


def _kanten(bild: Image.Image, flaeche: tuple[int, int, int, int]) -> float:
    """Mittlerer Helligkeitssprung zwischen Nachbarpixeln im Inneren einer Fläche.

    Feine Streifen ergeben große Sprünge, eine verwischte Fläche fast keine. Der weiche Übergang
    zur Umgebung am Rand zählt kaum."""
    x0, y0, x1, y1 = flaeche
    innen = np.asarray(bild.crop((x0 + 8, y0 + 8, x1 - 8, y1 - 8)), dtype=np.float32)
    return float(np.abs(np.diff(innen, axis=1)).mean())


@pytest.mark.db
async def test_personen_und_kennzeichen_unkenntlich(anlage: Anlage, tmp_path: Path) -> None:
    erhebung = await _anfrage(
        anlage,
        "POST",
        f"/projects/{anlage.projekt_id}/surveys",
        201,
        anlage.kopf,
        json={"name": "Saum am Parkplatz", "method": "FREE", "area": GEBIET},
    )
    rohdaten = _testfoto()
    async with client_fuer(anlage.app) as client:
        hochgeladen = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/photos",
            files=[("files", ("saum.jpg", rohdaten))],
            data={"survey_id": erhebung["id"], "license": "CC-BY-4.0"},
            headers=anlage.kopf,
        )
    assert hochgeladen.status_code in (200, 201, 207), hochgeladen.text
    foto_id = hochgeladen.json()["results"][0]["photo_id"]
    freigabe = await _anfrage(anlage, "POST", f"/surveys/{erhebung['id']}/shares", 201, anlage.kopf)
    assert freigabe["privacy_jobs"] == 1
    zugang = _zugang(freigabe)
    bildpfad = f"/public/{zugang}/photos/{foto_id}/image"
    # Vor der Erkennung gibt es kein Bild.
    await _anfrage(anlage, "GET", bildpfad, 404)

    faehigkeiten = Capabilities(
        worker_id="sim-freigabe",
        queues=["GPU"],
        kinds=["detection"],
        device="cpu",
        code_version="t",
    )
    client = WorkerClient("https://test", TOKEN, faehigkeiten, transport=anlage.transport)
    simulator = Simulator("sim-freigabe", tmp_path, scenario="normal")
    assert await run(client, simulator.analyse, tmp_path, wait_seconds=0, idle_exit_seconds=0) == 1
    # Eine zweite Freigabe reiht für bereits geprüfte Fotos nichts neu ein.
    zweite = await _anfrage(anlage, "POST", f"/surveys/{erhebung['id']}/shares", 201, anlage.kopf)
    assert zweite["privacy_jobs"] == 0

    ansicht = await _anfrage(anlage, "GET", f"/public/{zugang}", 200)
    (foto,) = ansicht["photos"]
    assert (foto["image"], foto["license"]) == ("bereit", "CC-BY-4.0")
    async with client_fuer(anlage.app) as http:
        antwort = await http.get(f"/api/v1{bildpfad}")
    assert antwort.status_code == 200
    assert antwort.headers["content-type"] == "image/webp"
    for verraeterisch in (b"Kamerahersteller", b"Modell X", b"Exif", b"GPS"):
        assert verraeterisch not in antwort.content

    bild = Image.open(BytesIO(antwort.content))
    assert bild.format == "WEBP"
    assert bild.size == (960, 720)
    assert not bild.info.get("exif")
    assert not bild.info.get("xmp")
    assert not bild.info.get("icc_profile")
    assert len(bild.getexif()) == 0
    bild = bild.convert("RGB")
    original = Image.open(BytesIO(rohdaten)).convert("RGB")
    # Die Streifen von Person und Kennzeichen sind verwischt, die der Vergleichsfläche nicht.
    for flaeche in (PERSON, KENNZEICHEN):
        assert _kanten(original, flaeche) > 8
        assert _kanten(bild, flaeche) < 2
    assert _kanten(bild, VERGLEICH) > 6
    # Das Original bleibt unverändert und ist nur angemeldet erreichbar.
    async with client_fuer(anlage.app) as http:
        intern = await http.get(f"/api/v1/photos/{foto_id}/image/original", headers=anlage.kopf)
        anonym = await http.get(f"/api/v1/photos/{foto_id}/image/original")
    assert intern.status_code == 200
    assert _kanten(Image.open(BytesIO(intern.content)).convert("RGB"), PERSON) > 8
    assert anonym.status_code == 401


@pytest.mark.parametrize(
    "probeflaeche", [True, False], ids=["mit_probeflaeche", "ohne_probeflaeche"]
)
@pytest.mark.db
async def test_sensibles_clustertaxon_schuetzt_freigabe_und_export(
    anlage: Anlage, probeflaeche: bool
) -> None:
    bestand = await _bestand(anlage)
    async with db_session.session_scope() as db:
        sensibel = Taxon(
            scientific_name="Testorchis sensibilis Test.",
            canonical_name="Testorchis sensibilis",
            rank="SPECIES",
            kingdom="Plantae",
            family="Orchidaceae",
            genus="Testorchis",
            gbif_key=990000001,
            sensitive=True,
        )
        db.add(sensibel)
        await db.flush()
        taxon_id = sensibel.id
        if probeflaeche:
            ergebnis_id = await db.scalar(
                select(StructureResult.id).where(StructureResult.photo_id == bestand.fotos["F1"].id)
            )
        else:
            erhebung = await db.get(Survey, bestand.erhebung_id)
            assert erhebung is not None
            frei = _foto(
                anlage.projekt_id, erhebung, None, CaptureKind.TOPDOWN, (11.9655, 51.4755), 14
            )
            db.add(frei)
            await db.flush()
            struktur = StructureResult(
                photo_id=frei.id,
                encoder="dinov3-test",
                encoder_revision="r",
                code_version="test",
                quality="schnell",
                device="cpu",
                runtime_seconds=1.0,
            )
            db.add(struktur)
            await db.flush()
            db.add(
                StructureCluster(result_id=struktur.id, index=1, color="#aa66aa", area_fraction=0.2)
            )
            ergebnis_id = struktur.id
    assert ergebnis_id is not None
    freigabe = await _anfrage(
        anlage, "POST", f"/surveys/{bestand.erhebung_id}/shares", 201, anlage.kopf
    )
    zugang = _zugang(freigabe)
    vorher = await _anfrage(anlage, "GET", f"/public/{zugang}", 200)
    assert vorher["generalized"] is False
    assert vorher["area"] is not None

    # Fachleute ordnen einem Cluster das sensible Taxon zu, sonst nennt keine Bestimmung es.
    await _anfrage(
        anlage,
        "PUT",
        f"/structure/{ergebnis_id}/clusters/1",
        200,
        anlage.kopf,
        json={"taxon_id": taxon_id},
    )
    ansicht = await _anfrage(anlage, "GET", f"/public/{zugang}", 200)
    assert ansicht["generalized"] is True
    assert ansicht["area"] is None
    assert {(p["place"]["lon"], p["place"]["lat"]) for p in ansicht["photos"]} == {(11.95, 51.45)}
    assert all(p["place"]["generalized"] for p in ansicht["photos"])
    assert all(p["place"]["uncertainty_m"] > 6_000 for p in ansicht["photos"])

    pfad = f"/api/v1/surveys/{bestand.erhebung_id}/exports"
    geojson = await _exportieren(anlage, pfad, format="geojson", generalize=False)
    assert "verallgemeinert_wegen_sensibler_taxa" in geojson["hints"]
    archiv = _zip(geojson["inhalt"])
    fotos = json.loads(archiv.read("fotos.geojson"))["features"]
    assert {tuple(f["geometry"]["coordinates"]) for f in fotos} == {(11.95, 51.45)}
    assert all(f["properties"]["verallgemeinert"] for f in fotos)
    assert all(f["properties"]["unsicherheit_m"] > 6_000 for f in fotos)
    flaechen = json.loads(archiv.read("probeflaechen.geojson"))["features"]
    assert {f["geometry"]["type"] for f in flaechen} == {"Point"}
    dwca = _zip((await _exportieren(anlage, pfad, format="dwca", confirmed_only=True))["inhalt"])
    ereignisse = dwca.read("event.txt").decode()
    assert "POLYGON" not in ereignisse


async def _privatsphaere_auftraege(foto_id: str) -> int:
    async with db_session.session_scope() as db:
        anzahl = await db.scalar(
            select(func.count())
            .select_from(Job)
            .where(
                Job.photo_id == uuid.UUID(foto_id),
                Job.kind == "detection",
                Job.params["object_set"].astext == "privatsphaere",
            )
        )
    return int(anzahl or 0)


async def _hochladen(anlage: Anlage, erhebung_id: str, name: str, lizenz: str) -> str:
    async with client_fuer(anlage.app) as client:
        antwort = await client.post(
            f"/api/v1/projects/{anlage.projekt_id}/photos",
            files=[("files", (name, _testfoto(name)))],
            data={"survey_id": erhebung_id, "license": lizenz},
            headers=anlage.kopf,
        )
    assert antwort.status_code in (200, 201, 207), antwort.text
    return str(antwort.json()["results"][0]["photo_id"])


@pytest.mark.db
async def test_foto_nach_der_freigabe_erscheint_im_bestehenden_link(
    anlage: Anlage, tmp_path: Path
) -> None:
    erhebung = await _anfrage(
        anlage,
        "POST",
        f"/projects/{anlage.projekt_id}/surveys",
        201,
        anlage.kopf,
        json={"name": "Saum am Bahndamm", "method": "FREE", "area": GEBIET},
    )
    freigabe = await _anfrage(anlage, "POST", f"/surveys/{erhebung['id']}/shares", 201, anlage.kopf)
    assert freigabe["privacy_jobs"] == 0
    zugang = _zugang(freigabe)
    offen = await _hochladen(anlage, erhebung["id"], "offen.jpg", "CC0-1.0")
    intern = await _hochladen(anlage, erhebung["id"], "intern.jpg", "intern")
    assert await _privatsphaere_auftraege(offen) == 1
    assert await _privatsphaere_auftraege(intern) == 0
    ansicht = await _anfrage(anlage, "GET", f"/public/{zugang}", 200)
    assert {p["id"]: p["image"] for p in ansicht["photos"]} == {offen: "wartet", intern: "intern"}

    # Mit offener Lizenz wird das interne Foto freigabefähig.
    await _anfrage(
        anlage, "PATCH", f"/photos/{intern}", 200, anlage.kopf, json={"license": "CC-BY-4.0"}
    )
    assert await _privatsphaere_auftraege(intern) == 1
    faehigkeiten = Capabilities(
        worker_id="sim-nachtrag",
        queues=["GPU"],
        kinds=["detection"],
        device="cpu",
        code_version="t",
    )
    client = WorkerClient("https://test", TOKEN, faehigkeiten, transport=anlage.transport)
    simulator = Simulator("sim-nachtrag", tmp_path, scenario="normal")
    assert await run(client, simulator.analyse, tmp_path, wait_seconds=0, idle_exit_seconds=0) == 2
    ansicht = await _anfrage(anlage, "GET", f"/public/{zugang}", 200)
    assert {p["image"] for p in ansicht["photos"]} == {"bereit"}
    async with client_fuer(anlage.app) as http:
        for foto in (offen, intern):
            bild = await http.get(f"/api/v1/public/{zugang}/photos/{foto}/image")
            assert bild.status_code == 200
            assert bild.headers["content-type"] == "image/webp"
    # Zurück auf intern sperrt das Bild wieder, ohne neuen Auftrag.
    await _anfrage(
        anlage, "PATCH", f"/photos/{intern}", 200, anlage.kopf, json={"license": "intern"}
    )
    assert await _privatsphaere_auftraege(intern) == 1
    await _anfrage(anlage, "GET", f"/public/{zugang}/photos/{intern}/image", 404)


@pytest.mark.db
async def test_gleichzeitige_freigaben_teilen_den_auftrag(
    anlage: Anlage, monkeypatch: pytest.MonkeyPatch
) -> None:
    erhebung = await _anfrage(
        anlage,
        "POST",
        f"/projects/{anlage.projekt_id}/surveys",
        201,
        anlage.kopf,
        json={"name": "Saum am Feldweg", "method": "FREE", "area": GEBIET},
    )
    foto = await _hochladen(anlage, erhebung["id"], "feldweg.jpg", "CC0-1.0")
    assert await _privatsphaere_auftraege(foto) == 0
    # Jede Freigabe hält nach dem Einreihen kurz inne, bevor sie ihre Transaktion abschließt.
    # So überschneiden sich die drei Anfragen sicher.
    vermerken = audit.record

    async def langsam(*args: Any, **kwargs: Any) -> Any:
        await asyncio.sleep(0.3)
        return await vermerken(*args, **kwargs)

    monkeypatch.setattr(audit, "record", langsam)
    pfad = f"/surveys/{erhebung['id']}/shares"
    freigaben = await asyncio.gather(
        *(_anfrage(anlage, "POST", pfad, 201, anlage.kopf) for _ in range(3))
    )
    assert sorted(f["privacy_jobs"] for f in freigaben) == [0, 0, 1]
    assert await _privatsphaere_auftraege(foto) == 1


@pytest.mark.db
async def test_pruefung_alter_protokolle_nennt_freigaben_ohne_zugang(
    anlage: Anlage, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    gueltig, widerrufen, unbekannt = (secrets.token_urlsafe(24) for _ in range(3))
    async with db_session.session_scope() as db:
        erhebung = Survey(
            project_id=anlage.projekt_id,
            name="Saum am Graben",
            method=SurveyMethod.QUADRAT,
            sampling_design=SamplingDesign.SYSTEMATIC,
        )
        db.add(erhebung)
        await db.flush()
        offen = SurveyShare(survey_id=erhebung.id, token_hash=hash_token(gueltig))
        zu = SurveyShare(
            survey_id=erhebung.id, token_hash=hash_token(widerrufen), revoked_at=datetime.now(UTC)
        )
        db.add_all([offen, zu])
        await db.flush()
        kennungen = (str(offen.id), str(zu.id))
    zeit = "127.0.0.1 - - [01/Dec/2026:10:00:00 +0000]"
    protokoll = "\n".join(
        [
            f'{zeit} "GET /oeffentlich/{gueltig} HTTP/2.0" 200',
            f'{zeit} "GET /api/v1/public/{gueltig} HTTP/2.0" 200',
            f'{zeit} "GET /api/v1/public/{widerrufen}/photos/1/image HTTP/2.0" 410',
            f'{{"path": "/oeffentlich/{unbekannt}", "status": 404}}',
            f'{zeit} "GET /health/live HTTP/1.1" 200',
        ]
    )
    werte = {
        "APP_URL": "http://localhost:8000",
        "DATABASE_URL": database_url,
        "SESSION_SECRET": "s" * 40,
        "DATA_DIR": str(anlage.settings.data_dir),
        "LLM_BASE_URL": "http://127.0.0.1:9/v1",
        "LLM_MODEL": "simulator",
        "LLM_CONTEXT_TOKENS": "8192",
    }
    for name, wert in werte.items():
        monkeypatch.setenv(name, wert)
    override_settings(None)
    try:
        ergebnis = await asyncio.to_thread(
            CliRunner().invoke,
            kommandozeile,
            ["freigaben", "im-protokoll"],
            input=protokoll.encode() + b"\n\xff kaputte Zeile\n",
        )
    finally:
        override_settings(None)
    assert ergebnis.exit_code == 0, ergebnis.output
    zeilen = ergebnis.output.splitlines()
    assert any(kennungen[0] in z and "gültig" in z and "Saum am Graben" in z for z in zeilen)
    assert any(kennungen[1] in z and "widerrufen" in z for z in zeilen)
    assert zeilen[-1] == (
        "3 Zugänge im Text, 2 davon gehören zu Freigaben dieser Instanz, 1 davon sind gültig."
    )
    for zugang in (gueltig, widerrufen, unbekannt):
        assert zugang not in ergebnis.output

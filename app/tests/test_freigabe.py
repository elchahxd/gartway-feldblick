"""Sensible Taxa, öffentliche Freigabe einer Erhebung und unkenntlich gemachte Fotos.

Die Liste sensibler Taxa wird von Hand und aus Dateien gepflegt. Ein Taxon der Liste
verallgemeinert die Orte in der öffentlichen Leseansicht und im Export. Fotos der Leseansicht
kommen ohne Metadaten, Personen und Kennzeichen sind unkenntlich. Die Erkennung übernimmt hier
der Analyse-Simulator, der Flächen in den Markierungsfarben als Personen und Kennzeichen meldet.
"""

from __future__ import annotations

import csv
import io
import json
import uuid
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from PIL import Image, ImageDraw
from sqlalchemy import select

from analyse_simulator.worker import Simulator
from feldblick.config import hash_token
from feldblick.db import session as db_session
from feldblick.db.models import AuditEvent, Role, SensitiveTaxon, SurveyShare, Taxon
from feldblick.taxa import sensitive
from feldblick_protokoll import Capabilities
from feldblick_protokoll.client import WorkerClient
from feldblick_protokoll.loop import run

from .bilder import jpeg_mit_exif
from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung
from .test_erhebungen import GEBIET
from .test_export import EMAIL, _bestand, _exportieren, _zip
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


def _testfoto() -> bytes:
    """Wiese mit einer Person, einem Kennzeichen und einer Vergleichsfläche, samt EXIF mit Ort."""
    bild = Image.new("RGB", (960, 720), (70, 125, 55))
    zeichnen = ImageDraw.Draw(bild)
    for flaeche, toene in ((PERSON, MAGENTA), (KENNZEICHEN, CYAN), (VERGLEICH, GRUEN)):
        _streifen(zeichnen, flaeche, toene)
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

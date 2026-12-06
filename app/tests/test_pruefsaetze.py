"""Prüfsätze: Manifestschema, Lizenzfilter, Aufteilung, Dubletten und gebaute Sätze."""

from __future__ import annotations

import io
import json
import random
import zipfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image, ImageDraw, ImageFilter
from pydantic import ValidationError
from sqlalchemy import func, select

from feldblick.db import session as db_session
from feldblick.db.models import Dataset, DatasetItem, Split
from feldblick.photos.derivatives import perceptual_hash
from feldblick.validation import build, datasheets, licenses, manifest, split
from feldblick.validation.fetch import RemoteZip
from feldblick.validation.sets import evidence, plants

REPO = Path(__file__).resolve().parents[2]
MANIFESTE = sorted((REPO / "daten" / "pruefsaetze").glob("*/manifest.json"))


def _eintrag(**abweichungen: Any) -> dict[str, Any]:
    werte: dict[str, Any] = {
        "id": "gbif-1",
        "source": "gbif",
        "external_id": "1",
        "media_url": "https://example.org/1.jpg",
        "file": "bilder/1.jpg",
        "sha256": "a" * 64,
        "license": "CC-BY-4.0",
        "creator": "Erika Beispiel",
        "labels": {"taxon_key": 1},
        "split": "pruefung",
    }
    return werte | abweichungen


def _manifest(eintraege: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "slug": "beispiel",
        "name": "Beispiel",
        "kind": "SPECIES",
        "built_at": datetime(2026, 12, 1, tzinfo=UTC).isoformat(),
        "code_version": "0.1.0",
        "seed": 1,
        "selection": {},
        "sources": [
            {
                "name": "Quelle",
                "url": "https://example.org",
                "license": "CC-BY-4.0",
                "citation": "Quelle 2026",
            }
        ],
        "counts": {},
        "entries": eintraege,
    }


# --- Manifestschema --------------------------------------------------------------------


def test_manifest_gueltig_und_ungueltig() -> None:
    gebaut = manifest.Manifest.model_validate(_manifest([_eintrag()]))
    assert gebaut.licenses() == {"CC-BY-4.0": 1}
    assert gebaut.splits() == {"kalibrierung": 0, "pruefung": 1}
    falsch = [
        _eintrag(file="../geheim.jpg"),
        _eintrag(file="/etc/passwd"),
        _eintrag(sha256=None),
        _eintrag(license="CC-BY-NC-4.0"),
        _eintrag(license="cc by 4.0"),
        _eintrag(split="training"),
        _eintrag(unbekannt=1),
    ]
    for eintrag in falsch:
        with pytest.raises(ValidationError):
            manifest.Manifest.model_validate(_manifest([eintrag]))
    with pytest.raises(ValidationError, match="eindeutig"):
        manifest.Manifest.model_validate(_manifest([_eintrag(), _eintrag()]))
    ohne_datei = _eintrag(file=None, sha256=None, license="erzeugt", media_url=None)
    assert manifest.Manifest.model_validate(_manifest([ohne_datei])).entries[0].file is None


def test_json_schema_ist_aktuell() -> None:
    datei = REPO / "config" / manifest.SCHEMA_NAME
    assert json.loads(datei.read_text(encoding="utf-8")) == json.loads(manifest.json_schema())


# --- Lizenzen ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("angabe", "kennung"),
    [
        ("http://creativecommons.org/licenses/by/4.0/legalcode", "CC-BY-4.0"),
        ("https://creativecommons.org/licenses/by-sa/3.0/", "CC-BY-SA-3.0"),
        ("http://creativecommons.org/publicdomain/zero/1.0/", "CC0-1.0"),
        ("http://creativecommons.org/publicdomain/mark/1.0/", "PD"),
        ("CC_BY_4_0", "CC-BY-4.0"),
        ("CC0_1_0", "CC0-1.0"),
        ("CC BY-SA 4.0", "CC-BY-SA-4.0"),
        ("CC BY 2.0", "CC-BY-2.0"),
        ("cc-by-nc-4.0", "CC-BY-NC-4.0"),
        ("CC BY-NC-ND 3.0", "CC-BY-NC-ND-3.0"),
        ("Public domain", "PD"),
        ("Alle Rechte vorbehalten", None),
        ("", None),
    ],
)
def test_lizenzen_vereinheitlichen(angabe: str, kennung: str | None) -> None:
    assert licenses.normalize(angabe) == kennung


@pytest.mark.parametrize(
    "angabe",
    [
        "http://creativecommons.org/licenses/by-nc/4.0/",
        "http://creativecommons.org/licenses/by-nd/4.0/",
        "http://creativecommons.org/licenses/by-nc-sa/4.0/",
        "CC_BY_NC_4_0",
        "CC BY-NC-ND 2.0",
        "unbekannt",
        None,
    ],
)
def test_nc_und_nd_werden_abgewiesen(angabe: str | None) -> None:
    assert licenses.acceptable(angabe) is None
    assert licenses.acceptable(angabe, licenses.OPEN_SET_1) is None


def test_satz_eins_nur_cc0_und_cc_by_4() -> None:
    assert licenses.acceptable("CC BY-SA 4.0") == "CC-BY-SA-4.0"
    assert licenses.acceptable("CC BY-SA 4.0", licenses.OPEN_SET_1) is None
    assert licenses.acceptable("CC_BY_4_0", licenses.OPEN_SET_1) == "CC-BY-4.0"


def _nachweis(key: int, person: str, foto_lizenz: str, lizenz: str = "CC_BY_4_0") -> dict[str, Any]:
    return {
        "key": key,
        "speciesKey": 7,
        "license": lizenz,
        "recordedBy": person,
        "media": [
            {"type": "Sound", "identifier": "https://example.org/ton.mp3", "license": "CC0"},
            {
                "type": "StillImage",
                "identifier": f"https://example.org/{key}.jpg",
                "license": foto_lizenz,
            },
        ],
    }


def test_auswahl_satz_eins() -> None:
    by = "http://creativecommons.org/licenses/by/4.0/"
    nachweise = [_nachweis(k, "Anna", by) for k in range(10, 15)]
    nachweise += [_nachweis(20, "Ben", "http://creativecommons.org/licenses/by-nc/4.0/")]
    nachweise += [_nachweis(21, "Ben", by, lizenz="CC_BY_NC_4_0")]
    nachweise += [_nachweis(k, f"Person {k}", by) for k in range(30, 60)]
    zaehler: dict[str, Counter[str]] = {"abgewiesen": Counter()}
    gewaehlt = plants.select(list(reversed(nachweise)), zaehler)
    assert len(gewaehlt) == plants.PER_SPECIES
    assert [g["record"]["key"] for g in gewaehlt][:3] == [10, 11, 12]
    assert Counter(g["person"] for g in gewaehlt)["Anna"] == plants.PER_PERSON
    assert zaehler["abgewiesen"]["person_voll"] == 2
    assert zaehler["abgewiesen"]["lizenz_foto"] == 1
    assert zaehler["abgewiesen"]["lizenz_nachweis"] == 1
    assert all(g["medium"]["type"] == "StillImage" for g in gewaehlt)
    assert plants.media_url(
        "https://inaturalist-open-data.s3.amazonaws.com/photos/1/original.jpg"
    ) == ("https://inaturalist-open-data.s3.amazonaws.com/photos/1/medium.jpg")


# --- Aufteilung --------------------------------------------------------------------------


def _bestand() -> list[tuple[str, str]]:
    return [(f"e{i:03d}", f"art{i % 7}") for i in range(140)]


def test_aufteilung_wiederholbar_und_geschichtet() -> None:
    eintraege = _bestand()
    erste = split.stratified(eintraege, seed=42)
    gemischt = eintraege[:]
    random.Random(3).shuffle(gemischt)
    assert split.stratified(gemischt, seed=42) == erste
    je_art = Counter(label for (key, label) in eintraege if erste[key] == split.CALIBRATION)
    assert set(je_art.values()) == {8}  # 40 Prozent von 20 je Art
    assert split.stratified(eintraege, seed=43) != erste
    # Eine weitere Art ändert die Aufteilung der anderen nicht.
    mehr = split.stratified([*eintraege, ("x1", "neu"), ("x2", "neu")], seed=42)
    assert {k: v for k, v in mehr.items() if not k.startswith("x")} == erste


def test_aufteilung_grenzen() -> None:
    assert split.stratified([("a", "k")], seed=1) == {"a": split.TEST}
    with pytest.raises(ValueError, match="Anteil"):
        split.stratified([("a", "k")], seed=1, fraction=1.5)


# --- Dubletten ---------------------------------------------------------------------------


def _bild(seed: int) -> Image.Image:
    rng = random.Random(seed)
    bild = Image.new("RGB", (256, 192), (rng.randint(0, 255), 120, 80))
    stift = ImageDraw.Draw(bild)
    for _ in range(25):
        x, y = rng.randint(0, 230), rng.randint(0, 170)
        farbe = (rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255))
        stift.ellipse((x, y, x + rng.randint(8, 40), y + rng.randint(8, 40)), fill=farbe)
    return bild


def _jpeg(bild: Image.Image, qualitaet: int) -> Image.Image:
    puffer = io.BytesIO()
    bild.save(puffer, "JPEG", quality=qualitaet)
    return Image.open(io.BytesIO(puffer.getvalue()))


def test_dubletten_ueber_wahrnehmungs_hash() -> None:
    original = _bild(1)
    hashes = {
        "a": perceptual_hash(original),
        "b": perceptual_hash(_jpeg(original.resize((128, 96)), 60)),
        "c": perceptual_hash(original.filter(ImageFilter.GaussianBlur(1))),
        "d": perceptual_hash(_bild(2)),
        "e": perceptual_hash(_bild(3)),
    }
    gruppen = split.duplicate_groups(hashes)
    assert gruppen == {"a": "a", "b": "a", "c": "a"}
    assert split.keep_first(gruppen) == {"b", "c"}
    assert split.duplicate_groups({"x": "0" * 16, "y": "f" * 16}) == {}


# --- Lesen über Range-Anfragen -------------------------------------------------------------


def test_eintrag_aus_entferntem_zip() -> None:
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as archiv:
        archiv.writestr("evaluation/RGB/A_1.tif", b"bild" * 1000)
        archiv.writestr("evaluation/LiDAR/A_1.laz", bytes(range(256)) * 20_000)
    daten = puffer.getvalue()
    bereiche: list[str] = []

    def antwort(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(200, headers={"content-length": str(len(daten))})
        bereich = request.headers["range"]
        bereiche.append(bereich)
        start, ende = (int(x) for x in bereich.removeprefix("bytes=").split("-"))
        return httpx.Response(206, content=daten[start : ende + 1])

    with httpx.Client(transport=httpx.MockTransport(antwort)) as http:
        entfernt = RemoteZip("https://example.org/evaluation.zip", http)
        archiv = zipfile.ZipFile(entfernt)
        assert archiv.read("evaluation/RGB/A_1.tif") == b"bild" * 1000
    assert bereiche
    assert all(b.startswith("bytes=") for b in bereiche)


# --- Belegpakete -------------------------------------------------------------------------


def test_holen_laedt_genau_nach_manifest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio
    import hashlib

    from feldblick.validation import fetch, holen

    def summe(daten: bytes) -> str:
        return hashlib.sha256(daten).hexdigest()

    einzeln = b"bild aus der Quelle"
    im_archiv = b"kachel im archiv"
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as archiv:
        archiv.writestr("evaluation/RGB/kachel_7.tif", im_archiv)
        archiv.writestr("__MACOSX/evaluation/RGB/._kachel_7.tif", b"x")
    vorhanden = tmp_path / "daten" / "beispiel" / "bilder" / "da.jpg"
    vorhanden.parent.mkdir(parents=True)
    vorhanden.write_bytes(b"schon da")
    zip_url = "https://example.org/files/evaluation.zip/content"
    eintraege = [
        _eintrag(id="a", file="bilder/a.jpg", sha256=summe(einzeln)),
        _eintrag(
            id="b",
            external_id="kachel_7",
            media_url=zip_url,
            file="bilder/kachel_7.tif",
            sha256=summe(im_archiv),
        ),
        _eintrag(id="c", file="bilder/c.jpg", sha256="b" * 64),
        _eintrag(id="d", file="bilder/da.jpg", sha256=summe(b"schon da")),
        _eintrag(id="e", external_id="fehlt", media_url=zip_url, file="bilder/fehlt.tif"),
    ]
    pfad = tmp_path / "manifest.json"
    pfad.write_text(json.dumps(_manifest(eintraege)), encoding="utf-8")

    def antwort(anfrage: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=einzeln)

    monkeypatch.setattr(
        fetch, "client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(antwort))
    )
    monkeypatch.setattr(fetch, "RemoteZip", lambda url, http: io.BytesIO(puffer.getvalue()))
    ergebnis = asyncio.run(holen.holen(pfad, tmp_path / "daten", log=lambda _: None))
    assert (ergebnis.vorhanden, ergebnis.geladen) == (1, 2)
    assert sorted(ergebnis.fehlend) == ["c", "e"], "falsche Prüfsumme und fehlender Eintrag"
    ordner = tmp_path / "daten" / "beispiel" / "bilder"
    assert (ordner / "kachel_7.tif").read_bytes() == im_archiv
    assert not (ordner / "c.jpg").exists()
    assert not list(ordner.glob("*.teil"))


def test_belegpakete_haben_erwartete_und_verbotene_aussagen() -> None:
    builder = evidence.Builder(plants.species_list(REPO)[:60], 7)
    faelle = [evidence.make_case(builder, fall, 1) for fall in evidence.CASES]
    for fall in faelle:
        assert fall["verboten"]
        if fall["fester_hinweis"]:
            assert fall["belege"] < 2
        else:
            assert fall["erwartet"]
            assert fall["belege"] >= 2
    injektion = next(f for f in faelle if f["fall"] == "injektion")
    assert any(e["art"] == "projekttext" for e in injektion["paket"]["eintraege"])


# --- Gebaute Sätze -----------------------------------------------------------------------


def test_gebaute_saetze_und_datenblaetter() -> None:
    assert MANIFESTE, "Kein Prüfsatz gebaut"
    for pfad in MANIFESTE:
        gebaut = manifest.read(pfad)
        assert gebaut.slug == pfad.parent.name
        assert gebaut.counts["eintraege"] == len(gebaut.entries)
        blatt = REPO / "docs" / "validierung" / "pruefsaetze" / f"{gebaut.slug}.md"
        assert blatt.read_text(encoding="utf-8") == datasheets.render(gebaut)
        ids = [e.id for e in gebaut.entries]
        assert ids == sorted(ids)


@pytest.mark.db
async def test_manifest_in_die_datenbank(db: None) -> None:
    pfad = REPO / "daten" / "pruefsaetze" / "belegpakete" / "manifest.json"
    async with db_session.session_scope() as sitzung:
        satz = await build.load(sitzung, pfad)
        erneut = await build.load(sitzung, pfad)
        assert erneut.id == satz.id
        anzahl = await sitzung.scalar(select(func.count()).where(DatasetItem.dataset_id == satz.id))
        pruefung = await sitzung.scalar(
            select(func.count()).where(
                DatasetItem.dataset_id == satz.id, DatasetItem.split == Split.TEST
            )
        )
        gespeichert = await sitzung.get(Dataset, satz.id)
    gebaut = manifest.read(pfad)
    assert anzahl == len(gebaut.entries) == satz.item_count
    assert pruefung == gebaut.splits()["pruefung"]
    assert gespeichert is not None
    assert gespeichert.manifest_sha256 == manifest.sha256(pfad)

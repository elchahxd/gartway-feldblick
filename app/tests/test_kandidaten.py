"""Kandidatenliste aus GBIF gegen aufgezeichnete Antworten und Übernahme in die Datenbank."""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select

from feldblick.db import session as db_session
from feldblick.db.models import CandidateList, CandidateListTaxon, Taxon
from feldblick.external import USER_AGENT
from feldblick.taxa import candidates, gbif
from feldblick.taxa.gbif import GbifClient, pick_name

DATEN = Path(__file__).parent / "daten"
GBIF = DATEN / "gbif"
KLEIN = DATEN / "kandidaten" / "klein"


def _json(name: str) -> object:
    return json.loads((GBIF / name).read_text(encoding="utf-8"))


def _transport(anfragen: list[httpx.Request]) -> httpx.MockTransport:
    def antwort(request: httpx.Request) -> httpx.Response:
        anfragen.append(request)
        pfad = request.url.path
        if pfad == "/v1/occurrence/search":
            return httpx.Response(200, json=_json("facette.json"))
        if pfad == "/v1/species/5376075":
            return httpx.Response(200, json=_json("art-5376075.json"))
        if pfad == "/v1/species/5376075/vernacularNames":
            return httpx.Response(200, json=_json("volksnamen-5376075.json"))
        key = int(pfad.split("/")[3])
        if pfad.endswith("/vernacularNames"):
            return httpx.Response(200, json={"results": []})
        return httpx.Response(
            200,
            json={
                "key": key,
                "scientificName": f"Art {key}",
                "canonicalName": f"Art {key}",
                "rank": "SPECIES",
                "kingdom": "Plantae",
                "genus": "Gattung",
            },
        )

    return httpx.MockTransport(antwort)


async def test_facette_namen_und_wiederholung() -> None:
    anfragen: list[httpx.Request] = []
    versuche = {"n": 0}

    def drosseln(request: httpx.Request) -> httpx.Response:
        versuche["n"] += 1
        if versuche["n"] == 1:
            return httpx.Response(429)
        return _transport(anfragen).handle_request(request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(drosseln)) as http:
        client = GbifClient(http)
        import feldblick.taxa.gbif as gbif

        alt = gbif.asyncio.sleep

        async def ohne_pause(_s: float) -> None:
            return None

        gbif.asyncio.sleep = ohne_pause  # type: ignore[assignment]
        try:
            arten = await client.top_species(candidates.default_query(2026), 3)
        finally:
            gbif.asyncio.sleep = alt  # type: ignore[assignment]
    assert [a.key for a in arten] == [5376075, 7960979, 2926557]
    assert arten[0].count == 118713
    parameter = dict(anfragen[0].url.params)
    assert parameter["country"] == "DE"
    assert parameter["taxon_key"] == "7707728"
    assert parameter["year"] == "2000,2026"
    assert parameter["facet"] == "speciesKey"
    assert anfragen[0].headers["user-agent"] == USER_AGENT
    namen = _json("volksnamen-5376075.json")["results"]  # type: ignore[index]
    assert pick_name(namen, "deu")[0] == "Knoblauchhederich"
    assert pick_name(namen, "eng")[0] == "Garlic Mustard"
    assert pick_name(namen, "ita") == (None, None)


def test_volksname_mit_umlauten_gewinnt_gegen_die_umschrift() -> None:
    namen = [
        {"language": "deu", "vernacularName": "Gebraeuchlicher Loewenzahn", "source": "A"},
        {"language": "deu", "vernacularName": "Gebraeuchlicher Loewenzahn", "source": "B"},
        {"language": "deu", "vernacularName": "Gewöhnlicher Löwenzahn", "source": "C"},
        {"language": "deu", "vernacularName": "Gebräuchlicher Löwenzahn", "source": "D"},
    ]
    assert pick_name(namen, "deu") == ("Gebräuchlicher Löwenzahn", "D")
    weiss = [
        {"language": "deu", "vernacularName": "Weisse Taubnessel", "preferred": True},
        {"language": "deu", "vernacularName": "Weiße Taubnessel", "source": "E"},
    ]
    assert pick_name(weiss, "deu") == ("Weiße Taubnessel", "E")
    klein = [
        {"language": "deu", "vernacularName": "Gemeiner Beifuss", "preferred": True},
        {"language": "deu", "vernacularName": "gemeiner Beifuß", "source": "F"},
    ]
    assert pick_name(klein, "deu") == ("Gemeiner Beifuß", "F")
    alt = [
        {"language": "deu", "vernacularName": "Acker-Vergissmeinnicht", "preferred": True},
        {"language": "deu", "vernacularName": "Acker-Vergißmeinnicht"},
        {"language": "deu", "vernacularName": "Walnuß"},
        {"language": "deu", "vernacularName": "Roßschweif"},
    ]
    assert pick_name(alt, "deu")[0] == "Acker-Vergissmeinnicht"
    einzeln = [{"language": "deu", "vernacularName": "Einjaehrige Sonnenblume"}]
    assert pick_name(einzeln, "deu")[0] == "Einjährige Sonnenblume"
    for name in ("Kriechende Quecke", "Feuerrotes Blutströpfchen", "Carmichael-Eisenhut"):
        assert gbif.restore_umlauts(name) == name
    assert gbif.restore_umlauts("Uebelriechende Schwertlilie") == "Übelriechende Schwertlilie"
    assert pick_name(alt[2:3], "deu")[0] == "Walnuß"
    assert not gbif._OLD_SPELLING.search("Großer Wiesenknopf Weißdorn Geißfuß Hahnenfuß Strauß")
    assert all(gbif._OLD_SPELLING.search(w) for w in ("Walnuß", "Roßschweif", "Kompaß", "Fluß"))
    schweiz = [{"language": "deu", "vernacularName": "Weisse Zaunrübe", "preferred": True}]
    assert pick_name(schweiz, "deu")[0] == "Weiße Zaunrübe"
    for alt_name, neu in (
        ("Stinkender Gänsefuss", "Stinkender Gänsefuß"),
        ("Grosses Flohkraut", "Großes Flohkraut"),
        ("Edelweiss", "Edelweiß"),
        ("Haselnuss", "Haselnuss"),
        ("Russischer Beinwell", "Russischer Beinwell"),
    ):
        assert gbif.eszett(alt_name) == neu
    # Ohne Variante mit Umlauten setzt die Regel die Umlaute selbst.
    assert pick_name(namen[:2], "deu")[0] == "Gebräuchlicher Löwenzahn"


async def test_liste_bauen_mit_manifest(tmp_path: Path) -> None:
    anfragen: list[httpx.Request] = []
    async with httpx.AsyncClient(transport=_transport(anfragen)) as http:
        manifest = await candidates.build(
            tmp_path, size=3, slug="probe", http=http, now=datetime(2026, 12, 1, tzinfo=UTC)
        )
    ordner = tmp_path / "probe"
    gelesen, taxa = candidates.read(ordner)
    assert gelesen == manifest
    assert manifest["size"] == 3
    assert manifest["query"]["params"]["year"] == "2000,2026"
    assert manifest["retrieved_at"] == "2026-12-01T00:00:00+00:00"
    erste = taxa[0]
    assert erste["canonical_name"] == "Alliaria petiolata"
    assert (erste["family"], erste["genus"]) == ("Brassicaceae", "Alliaria")
    assert (erste["name_de"], erste["name_en"]) == ("Knoblauchhederich", "Garlic Mustard")
    assert erste["name_sources"]["de"]
    assert erste["occurrences"] == 118713
    (ordner / "liste.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="Prüfsumme"):
        candidates.read(ordner)


@pytest.mark.db
async def test_liste_laden_und_fuer_den_worker_ablegen(db: None, tmp_path: Path) -> None:
    ordner = tmp_path / "klein"
    shutil.copytree(KLEIN, ordner)
    async with db_session.session_scope() as session:
        liste = await candidates.load(session, ordner, tmp_path / "daten")
        assert liste.slug == "klein"
        assert liste.size == 30
    async with db_session.session_scope() as session:
        await candidates.load(session, ordner, tmp_path / "daten")
    async with db_session.session_scope() as session:
        assert await session.scalar(select(func.count()).select_from(Taxon)) == 30
        assert await session.scalar(select(func.count()).select_from(CandidateList)) == 1
        positionen = (
            await session.scalars(
                select(CandidateListTaxon.position).order_by(CandidateListTaxon.position)
            )
        ).all()
        assert list(positionen) == list(range(30))
        hahnenfuss = await session.scalar(
            select(Taxon).where(Taxon.canonical_name == "Ranunculus acris")
        )
        assert hahnenfuss is not None
        assert hahnenfuss.genus == "Ranunculus"
        assert hahnenfuss.name_de
    export = json.loads((tmp_path / "daten" / "kandidaten" / "klein.json").read_text("utf-8"))
    assert export["id"] == "klein"
    assert len(export["taxa"]) == 30
    assert set(export["taxa"][0]) >= {"taxon_key", "canonical_name", "genus", "family", "kingdom"}
    assert "name_de" not in export["taxa"][0]


@pytest.mark.db
async def test_doppelte_schluessel_aus_der_facette(db: None, tmp_path: Path) -> None:
    # Die Facettenseiten von GBIF überschneiden sich an der Seitengrenze, wenn Arten
    # gleich häufig sind. Die mitgelieferte Liste enthielt deshalb zwei Schlüssel doppelt.
    ordner = tmp_path / "klein"
    shutil.copytree(KLEIN, ordner)
    datei = ordner / "liste.json"
    daten = json.loads(datei.read_text(encoding="utf-8"))
    daten["taxa"].insert(5, daten["taxa"][3])
    datei.write_text(json.dumps(daten), encoding="utf-8")
    manifest = json.loads((ordner / "manifest.json").read_text(encoding="utf-8"))
    manifest["list_sha256"] = hashlib.sha256(datei.read_bytes()).hexdigest()
    (ordner / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    async with db_session.session_scope() as session:
        liste = await candidates.load(session, ordner, tmp_path / "daten")
        assert liste.size == 30
    export = json.loads((tmp_path / "daten" / "kandidaten" / "klein.json").read_text("utf-8"))
    assert len(export["taxa"]) == 30

    class Zahl:
        def __init__(self, key: int) -> None:
            self.key = key

    assert [z.key for z in candidates.unique_counts([Zahl(1), Zahl(2), Zahl(1)])] == [1, 2]


def test_mitgelieferte_liste_ist_unversehrt() -> None:
    manifest, taxa = candidates.read(
        Path(__file__).resolve().parents[2] / "daten" / "kandidaten" / "gefaesspflanzen-de"
    )
    assert manifest["size"] == len(taxa) == 3942
    assert manifest["requested_size"] == 4000
    assert len({t["canonical_name"] for t in taxa}) == len(taxa)
    assert manifest["query"]["params"]["taxon_key"] == candidates.TRACHEOPHYTA
    zahlen = [t["occurrences"] for t in taxa]
    assert zahlen == sorted(zahlen, reverse=True)


def test_gleichnamige_arten_werden_ein_eintrag() -> None:
    def art(key: int, name: str, zahl: int, name_de: str | None = None) -> dict[str, object]:
        return {
            "taxon_key": key,
            "canonical_name": name,
            "occurrences": zahl,
            "name_de": name_de,
            "name_en": None,
            "name_sources": {"de": "Quelle" if name_de else None, "en": None},
        }

    liste = candidates.merge_same_names(
        [
            art(1, "Taraxacum officinale", 900),
            art(2, "Achillea millefolium", 500, "Gewöhnliche Schafgarbe"),
            art(3, "Taraxacum officinale", 400, "Gewöhnlicher Löwenzahn"),
            art(4, "Taraxacum officinale", 10),
        ]
    )
    assert [t["taxon_key"] for t in liste] == [1, 2]
    loewenzahn = liste[0]
    assert loewenzahn["occurrences"] == 1310
    assert loewenzahn["merged_keys"] == [3, 4]
    assert loewenzahn["name_de"] == "Gewöhnlicher Löwenzahn"
    assert loewenzahn["name_sources"] == {"de": "Quelle", "en": None}
    assert "merged_keys" not in liste[1]

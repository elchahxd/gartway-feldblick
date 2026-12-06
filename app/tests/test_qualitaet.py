"""Qualitätsbereich: Prüfsätze, Läufe, Fehlerbeispiele, Reifegrad und Dokumente über die API."""

from __future__ import annotations

import io
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from PIL import Image
from sqlalchemy import select

from feldblick.db import session as db_session
from feldblick.db.models import (
    AuditEvent,
    Dataset,
    DatasetItem,
    Role,
    RunStatus,
    Split,
    ValidationRun,
    Worker,
)
from feldblick.server.routes import quality
from feldblick.validation import beispiele, maturity, report

from .hilfen import baue_app, einstellungen, konto, sitzung

KANDIDATEN = Path(__file__).parent / "daten" / "kandidaten" / "klein" / "liste.json"
REPO = Path(__file__).resolve().parents[2]


@dataclass
class Qualitaet:
    transport: httpx.AsyncBaseTransport
    mitarbeit: dict[str, str]
    verwaltung: dict[str, str]
    arten: uuid.UUID
    aufnahmen: uuid.UUID

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=self.transport, base_url="https://test")


@pytest.fixture
async def qualitaet(db: None, tmp_path: Path) -> Qualitaet:
    settings = einstellungen(
        DATA_DIR=str(tmp_path / "daten"), PRUEFSAETZE_DIR=str(tmp_path / "pruefsaetze")
    )
    app = baue_app(settings)
    async with db_session.session_scope() as session:
        geladen = await beispiele.load(
            session, settings.datasets_root, tmp_path / "manifeste", KANDIDATEN
        )
        assert geladen == [beispiele.SPECIES_SLUG, beispiele.CAPTURE_SLUG]
        saetze = {d.slug: d.id for d in await session.scalars(select(Dataset))}
    mitarbeit = await konto("mitarbeit@example.org", [Role.CONTRIBUTOR])
    verwaltung = await konto("verwaltung@example.org", [Role.ADMIN])
    return Qualitaet(
        httpx.ASGITransport(app=app, raise_app_exceptions=False),
        await sitzung(app, mitarbeit),
        await sitzung(app, verwaltung),
        saetze[beispiele.SPECIES_SLUG],
        saetze[beispiele.CAPTURE_SLUG],
    )


@pytest.mark.db
async def test_pruefsaetze_mit_lizenzen_aufteilung_und_vorschau(qualitaet: Qualitaet) -> None:
    async with qualitaet.client() as client:
        liste = await client.get("/api/v1/quality/datasets", headers=qualitaet.mitarbeit)
        assert liste.status_code == 200
        nach_slug = {d["slug"]: d for d in liste.json()}
        arten = nach_slug[beispiele.SPECIES_SLUG]
        assert arten["item_count"] == beispiele.SPECIES * beispiele.PER_SPECIES
        assert sum(arten["splits"].values()) == arten["item_count"]
        assert set(arten["splits"]) == {"CALIBRATION", "TEST"}
        assert "artbestimmung" in arten["workflows"]
        assert "bildzuordnung" in nach_slug[beispiele.CAPTURE_SLUG]["workflows"]

        detail = await client.get(
            f"/api/v1/quality/datasets/{qualitaet.arten}", headers=qualitaet.mitarbeit
        )
        assert detail.status_code == 200
        assert detail.json()["classes"] == beispiele.SPECIES
        assert detail.json()["creators"] == 1
        assert detail.json()["runs"] == 0

        async with db_session.session_scope() as session:
            eintrag = await session.scalar(
                select(DatasetItem).where(DatasetItem.dataset_id == qualitaet.arten).limit(1)
            )
            assert eintrag is not None
        bild = await client.get(
            f"/api/v1/quality/items/{eintrag.id}/image", headers=qualitaet.mitarbeit
        )
        assert bild.status_code == 200
        assert bild.headers["content-type"] == "image/jpeg"
        with Image.open(io.BytesIO(bild.content)) as vorschau:
            assert max(vorschau.size) <= quality.THUMBNAIL_EDGE

        fehlt = await client.get(
            f"/api/v1/quality/datasets/{uuid.uuid4()}", headers=qualitaet.mitarbeit
        )
        assert fehlt.status_code == 404


@pytest.mark.db
async def test_lauf_starten_nur_mit_verwaltungsrecht(qualitaet: Qualitaet) -> None:
    async with qualitaet.client() as client:
        optionen = await client.get("/api/v1/quality/options", headers=qualitaet.mitarbeit)
        assert optionen.status_code == 200
        konfigurationen = {c["name"] for c in optionen.json()["configs"]}
        assert {"standard", "cpu"} <= konfigurationen
        assert optionen.json()["simulator_connected"] is False

        antrag = {
            "dataset_id": str(qualitaet.arten),
            "workflow": "artbestimmung",
            "config": "standard",
            "simulator": True,
        }
        verboten = await client.post(
            "/api/v1/quality/runs", json=antrag, headers=qualitaet.mitarbeit
        )
        assert verboten.status_code == 403

        falsch = await client.post(
            "/api/v1/quality/runs",
            json=antrag | {"workflow": "kronen"},
            headers=qualitaet.verwaltung,
        )
        assert falsch.status_code == 422

        unbekannt = await client.post(
            "/api/v1/quality/runs",
            json=antrag | {"config": "gibt-es-nicht"},
            headers=qualitaet.verwaltung,
        )
        assert unbekannt.status_code == 422

        angelegt = await client.post(
            "/api/v1/quality/runs", json=antrag, headers=qualitaet.verwaltung
        )
        assert angelegt.status_code == 201
        lauf = angelegt.json()
        assert lauf["status"] == "QUEUED"
        assert lauf["simulator"] is True
        assert lauf["check"] == "gegen den Simulator geprüft"
        assert lauf["dataset"]["slug"] == beispiele.SPECIES_SLUG

        liste = await client.get(
            "/api/v1/quality/runs?workflow=artbestimmung", headers=qualitaet.mitarbeit
        )
        assert liste.status_code == 200
        assert [r["id"] for r in liste.json()] == [lauf["id"]]
        assert liste.headers["x-total-count"] == "1"
        leer = await client.get("/api/v1/quality/runs?workflow=kronen", headers=qualitaet.mitarbeit)
        assert leer.json() == []

        detail = await client.get(f"/api/v1/quality/runs/{lauf['id']}", headers=qualitaet.mitarbeit)
        assert detail.status_code == 200
        assert detail.json()["config"]["name"] == "standard"
        assert detail.json()["metrics"] == {}

    async with db_session.session_scope() as session:
        protokoll = await session.scalar(
            select(AuditEvent).where(AuditEvent.action == "validierung.lauf_angelegt")
        )
        assert protokoll is not None
        assert protokoll.after["ablauf"] == "artbestimmung"


@pytest.mark.db
async def test_fehlerbeispiele_mit_urheber_und_lizenz(qualitaet: Qualitaet) -> None:
    async with db_session.session_scope() as session:
        eintraege = list(
            await session.scalars(
                select(DatasetItem)
                .where(DatasetItem.dataset_id == qualitaet.arten, DatasetItem.split == Split.TEST)
                .order_by(DatasetItem.external_id)
                .limit(2)
            )
        )
        lauf = ValidationRun(
            dataset_id=qualitaet.arten,
            workflow="artbestimmung",
            config={"name": "cpu"},
            config_version="cpu@1",
            status=RunStatus.SUCCEEDED,
            progress=1.0,
            simulator=False,
            metrics={
                "ablauf": "artbestimmung",
                "modelle": ["bioclip-2@1"],
                "kennzahlen": {
                    "top1": 0.5,
                    "top1_ki": {"unten": 0.4, "oben": 0.6},
                    "fehler": [
                        {
                            "eintrag": eintraege[0].external_id,
                            "erwartet": "Bellis perennis",
                            "vorhergesagt": "Leucanthemum vulgare",
                            "wahrscheinlichkeit": 0.81,
                            "in_menge": True,
                        },
                        {
                            "eintrag": "nicht-im-satz",
                            "erwartet": "Achillea millefolium",
                            "vorhergesagt": "Daucus carota",
                            "wahrscheinlichkeit": 0.4,
                            "in_menge": False,
                        },
                    ],
                },
            },
        )
        session.add(lauf)
        await session.flush()
        kennung = lauf.id
        assert quality.headline(lauf) is not None
        assert not report.simulated(lauf)

    async with qualitaet.client() as client:
        uebersicht = await client.get("/api/v1/quality/runs", headers=qualitaet.mitarbeit)
        leitwert = uebersicht.json()[0]["headline"]
        assert leitwert == {"key": "top1", "value": 0.5, "low": 0.4, "high": 0.6}
        assert uebersicht.json()[0]["check"] == "mit echtem Modell auf CPU gemessen"

        galerie = await client.get(
            f"/api/v1/quality/runs/{kennung}/errors", headers=qualitaet.mitarbeit
        )
        assert galerie.status_code == 200
        erstes, zweites = galerie.json()
        assert erstes["item_id"] == str(eintraege[0].id)
        assert erstes["creator"] == beispiele.CREATOR
        assert erstes["license"] == "erzeugt"
        assert erstes["image"] is True
        assert erstes["in_set"] is True
        assert zweites["item_id"] is None
        assert zweites["image"] is False


@pytest.mark.db
async def test_simulatorlauf_wird_an_den_modellen_erkannt() -> None:
    lauf = ValidationRun(simulator=False, metrics={"modelle": ["feldblick-simulator@sim-1"]})
    assert report.simulated(lauf)
    assert report.provenance(lauf, None)["simulator"] is True


@pytest.mark.db
async def test_reifegrad_mit_aufgeloesten_nachweisen(qualitaet: Qualitaet) -> None:
    async with db_session.session_scope() as session:
        await maturity.store(session, maturity.load(REPO / maturity.DEFAULT_FILE))
    async with qualitaet.client() as client:
        antwort = await client.get("/api/v1/quality/maturity", headers=qualitaet.mitarbeit)
    assert antwort.status_code == 200
    ablaeufe = antwort.json()
    assert [a["workflow"] for a in ablaeufe] == list(maturity.WORKFLOWS)
    for ablauf in ablaeufe:
        assert 1 <= ablauf["level"] <= ablauf["ceiling"]
        assert ablauf["history"][0]["version"] == ablauf["version"]
        for nachweis in ablauf["evidence"]:
            if nachweis["kind"] == "dokument" and nachweis["target"].endswith(".md"):
                assert nachweis["document"] == nachweis["target"]
                assert (REPO / nachweis["document"]).is_file()
            if nachweis["kind"] == "lauf":
                assert nachweis["run_id"] is None


@pytest.mark.db
async def test_dokumente_nur_unter_docs(qualitaet: Qualitaet) -> None:
    async with qualitaet.client() as client:
        dokument = await client.get(
            "/api/v1/quality/documents?path=docs/validierung/reifegrad.md",
            headers=qualitaet.mitarbeit,
        )
        assert dokument.status_code == 200
        assert dokument.json()["title"]
        assert dokument.json()["text"].startswith("# ")
        for pfad in (
            "docs/../app/pyproject.toml",
            "docs/../README.md",
            "docs/../../../etc/passwd.md",
            "app/README.md",
            "docs/validierung/gibt-es-nicht.md",
        ):
            antwort = await client.get(
                "/api/v1/quality/documents", params={"path": pfad}, headers=qualitaet.mitarbeit
            )
            assert antwort.status_code == 404, pfad
        grafiken = sorted((REPO / "docs").rglob("*.svg"))
        if grafiken:
            pfad = grafiken[0].relative_to(REPO).as_posix()
            grafik = await client.get(
                "/api/v1/quality/documents/file", params={"path": pfad}, headers=qualitaet.mitarbeit
            )
            assert grafik.status_code == 200
            assert grafik.headers["content-type"] == "image/svg+xml"
            assert "default-src 'none'" in grafik.headers["content-security-policy"]
        markdown_als_datei = await client.get(
            "/api/v1/quality/documents/file",
            params={"path": "docs/validierung/reifegrad.md"},
            headers=qualitaet.mitarbeit,
        )
        assert markdown_als_datei.status_code == 404
        anonym = await client.get("/api/v1/quality/documents?path=docs/validierung/reifegrad.md")
        assert anonym.status_code == 401


@pytest.mark.db
async def test_simulator_gilt_als_verbunden_nur_ohne_modellangabe(qualitaet: Qualitaet) -> None:
    async def verbunden() -> bool:
        async with qualitaet.client() as client:
            antwort = await client.get("/api/v1/quality/options", headers=qualitaet.mitarbeit)
        return bool(antwort.json()["simulator_connected"])

    async with db_session.session_scope() as session:
        session.add(
            Worker(
                id="analyse-1",
                queues=["CPU"],
                capabilities={"kinds": ["species"], "models": {"bioclip-2": "r1"}},
            )
        )
    assert not await verbunden()
    async with db_session.session_scope() as session:
        session.add(Worker(id="simulator-1", queues=["CPU"], capabilities={"kinds": ["species"]}))
    assert await verbunden()
    async with db_session.session_scope() as session:
        simulator = await session.get(Worker, "simulator-1")
        assert simulator is not None
        simulator.last_seen_at = datetime.now(UTC) - timedelta(minutes=10)
    assert not await verbunden()


@pytest.mark.db
async def test_stichprobe_fest_und_ueber_die_klassen(qualitaet: Qualitaet) -> None:
    async with qualitaet.client() as client:
        pfad = f"/api/v1/quality/datasets/{qualitaet.aufnahmen}/items?limit=12"
        erste = await client.get(pfad, headers=qualitaet.mitarbeit)
        zweite = await client.get(pfad, headers=qualitaet.mitarbeit)
        zu_viel = await client.get(
            f"/api/v1/quality/datasets/{qualitaet.aufnahmen}/items?limit=500",
            headers=qualitaet.mitarbeit,
        )
    assert erste.status_code == 200
    assert [e["id"] for e in erste.json()] == [e["id"] for e in zweite.json()]
    assert len(erste.json()) == 12
    assert len({e["label"] for e in erste.json()}) >= 3
    assert all(e["image"] and e["creator"] == beispiele.CREATOR for e in erste.json())
    assert zu_viel.status_code == 422

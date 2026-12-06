"""Rechtematrix über alle registrierten Routen, für Sitzungen und API-Schlüssel.

Jede Route muss eine Zugriffsklasse tragen. Anonym gibt es 401, mit fehlender
Rolle, fehlendem Recht des Schlüssels oder fremdem Projekt 403, mit passendem
Recht weder 401 noch 403 noch einen Serverfehler.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Awaitable, Callable

import pytest
from fastapi.routing import APIRoute

from feldblick.db import session as db_session
from feldblick.db.models import (
    Account,
    Detection,
    DetectionKind,
    DetectionTemplate,
    Evidence,
    EvidenceKind,
    Job,
    Photo,
    Plot,
    PlotOrigin,
    Provenance,
    Queue,
    Report,
    Review,
    ReviewStatus,
    ReviewTarget,
    Role,
    SamplingDesign,
    SpeciesPrediction,
    StructureResult,
    Summary,
    SummaryScope,
    Survey,
    SurveyMethod,
    SurveyShare,
)
from feldblick.server.app import api_routes
from feldblick.server.deps import Access, rule_of
from feldblick.server.openapi import documented

from .hilfen import baue_app, client_fuer, konto, projekt, schluessel, sitzung

ROLLEN = [Role.CONTRIBUTOR, Role.REVIEWER, Role.MANAGER, Role.ADMIN]
STUFE = {
    Access.CONTRIBUTOR: 0,
    Access.REVIEWER: 1,
    Access.MANAGER: 2,
    Access.ADMIN: 3,
}
# Erfolg im Sinne der Rechteprüfung. Ohne passende Testdaten liefern manche Routen 404 oder 422.
BESTANDEN = {200, 201, 202, 204, 404, 409, 422}

# Pfadparameter, die an einem Projekt hängen. Für sie wird zusätzlich ein fremdes Projekt geprüft.
# Spätere Bausteine ergänzen hier ihre Testdaten.
ParamFabrik = Callable[[uuid.UUID], Awaitable[str]]


async def _projekt_id(projekt_id: uuid.UUID) -> str:
    return str(projekt_id)


async def foto_fuer(projekt_id: uuid.UUID) -> str:
    """Foto-Datensatz ohne Datei. Lese- und Änderungsrouten antworten damit 200 oder 404."""
    async with db_session.session_scope() as session:
        foto = Photo(
            project_id=projekt_id,
            sha256=uuid.uuid4().hex * 2,
            storage_key=uuid.uuid4().hex * 2,
            file_name="matrix.jpg",
            media_type="image/jpeg",
            width=10,
            height=10,
            size_bytes=100,
            license="CC0-1.0",
        )
        session.add(foto)
        await session.flush()
        return str(foto.id)


async def auftrag_fuer(projekt_id: uuid.UUID) -> str:
    async with db_session.session_scope() as session:
        job = Job(queue=Queue.CPU, kind="capture_kind", project_id=projekt_id)
        session.add(job)
        await session.flush()
        return str(job.id)


async def export_fuer(projekt_id: uuid.UUID) -> str:
    """Export, der noch in der Warteschlange steht. Das Herunterladen antwortet 409."""
    async with db_session.session_scope() as session:
        job = Job(
            queue=Queue.APP,
            kind="export",
            project_id=projekt_id,
            params={"scope": "project", "scope_id": str(projekt_id), "format": "csv"},
        )
        session.add(job)
        await session.flush()
        return str(job.id)


async def struktur_fuer(projekt_id: uuid.UUID) -> str:
    """Strukturergebnis ohne Dateien. Dateirouten antworten damit 404."""
    foto_id = uuid.UUID(await foto_fuer(projekt_id))
    async with db_session.session_scope() as session:
        ergebnis = StructureResult(
            photo_id=foto_id,
            encoder="dinov2-base",
            encoder_revision="test",
            code_version="test",
            quality="voll",
            device="cpu",
            runtime_seconds=0.0,
        )
        session.add(ergebnis)
        await session.flush()
        return str(ergebnis.id)


async def markierung_fuer(projekt_id: uuid.UUID) -> str:
    foto_id = uuid.UUID(await foto_fuer(projekt_id))
    async with db_session.session_scope() as session:
        markierung = Detection(
            photo_id=foto_id,
            kind=DetectionKind.FLOWER,
            label="gelb",
            object_set="blueten",
            group_name="bluete",
            bbox=[1, 1, 5, 5],
            origin=Provenance.MODEL,
        )
        session.add(markierung)
        await session.flush()
        return str(markierung.id)


async def erhebung_fuer(projekt_id: uuid.UUID) -> str:
    async with db_session.session_scope() as session:
        erhebung = Survey(
            project_id=projekt_id,
            name="Matrix",
            method=SurveyMethod.QUADRAT,
            sampling_design=SamplingDesign.SYSTEMATIC,
        )
        session.add(erhebung)
        await session.flush()
        return str(erhebung.id)


async def flaeche_fuer(projekt_id: uuid.UUID) -> str:
    erhebung_id = uuid.UUID(await erhebung_fuer(projekt_id))
    async with db_session.session_scope() as session:
        flaeche = Plot(
            survey_id=erhebung_id,
            code="M1",
            geom="SRID=4326;POLYGON((13 52,13.0001 52,13.0001 52.0001,13 52.0001,13 52))",
            area_m2=1.0,
            origin=PlotOrigin.MANUAL,
        )
        session.add(flaeche)
        await session.flush()
        return str(flaeche.id)


async def beleg_fuer(projekt_id: uuid.UUID) -> str:
    async with db_session.session_scope() as session:
        beleg = Evidence(
            kind=EvidenceKind.GBIF_OCCURRENCES,
            source="GBIF",
            title="Matrix",
            citation="Matrix",
            sha256="0" * 64,
            project_id=projekt_id,
        )
        session.add(beleg)
        await session.flush()
        return str(beleg.id)


async def bericht_fuer(projekt_id: uuid.UUID) -> str:
    """Bericht ohne Datei und ohne Auftrag. Das Herunterladen antwortet damit 404."""
    async with db_session.session_scope() as session:
        bericht = Report(
            project_id=projekt_id,
            title="Matrix",
            origin="Matrix",
            rights="intern",
            file_name="matrix.pdf",
            sha256=uuid.uuid4().hex * 2,
            size_bytes=100,
        )
        session.add(bericht)
        await session.flush()
        return str(bericht.id)


async def beschreibung_fuer(projekt_id: uuid.UUID) -> str:
    erhebung_id = uuid.UUID(await erhebung_fuer(projekt_id))
    async with db_session.session_scope() as session:
        beschreibung = Summary(
            scope=SummaryScope.SURVEY,
            scope_id=erhebung_id,
            language="de",
            version=1,
            body="Matrix.",
            evidence_package={
                "bereich": "SURVEY",
                "bereich_id": str(erhebung_id),
                "projekt_id": str(projekt_id),
                "eintraege": [],
            },
            prompt_version="matrix",
            model="matrix",
        )
        session.add(beschreibung)
        await session.flush()
        return str(beschreibung.id)


async def bestimmung_fuer(projekt_id: uuid.UUID) -> str:
    foto_id = uuid.UUID(await foto_fuer(projekt_id))
    async with db_session.session_scope() as session:
        bestimmung = SpeciesPrediction(
            photo_id=foto_id,
            model="matrix",
            model_revision="matrix",
            code_version="matrix",
            set_level=0.9,
            temperature=1.0,
            prior_used=False,
            needs_review=True,
        )
        session.add(bestimmung)
        await session.flush()
        return str(bestimmung.id)


async def begutachtung_fuer(projekt_id: uuid.UUID) -> str:
    bestimmung_id = uuid.UUID(await bestimmung_fuer(projekt_id))
    async with db_session.session_scope() as session:
        bestimmung = await session.get(SpeciesPrediction, bestimmung_id)
        assert bestimmung is not None
        begutachtung = Review(
            project_id=projekt_id,
            photo_id=bestimmung.photo_id,
            target=ReviewTarget.SPECIES,
            target_id=bestimmung_id,
            action="verwerfen",
            after={"status": "REJECTED"},
            status=ReviewStatus.PENDING_SECOND,
        )
        session.add(begutachtung)
        await session.flush()
        return str(begutachtung.id)


async def vorlage_fuer(projekt_id: uuid.UUID) -> str:
    foto_id = await foto_fuer(projekt_id)
    async with db_session.session_scope() as session:
        vorlage = DetectionTemplate(
            project_id=projekt_id,
            name=f"Matrix {uuid.uuid4().hex[:8]}",
            examples=[
                {"photo_id": foto_id, "box": [1, 1, 10, 10]},
                {"photo_id": foto_id, "box": [20, 20, 30, 30]},
            ],
        )
        session.add(vorlage)
        await session.flush()
        return str(vorlage.id)


async def freigabe_fuer(projekt_id: uuid.UUID) -> str:
    erhebung_id = uuid.UUID(await erhebung_fuer(projekt_id))
    async with db_session.session_scope() as session:
        freigabe = SurveyShare(survey_id=erhebung_id, token_hash=uuid.uuid4().hex)
        session.add(freigabe)
        await session.flush()
        return str(freigabe.id)


PROJEKTPARAMETER: dict[str, ParamFabrik] = {
    "project_id": _projekt_id,
    "photo_id": foto_fuer,
    "job_id": auftrag_fuer,
    "result_id": struktur_fuer,
    "detection_id": markierung_fuer,
    "survey_id": erhebung_fuer,
    "plot_id": flaeche_fuer,
    "evidence_id": beleg_fuer,
    "summary_id": beschreibung_fuer,
    "prediction_id": bestimmung_fuer,
    "review_id": begutachtung_fuer,
    "export_id": export_fuer,
    "template_id": vorlage_fuer,
    "share_id": freigabe_fuer,
    "report_id": bericht_fuer,
}


# Pfadparameter mit festem Wertebereich erhalten einen gültigen Wert.
FESTWERTE = {
    "variant": "klein",
    "level": "0",
    "tile": "0_0",
    "name": "bild",
    "role": "pca",
    "index": "0",
    "taxon_id": "999999",
    "marker": "B1",
}


def _params(route: APIRoute) -> list[str]:
    return re.findall(r"\{([^}:]+)(?::[^}]+)?\}", route.path)


async def _pfad(route: APIRoute, projekt_id: uuid.UUID) -> str:
    pfad = route.path
    for name in _params(route):
        if name in PROJEKTPARAMETER:
            wert = await PROJEKTPARAMETER[name](projekt_id)
        else:
            wert = FESTWERTE.get(name, str(uuid.uuid4()))
        pfad = re.sub(r"\{" + name + r"(?::[^}]+)?\}", wert, pfad)
    if pfad.endswith("/events"):
        # Ereignisströme enden sonst erst nach Minuten.
        pfad += "?max_seconds=0.05"
    return pfad


def _projektgebunden(route: APIRoute) -> bool:
    return any(name in PROJEKTPARAMETER for name in _params(route))


def test_routenliste_ist_vollstaendig() -> None:
    """Die OpenAPI-Beschreibung kennt genau die Routen der Liste."""
    schema = baue_app().openapi()
    dokumentiert = {
        (methode.upper(), pfad)
        for pfad, item in schema["paths"].items()
        for methode in item
        if methode in {"get", "post", "put", "patch", "delete"}
    }
    gelistet = {
        (m, r.path_format) for r in documented(api_routes()) for m in r.methods if m != "HEAD"
    }
    assert dokumentiert == gelistet
    assert not any(pfad.startswith("/api/intern/") for pfad in schema["paths"])
    assert "/api/v1/docs" not in schema["paths"]


def test_jede_route_hat_eine_zugriffsklasse() -> None:
    fehlend = [f"{sorted(r.methods)} {r.path}" for r in api_routes() if rule_of(r) is None]
    assert fehlend == []


@pytest.mark.db
async def test_rechtematrix(db: None) -> None:
    app = baue_app()
    genau: dict[Access, Account] = {}
    darunter: dict[Access, Account] = {}
    fremd: dict[Access, Account] = {}
    for level, stufe in STUFE.items():
        genau[level] = await konto(f"genau-{level}@example.org", ROLLEN[: stufe + 1])
        darunter[level] = await konto(f"darunter-{level}@example.org", ROLLEN[:stufe])
        fremd[level] = await konto(f"fremd-{level}@example.org", ROLLEN[: stufe + 1])
    eigenes = await projekt("Eigenes Projekt", list(genau.values()) + list(darunter.values()))
    anderes = await projekt("Anderes Projekt", list(fremd.values()))
    geprueft = 0
    async with client_fuer(app) as client:
        for route in api_routes():
            rule = rule_of(route)
            assert rule is not None
            for methode in sorted(route.methods - {"HEAD"}):
                pfad = await _pfad(route, eigenes.id)

                async def ziel(
                    route: APIRoute = route, methode: str = methode, pfad: str = pfad
                ) -> str:
                    # Ein gelöschtes Objekt gibt es nicht mehr. Löschende Routen erhalten je
                    # Anfrage ein neues, damit jede Prüfung ein vorhandenes Objekt trifft.
                    return await _pfad(route, eigenes.id) if methode == "DELETE" else pfad

                anonym = await client.request(methode, pfad, json={})
                ort = (methode, route.path)
                if rule.access is Access.PUBLIC:
                    assert anonym.status_code < 500, (*ort, anonym.status_code)
                    continue
                if rule.access in (Access.WORKER, Access.SIGNED):
                    assert anonym.status_code in (401, 403, 404), (*ort, anonym.status_code)
                    continue
                assert anonym.status_code == 401, (*ort, anonym.status_code)

                # Sitzungen
                if STUFE[rule.access] > 0:
                    kopf = await sitzung(app, darunter[rule.access])
                    antwort = await client.request(methode, await ziel(), json={}, headers=kopf)
                    assert antwort.status_code == 403, (*ort, "Rolle", antwort.status_code)
                if _projektgebunden(route) and rule.access is not Access.ADMIN:
                    kopf = await sitzung(app, fremd[rule.access])
                    antwort = await client.request(methode, await ziel(), json={}, headers=kopf)
                    assert antwort.status_code == 403, (*ort, "Projekt", antwort.status_code)
                kopf = await sitzung(app, genau[rule.access])
                erlaubt = await client.request(methode, await ziel(), json={}, headers=kopf)
                assert erlaubt.status_code in BESTANDEN, (*ort, "Sitzung", erlaubt.status_code)

                # API-Schlüssel
                alle_rechte = ["lesen", "auftraege"]
                if rule.api is None:
                    kopf = await schluessel(genau[rule.access], [eigenes.id], alle_rechte)
                    antwort = await client.request(methode, await ziel(), json={}, headers=kopf)
                    assert antwort.status_code == 403, (*ort, "kein Schlüssel", antwort.status_code)
                else:
                    andere = [r for r in alle_rechte if r != rule.api.value]
                    kopf = await schluessel(genau[rule.access], [eigenes.id], andere)
                    antwort = await client.request(methode, await ziel(), json={}, headers=kopf)
                    assert antwort.status_code == 403, (*ort, "Recht", antwort.status_code)
                    if _projektgebunden(route):
                        kopf = await schluessel(genau[rule.access], [anderes.id], alle_rechte)
                        antwort = await client.request(methode, await ziel(), json={}, headers=kopf)
                        assert antwort.status_code == 403, (*ort, "Schlüsselprojekt")
                    kopf = await schluessel(genau[rule.access], [eigenes.id], [rule.api.value])
                    antwort = await client.request(methode, await ziel(), json={}, headers=kopf)
                    assert antwort.status_code in BESTANDEN, (
                        *ort,
                        "Schlüssel",
                        antwort.status_code,
                    )
                geprueft += 1
    assert geprueft >= 5

"""Betrieb und Verwaltung: Logo, Kontrast, Löschjob, Warteschlange, Modelle, Konten, Protokoll."""

from __future__ import annotations

import asyncio
import csv
import io
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from feldblick import instance_store, retention, svg
from feldblick.colors import check_accent, contrast
from feldblick.db import session as db_session
from feldblick.db.models import (
    Account,
    AuditEvent,
    ExternalCache,
    GpuSession,
    GpuState,
    InstanceSettingsRow,
    Job,
    JobStatus,
    LoginAttempt,
    ModelRegistry,
    Photo,
    Queue,
    Role,
    Session,
    StructureProjection,
    Worker,
)
from feldblick.export import run as export_run
from feldblick.external.cache import bytes_path
from feldblick.jobs import results
from feldblick.photos.storage import Storage
from feldblick.server.routes.operations_models import locked_models

from .hilfen import baue_app, client_fuer, einstellungen, konto, projekt, sitzung

# --- SVG-Bereinigung -------------------------------------------------------------

SVG_NS = 'xmlns="http://www.w3.org/2000/svg"'


def test_svg_entfernt_skripte_ereignisse_und_fremde_verweise() -> None:
    roh = (
        f'<svg {SVG_NS} xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 24 24" '
        'onload="alert(1)">'
        "<script>alert(2)</script>"
        '<foreignObject><div xmlns="http://www.w3.org/1999/xhtml">x</div></foreignObject>'
        '<a href="https://example.org"><rect width="4" height="4"/></a>'
        '<image href="https://example.org/bild.png"/>'
        "<style>rect{fill:red}</style>"
        '<animate attributeName="x" to="5"/>'
        '<rect width="10" height="10" fill="url(#verlauf)" onclick="x()" '
        'style="fill:#2a4d80;background:url(https://example.org/a.png)"/>'
        '<rect width="2" height="2" fill="url(https://example.org/#x)"/>'
        '<use xlink:href="https://example.org/teile.svg#a"/>'
        '<use href="#verlauf"/>'
        '<path d="M0 0L5 5" stroke="javascript:alert(3)"/>'
        '<linearGradient id="verlauf"><stop offset="0" stop-color="#ffffff"/></linearGradient>'
        "</svg>"
    )
    sauber = svg.sanitize(roh)
    for verboten in ("script", "alert", "onload", "onclick", "foreignObject", "https:", "style>"):
        assert verboten not in sauber.svg
    assert 'fill="url(#verlauf)"' in sauber.svg
    assert 'style="fill:#2a4d80"' in sauber.svg
    assert '<use href="#verlauf"' in sauber.svg
    assert sauber.removed_elements == ["a", "animate", "foreignObject", "image", "script", "style"]
    assert {"onload", "onclick", "fill", "href", "stroke"} <= set(sauber.removed_attributes)


@pytest.mark.parametrize(
    ("roh", "grund"),
    [
        (
            '<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "aaaa">]>'
            f'<svg {SVG_NS} viewBox="0 0 1 1">&a;</svg>',
            "doctype",
        ),
        ("<svg", "kein_xml"),
        ('<html xmlns="http://www.w3.org/1999/xhtml"/>', "kein_svg"),
        (f"<svg {SVG_NS}/>", "ohne_viewbox"),
        (f'<svg {SVG_NS} viewBox="0 0 1 1">{"<g/>" * 2500}</svg>', "zu_viele_elemente"),
        (f'<svg {SVG_NS} viewBox="0 0 1 1">{"<g>" * 1500}{"</g>" * 1500}</svg>', "zu_tief"),
        (f'<svg {SVG_NS} width="1e3" height="40"/>', "ohne_viewbox"),
        (f'<svg {SVG_NS} viewBox="0 0 1 1"><desc>{"x" * 120_000}</desc></svg>', "zu_gross"),
    ],
)
def test_svg_wird_abgelehnt(roh: str, grund: str) -> None:
    with pytest.raises(svg.SvgRejectedError) as fehler:
        svg.sanitize(roh)
    assert fehler.value.reason == grund


def test_svg_ohne_viewbox_aus_breite_und_hoehe() -> None:
    sauber = svg.sanitize(f'<svg {SVG_NS} width="32" height="16"><circle r="4"/></svg>')
    assert 'viewBox="0 0 32 16"' in sauber.svg
    # Breite und Höhe dürfen beide Nachkommastellen haben.
    krumm = svg.sanitize(f'<svg {SVG_NS} width="120.5" height="40.5"><rect width="1"/></svg>')
    assert 'viewBox="0 0 120.5 40.5"' in krumm.svg


def test_svg_bis_zur_grenze_der_verschachtelung() -> None:
    tief = svg.MAX_DEPTH - 1
    sauber = svg.sanitize(f'<svg {SVG_NS} viewBox="0 0 1 1">{"<g>" * tief}{"</g>" * tief}</svg>')
    assert sauber.svg.count("<g") == tief


# --- Kontrast --------------------------------------------------------------------


def test_kontrast_nach_wcag() -> None:
    assert contrast("#000000", "#ffffff") == pytest.approx(21.0)
    assert contrast("#ffffff", "#ffffff") == pytest.approx(1.0)
    gut = check_accent("#2A4D80")
    assert gut.passes
    assert gut.text_color == "#ffffff"
    assert gut.on_surface == pytest.approx(7.98, abs=0.01)
    orange = check_accent("#e69f00")
    assert not orange.passes
    assert orange.text_color == "#161a18"
    assert orange.on_surface < 4.5 < orange.on_accent
    grenze = check_accent("#0072b2")
    assert grenze.passes


@pytest.mark.db
async def test_akzentfarbe_mit_kontrastpruefung(db: None) -> None:
    app = baue_app()
    kopf = await sitzung(app, await konto("verwaltung@example.org", [Role.ADMIN]))
    async with client_fuer(app) as client:
        schwach = await client.patch(
            "/api/v1/admin/settings", headers=kopf, json={"accent_color": "#e69f00"}
        )
        assert schwach.status_code == 422
        assert schwach.json()["error"]["fields"] == ["accent_color"]
        pruefung = await client.get("/api/v1/admin/contrast?color=%23e69f00", headers=kopf)
        assert pruefung.json()["passes"] is False
        assert pruefung.json()["minimum"] == 4.5
        gut = await client.patch(
            "/api/v1/admin/settings", headers=kopf, json={"accent_color": "#0072B2"}
        )
        assert gut.status_code == 200
        assert gut.json()["accent_color"] == "#0072b2"
    # Ein schwacher Wert aus älteren Startwerten bleibt lesbar, bis ihn jemand ändert.
    async with db_session.session_scope() as session:
        row = await instance_store.current(session)
        werte = row.model_dump(mode="json") | {"accent_color": "#e69f00"}
        eintrag = await session.get(InstanceSettingsRow, 1)
        assert eintrag is not None
        eintrag.values = werte
    async with client_fuer(app) as client:
        name = await client.patch(
            "/api/v1/admin/settings", headers=kopf, json={"instance_name": "Auenlabor"}
        )
        assert name.status_code == 200, name.text
        assert name.json()["accent_color"] == "#e69f00"


@pytest.mark.db
async def test_logo_wird_bereinigt_und_steht_nicht_im_audit(db: None) -> None:
    app = baue_app()
    kopf = await sitzung(app, await konto("verwaltung@example.org", [Role.ADMIN]))
    fach = await sitzung(app, await konto("fach@example.org", [Role.MANAGER]))
    roh = f'<svg {SVG_NS} viewBox="0 0 8 8"><script>x()</script><circle r="3" onclick="y()"/></svg>'
    async with client_fuer(app) as client:
        assert (
            await client.put("/api/v1/admin/settings/logo", headers=fach, json={"svg": roh})
        ).status_code == 403
        antwort = await client.put("/api/v1/admin/settings/logo", headers=kopf, json={"svg": roh})
        assert antwort.status_code == 200, antwort.text
        assert antwort.json()["removed_elements"] == ["script"]
        assert antwort.json()["removed_attributes"] == ["onclick"]
        instanz = (await client.get("/api/v1/interface/instance")).json()
        assert instanz["logo_svg"].startswith("<svg")
        assert "script" not in instanz["logo_svg"]
        kaputt = await client.put("/api/v1/admin/settings/logo", headers=kopf, json={"svg": "<svg"})
        assert kaputt.status_code == 422
        assert kaputt.json()["error"]["code"] == "logo_ungueltig"
        assert kaputt.json()["error"]["fields"] == ["kein_xml"]
        tief = f'<svg {SVG_NS} viewBox="0 0 1 1">{"<g>" * 1500}{"</g>" * 1500}</svg>'
        zu_tief = await client.put("/api/v1/admin/settings/logo", headers=kopf, json={"svg": tief})
        assert zu_tief.status_code == 422
        assert zu_tief.json()["error"]["fields"] == ["zu_tief"]
        weg = await client.put("/api/v1/admin/settings/logo", headers=kopf, json={"svg": None})
        assert weg.json()["logo_svg"] is None
    async with db_session.session_scope() as session:
        eintraege = (
            await session.scalars(
                select(AuditEvent).where(AuditEvent.object_type == "instance_settings")
            )
        ).all()
    assert len(eintraege) == 2
    assert all("<svg" not in str(e.after) for e in eintraege)
    assert eintraege[0].after == {
        "logo": True,
        "entfernte_elemente": ["script"],
        "entfernte_attribute": ["onclick"],
    }


# --- Löschjob nach Aufbewahrungsfristen --------------------------------------------

UHR = datetime(2026, 6, 15, 3, 0, tzinfo=UTC)


async def _foto(project_id: object, storage: Storage, quelle: Path, alter: timedelta) -> Photo:
    await asyncio.to_thread(quelle.write_bytes, os.urandom(64))
    schluessel = await asyncio.to_thread(storage.store_original, quelle)
    async with db_session.session_scope() as session:
        foto = Photo(
            project_id=project_id,
            sha256=schluessel,
            storage_key=schluessel,
            file_name=quelle.name,
            media_type="image/jpeg",
            width=10,
            height=10,
            size_bytes=64,
            license="CC-BY-4.0",
            created_at=UHR - alter,
        )
        session.add(foto)
        await session.flush()
        return foto


@pytest.mark.db
async def test_loeschjob_mit_gestellter_uhr(db: None, tmp_path: Path) -> None:
    settings = einstellungen(DATA_DIR=str(tmp_path))
    person = await konto("erfassung@example.org", [Role.CONTRIBUTOR])
    eigenes = await projekt("Aufbewahrung", [person])
    storage = Storage(settings.data_dir)
    alt = await _foto(eigenes.id, storage, tmp_path / "alt.jpg", timedelta(days=400))
    neu = await _foto(eigenes.id, storage, tmp_path / "neu.jpg", timedelta(days=10))
    async with db_session.session_scope() as session:
        await instance_store.update(
            session, None, {"retention": {"photos_days": 365, "logs_days": 90}}
        )
        session.add_all(
            [
                Session(
                    id_hash="a" * 64,
                    account_id=person.id,
                    last_seen_at=UHR - timedelta(hours=1),
                    expires_at=UHR - timedelta(minutes=1),
                ),
                Session(
                    id_hash="b" * 64,
                    account_id=person.id,
                    last_seen_at=UHR - timedelta(days=40),
                    expires_at=UHR + timedelta(days=1),
                ),
                Session(
                    id_hash="c" * 64,
                    account_id=person.id,
                    last_seen_at=UHR - timedelta(minutes=5),
                    expires_at=UHR + timedelta(hours=1),
                ),
                LoginAttempt(
                    key_hash="d" * 64, success=False, attempted_at=UHR - timedelta(days=91)
                ),
                LoginAttempt(
                    key_hash="d" * 64, success=True, attempted_at=UHR - timedelta(days=89)
                ),
                Worker(id="alt", last_seen_at=UHR - timedelta(days=100)),
                Worker(id="aktiv", last_seen_at=UHR - timedelta(minutes=1)),
            ]
        )
        for name, alter in (("alt", 200), ("frisch", 20)):
            schluessel = name * 8
            session.add(
                ExternalCache(
                    key=schluessel,
                    service="worldcover",
                    url=f"https://example.org/{name}",
                    status_code=206,
                    content={},
                    sha256="0" * 64,
                    retrieved_at=UHR - timedelta(days=alter),
                    expires_at=UHR + timedelta(days=1),
                )
            )
            datei = bytes_path(settings, "worldcover", schluessel)
            datei.parent.mkdir(parents=True, exist_ok=True)
            datei.write_bytes(b"x")
    archive = export_run.directory(settings)
    for name, tage in (("alt", 31), ("neu", 1)):
        archiv = archive / f"{name}.zip"
        archiv.write_bytes(b"PK")
        stempel = (UHR - timedelta(days=tage)).timestamp()
        os.utime(archiv, (stempel, stempel))

    async with db_session.session_scope() as session:
        assert retention.due(await retention.last_run(session), UHR)
        ergebnis = await retention.run(session, settings, UHR)
    assert ergebnis == retention.RetentionResult(
        logins=2, login_attempts=1, workers=1, cache_entries=1, exports=1, photos=1
    )
    async with db_session.session_scope() as session:
        assert [s.id_hash[0] for s in await session.scalars(select(Session))] == ["c"]
        assert [w.id for w in await session.scalars(select(Worker))] == ["aktiv"]
        assert {c.key for c in await session.scalars(select(ExternalCache))} == {"frisch" * 8}
        assert [p.id for p in await session.scalars(select(Photo))] == [neu.id]
        letzter = await retention.last_run(session)
        protokoll = await session.scalar(
            select(AuditEvent).where(AuditEvent.action == "aufbewahrung.loeschen")
        )
    assert not bytes_path(settings, "worldcover", "alt" * 8).exists()
    assert bytes_path(settings, "worldcover", "frisch" * 8).exists()
    assert not storage.original_path(alt.storage_key).exists()
    assert storage.original_path(neu.storage_key).exists()
    assert sorted(p.stem for p in archive.glob("*.zip")) == ["neu"]
    assert protokoll is not None
    assert protokoll.after is not None
    assert protokoll.after["photos"] == 1
    assert protokoll.after["logins"] == 2
    assert protokoll.after["fristen"]["photos_days"] == 365
    # Der nächste Lauf ist erst einen Tag nach dem letzten fällig.
    assert letzter is not None
    assert not retention.due(letzter, letzter + timedelta(hours=23))
    assert retention.due(letzter, letzter + timedelta(days=1))


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _ergebnisordner(ordner: Path, alter: timedelta | None = None) -> None:
    """Ergebnisordner wie nach einer Strukturanalyse, mit Karten und Kacheln."""
    (ordner / "kacheln" / "rgb").mkdir(parents=True)
    (ordner / "kacheln" / "rgb" / "0_0.webp").write_bytes(b"RIFF")
    (ordner / "strukturkarte.png").write_bytes(PNG)
    (ordner / "clusterkarte.png").write_bytes(PNG)
    (ordner / "projektion.npy").write_bytes(b"\x93NUMPY")
    if alter is not None:
        stempel = (UHR - alter).timestamp()
        os.utime(ordner, (stempel, stempel))


@pytest.mark.db
async def test_fotofrist_loescht_ergebnisdateien_der_auftraege(db: None, tmp_path: Path) -> None:
    """Strukturkarten und Kacheln gehen mit dem Foto, die Datei einer Projektion bleibt."""
    settings = einstellungen(DATA_DIR=str(tmp_path))
    storage = Storage(settings.data_dir)
    person = await konto("frist@example.org", [Role.CONTRIBUTOR])
    eigenes = await projekt("Frist", [person])
    alt = await _foto(eigenes.id, storage, tmp_path / "alt.jpg", timedelta(days=400))
    neu = await _foto(eigenes.id, storage, tmp_path / "neu.jpg", timedelta(days=1))
    auftraege: dict[str, uuid.UUID] = {}
    async with db_session.session_scope() as session:
        await instance_store.update(session, None, {"retention": {"photos_days": 365}})
        for name, foto_id in (
            ("karte", alt.id),
            ("projektion", alt.id),
            ("neu", neu.id),
            ("projekt", None),
        ):
            job = Job(queue=Queue.CPU, kind="structure", photo_id=foto_id, project_id=eigenes.id)
            session.add(job)
            await session.flush()
            auftraege[name] = job.id
        session.add(
            StructureProjection(
                encoder="test",
                file_key=f"ergebnisse/{auftraege['projektion']}/projektion.npy",
                source_photo_id=alt.id,
            )
        )
    ordner = {n: results.result_dir(settings.data_dir, j) for n, j in auftraege.items()}
    for pfad in ordner.values():
        _ergebnisordner(pfad)

    async with db_session.session_scope() as session:
        ergebnis = await retention.run(session, settings, UHR)
    assert ergebnis.photos == 1
    assert not ordner["karte"].exists()
    assert [p.name for p in ordner["projektion"].iterdir()] == ["projektion.npy"]
    assert (ordner["neu"] / "strukturkarte.png").exists()
    assert (ordner["projekt"] / "kacheln" / "rgb" / "0_0.webp").exists()
    async with db_session.session_scope() as session:
        assert set(await session.scalars(select(Job.id))) == {
            auftraege["neu"],
            auftraege["projekt"],
        }
        projektion = await session.scalar(select(StructureProjection))
        assert projektion is not None
        assert projektion.source_photo_id is None


@pytest.mark.db
async def test_verwaiste_ergebnisordner_nach_einem_tag(db: None, tmp_path: Path) -> None:
    """Ergebnisordner ohne Auftrag gehen nach einem Tag, Dateien einer Projektion erst mit ihr."""
    settings = einstellungen(DATA_DIR=str(tmp_path))
    person = await konto("ordner@example.org", [Role.CONTRIBUTOR])
    eigenes = await projekt("Ordner", [person])
    geteilt, verwaist, frisch = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    async with db_session.session_scope() as session:
        job = Job(queue=Queue.CPU, kind="structure", project_id=eigenes.id)
        session.add(job)
        await session.flush()
        vorhanden = job.id
        projektion = StructureProjection(
            encoder="test", file_key=f"ergebnisse/{geteilt}/projektion.npy"
        )
        session.add(projektion)
        await session.flush()
        projektion_id = projektion.id
    ordner = {
        "vorhanden": results.result_dir(settings.data_dir, vorhanden),
        "geteilt": results.result_dir(settings.data_dir, geteilt),
        "verwaist": results.result_dir(settings.data_dir, verwaist),
        "frisch": results.result_dir(settings.data_dir, frisch),
        "fremd": settings.data_dir / "ergebnisse" / "notizen",
    }
    for name, pfad in ordner.items():
        alter = timedelta(hours=2) if name == "frisch" else timedelta(days=2)
        _ergebnisordner(pfad, alter)

    async with db_session.session_scope() as session:
        ergebnis = await retention.run(session, settings, UHR)
    assert ergebnis.orphan_results == 1
    assert not ordner["verwaist"].exists()
    assert [p.name for p in ordner["geteilt"].iterdir()] == ["projektion.npy"]
    for name in ("vorhanden", "frisch", "fremd"):
        assert (ordner[name] / "strukturkarte.png").exists(), name

    async with db_session.session_scope() as session:
        await session.delete(await session.get(StructureProjection, projektion_id))
    stempel = (UHR - timedelta(days=2)).timestamp()
    os.utime(ordner["geteilt"], (stempel, stempel))
    async with db_session.session_scope() as session:
        ergebnis = await retention.run(session, settings, UHR)
    assert ergebnis.orphan_results == 1
    assert not ordner["geteilt"].exists()


@pytest.mark.db
async def test_unbegrenzte_fotofrist_loescht_keine_fotos(db: None, tmp_path: Path) -> None:
    settings = einstellungen(DATA_DIR=str(tmp_path))
    person = await konto("erfassung@example.org", [Role.CONTRIBUTOR])
    eigenes = await projekt("Ohne Frist", [person])
    await _foto(eigenes.id, Storage(settings.data_dir), tmp_path / "x.jpg", timedelta(days=4000))
    async with db_session.session_scope() as session:
        ergebnis = await retention.run(session, settings, UHR)
        assert ergebnis.photos == 0
        assert len((await session.scalars(select(Photo))).all()) == 1


# --- Warteschlange, Worker und Modelle ------------------------------------------------


@pytest.mark.db
async def test_warteschlange_wiederholen_und_abbrechen(db: None) -> None:
    app = baue_app()
    kopf = await sitzung(app, await konto("verwaltung@example.org", [Role.ADMIN]))
    async with db_session.session_scope() as session:
        gescheitert = Job(
            queue=Queue.CPU,
            kind="structure",
            status=JobStatus.FAILED,
            attempts=3,
            error_class="modell",
            error_message="Fehler im Modell",
            finished_at=datetime.now(UTC),
        )
        wartend = Job(queue=Queue.GPU, kind="species")
        session.add_all([gescheitert, wartend, Worker(id="gpu-1", queues=["GPU"], device="cuda")])
        await session.flush()
        gescheitert_id, wartend_id = gescheitert.id, wartend.id
    async with client_fuer(app) as client:
        uebersicht = await client.get("/api/v1/operations/queues", headers=kopf)
        assert uebersicht.status_code == 200, uebersicht.text
        zahlen = {(c["queue"], c["status"]): c["count"] for c in uebersicht.json()["counts"]}
        assert zahlen == {("CPU", "FAILED"): 1, ("GPU", "QUEUED"): 1}
        (worker,) = uebersicht.json()["workers"]
        assert worker["online"] is True
        nur_cpu = await client.get("/api/v1/operations/queues?queue=CPU", headers=kopf)
        assert [j["id"] for j in nur_cpu.json()["jobs"]] == [str(gescheitert_id)]
        neu = await client.post(f"/api/v1/operations/jobs/{gescheitert_id}/retry", headers=kopf)
        assert neu.status_code == 200, neu.text
        assert neu.json()["status"] == "QUEUED"
        assert neu.json()["attempts"] == 0
        assert neu.json()["error_class"] is None
        nochmal = await client.post(f"/api/v1/operations/jobs/{wartend_id}/retry", headers=kopf)
        assert nochmal.status_code == 409
        ab = await client.post(f"/api/v1/operations/jobs/{wartend_id}/cancel", headers=kopf)
        assert ab.json()["status"] == "CANCELLED"
    async with db_session.session_scope() as session:
        aktionen = sorted((await session.scalars(select(AuditEvent.action))).all())
    assert aktionen == ["auftrag.abbrechen", "auftrag.wiederholen"]


def test_modellsperre_je_modell_zusammengefasst(tmp_path: Path) -> None:
    datei = tmp_path / "modelle.lock"
    datei.write_text(
        "# Kopf\n"
        "a\tartbestimmung\torg/a\tr1\tconfig.json\t0\t10\tMIT\toffen\n"
        "a\tartbestimmung\torg/a\tr1\tmodel.safetensors\t0\t90\tMIT\toffen\n"
        "b\tstrukturanalyse\torg/b\tr2\tmodel.safetensors\t0\t5\tDINOv3-License\ttoken\n",
        encoding="utf-8",
    )
    modelle = {m.name: m for m in locked_models(datei)}
    assert modelle["a"].files == 2
    assert modelle["a"].bytes == 100
    assert modelle["b"].access == "token"
    assert locked_models(tmp_path / "fehlt.lock") == []


@pytest.mark.db
async def test_fassung_wechseln_mit_audit_und_nachtest(db: None) -> None:
    app = baue_app()
    kopf = await sitzung(app, await konto("verwaltung@example.org", [Role.ADMIN]))
    async with db_session.session_scope() as session:
        erste = ModelRegistry(
            task="species",
            name="bioclip-2",
            source="imageomics/bioclip-2",
            revision="r1",
            license="MIT",
            config={"temperature": 1.4, "conformal_scores": [0.2, 0.5]},
            config_version=1,
            active=False,
        )
        zweite = ModelRegistry(
            task="species",
            name="bioclip-2",
            source="imageomics/bioclip-2",
            revision="r1",
            license="MIT",
            config={"temperature": 1.1, "conformal_scores": [0.3]},
            config_version=2,
            active=True,
        )
        session.add_all([erste, zweite])
        await session.flush()
        erste_id = erste.id
    async with client_fuer(app) as client:
        uebersicht = await client.get("/api/v1/operations/models", headers=kopf)
        assert uebersicht.status_code == 200, uebersicht.text
        daten = uebersicht.json()
        assert {m["name"] for m in daten["models"]} >= {"bioclip-2", "qwen3-4b-instruct-q4km"}
        assert [r["config_version"] for r in daten["registry"]] == [2, 1]
        assert daten["registry"][0]["temperature"] == 1.1
        assert daten["review"]["conformal_level"] == 0.9
        ohne_grund = await client.post(
            f"/api/v1/operations/models/{erste_id}/activate", headers=kopf, json={"reason": ""}
        )
        assert ohne_grund.status_code == 422
        wechsel = await client.post(
            f"/api/v1/operations/models/{erste_id}/activate",
            headers=kopf,
            json={"reason": "Rückkehr zur ersten Kalibrierung"},
        )
        assert wechsel.status_code == 200, wechsel.text
        assert wechsel.json()["entry"]["active"] is True
        assert wechsel.json()["retest"]["dataset"] == "pflanzen-de-2026"
        assert "--ablauf artbestimmung" in wechsel.json()["retest"]["command"]
    async with db_session.session_scope() as session:
        aktiv = (
            await session.scalars(select(ModelRegistry.config_version).where(ModelRegistry.active))
        ).all()
        eintrag = await session.scalar(
            select(AuditEvent).where(AuditEvent.action == "modell.wechseln")
        )
    assert aktiv == [1]
    assert eintrag is not None
    assert eintrag.after == {
        "aktiv": str(erste_id),
        "fassung": 1,
        "grund": "Rückkehr zur ersten Kalibrierung",
    }


@pytest.mark.db
async def test_systemstatus(db: None, tmp_path: Path) -> None:
    app = baue_app(einstellungen(DATA_DIR=str(tmp_path)))
    kopf = await sitzung(app, await konto("verwaltung@example.org", [Role.ADMIN]))
    async with client_fuer(app) as client:
        antwort = await client.get("/api/v1/operations/system", headers=kopf)
    assert antwort.status_code == 200, antwort.text
    daten = antwort.json()
    assert daten["version"]
    assert daten["database"]["reachable"] is True
    assert daten["database"]["server_version"]
    assert daten["database"]["size_bytes"] > 0
    assert daten["disk"]["total_bytes"] > daten["disk"]["free_bytes"] > 0


# --- GPU-Kosten und Budget ----------------------------------------------------------


@pytest.mark.db
async def test_gpu_kosten_und_budget_aus_der_verwaltung(db: None) -> None:
    app = baue_app(einstellungen(GPU_PROVIDER="simulator", GPU_PRICE_EUR_HOUR="0.9"))
    kopf = await sitzung(app, await konto("verwaltung@example.org", [Role.ADMIN, Role.CONTRIBUTOR]))
    eigenes = await projekt("Kronen", [])
    jetzt = datetime.now(UTC)
    async with db_session.session_scope() as session:
        session.add(
            GpuSession(
                provider="simulator",
                instance="sim",
                state=GpuState.STOPPED,
                reason="manuell",
                requested_at=jetzt - timedelta(hours=3),
                ready_at=jetzt - timedelta(hours=3) + timedelta(seconds=40),
                stopped_at=jetzt - timedelta(hours=1),
                price_eur_hour=0.9,
                cost_eur=1.8,
            )
        )
        session.add(
            Job(
                queue=Queue.GPU,
                kind="species",
                status=JobStatus.SUCCEEDED,
                project_id=eigenes.id,
                gpu_seconds=1200,
                cost_eur=0.3,
            )
        )
    async with client_fuer(app) as client:
        kosten = await client.get("/api/v1/operations/gpu/costs", headers=kopf)
        assert kosten.status_code == 200, kosten.text
        daten = kosten.json()
        assert sum(m["cost_eur"] for m in daten["months"]) == pytest.approx(1.8)
        assert daten["projects"][0]["name"] == "Kronen"
        assert daten["projects"][0]["cost_eur"] == pytest.approx(0.3)
        assert daten["jobs"][0]["gpu_seconds"] == 1200
        assert daten["history"][0]["cold_start_seconds"] == pytest.approx(40)
        gesperrt = await client.put(
            "/api/v1/operations/gpu/budget", headers=kopf, json={"limit_eur": 1.0}
        )
        assert gesperrt.json()["budget"]["level"] == "ueberschritten"
        assert gesperrt.json()["budget_override"] is True
        start = await client.post("/api/v1/operations/gpu/start", headers=kopf)
        assert start.status_code == 409
        assert start.json()["error"]["code"] == "gpu_budget"
        anzeige = (await client.get("/api/v1/interface/gpu", headers=kopf)).json()
        assert anzeige["state"] == "gesperrt"
        zurueck = await client.put("/api/v1/operations/gpu/budget", headers=kopf, json={})
        assert zurueck.json()["budget"]["limit_eur"] == 30.0
        assert zurueck.json()["budget_override"] is False


@pytest.mark.db
async def test_kosten_der_laufenden_sitzung_vorlaeufig_verteilt(db: None) -> None:
    app = baue_app(einstellungen(GPU_PROVIDER="simulator", GPU_PRICE_EUR_HOUR="1.2"))
    kopf = await sitzung(app, await konto("verwaltung@example.org", [Role.ADMIN, Role.CONTRIBUTOR]))
    wiese = await projekt("Wiese", [])
    jetzt = datetime.now(UTC)
    beginn = jetzt - timedelta(minutes=30)
    async with db_session.session_scope() as session:
        session.add(
            GpuSession(
                provider="simulator",
                instance="sim",
                state=GpuState.READY,
                reason="bedarf",
                requested_at=beginn,
                ready_at=beginn + timedelta(seconds=40),
                price_eur_hour=1.2,
            )
        )
        for sekunden, projekt_id in ((30.0, wiese.id), (10.0, None)):
            session.add(
                Job(
                    queue=Queue.GPU,
                    kind="species",
                    status=JobStatus.SUCCEEDED,
                    project_id=projekt_id,
                    started_at=beginn + timedelta(minutes=5),
                    gpu_seconds=sekunden,
                )
            )
    async with client_fuer(app) as client:
        daten = (await client.get("/api/v1/operations/gpu/costs", headers=kopf)).json()
    # Eine halbe Stunde zu 1,20 € je Stunde, verteilt im Verhältnis 3 zu 1
    assert daten["provisional"] is True
    assert [p["name"] for p in daten["projects"]] == ["Wiese", None]
    assert daten["projects"][0]["cost_eur"] == pytest.approx(0.45, abs=0.01)
    assert daten["projects"][1]["cost_eur"] == pytest.approx(0.15, abs=0.01)
    assert [j["gpu_seconds"] for j in daten["jobs"]] == [30.0, 10.0]
    assert all(j["provisional"] for j in daten["jobs"])


# --- Konten, Schlüssel und Protokoll ------------------------------------------------


@pytest.mark.db
async def test_konten_rollen_und_sperre(db: None) -> None:
    app = baue_app()
    admin = await konto("verwaltung@example.org", [Role.ADMIN])
    kopf = await sitzung(app, admin)
    async with client_fuer(app) as client:
        neu = await client.post(
            "/api/v1/admin/accounts",
            headers=kopf,
            json={
                "email": "Neu@Example.org",
                "display_name": "Neue Person",
                "role": "REVIEWER",
                "password": "startpasswort-geheim",
            },
        )
        assert neu.status_code == 201, neu.text
        assert "password" not in neu.text
        assert neu.json()["email"] == "neu@example.org"
        assert neu.json()["role"] == "REVIEWER"
        doppelt = await client.post(
            "/api/v1/admin/accounts",
            headers=kopf,
            json={
                "email": "neu@example.org",
                "display_name": "Noch mal",
                "role": "CONTRIBUTOR",
                "password": "startpasswort-geheim",
            },
        )
        assert doppelt.status_code == 409
        kennung = neu.json()["id"]
    async with db_session.session_scope() as session:
        person = await session.get(Account, kennung)
        assert person is not None
    kopf_person = await sitzung(app, person)
    async with client_fuer(app) as client:
        selbst = await client.patch(
            f"/api/v1/admin/accounts/{admin.id}", headers=kopf, json={"active": False}
        )
        assert selbst.status_code == 409
        herab = await client.patch(
            f"/api/v1/admin/accounts/{admin.id}", headers=kopf, json={"role": "MANAGER"}
        )
        assert herab.status_code == 409
        rolle = await client.patch(
            f"/api/v1/admin/accounts/{kennung}", headers=kopf, json={"role": "MANAGER"}
        )
        assert rolle.json()["role"] == "MANAGER"
        assert rolle.json()["sessions"] == 1
        gesperrt = await client.patch(
            f"/api/v1/admin/accounts/{kennung}",
            headers=kopf,
            json={"active": False, "password": "anderes-passwort-lang"},
        )
        assert gesperrt.json()["active"] is False
        assert gesperrt.json()["sessions"] == 0
        ausgesperrt = await client.get("/api/v1/projects", headers=kopf_person)
        assert ausgesperrt.status_code == 401
        liste = await client.get("/api/v1/admin/accounts", headers=kopf)
        assert [a["email"] for a in liste.json()] == ["neu@example.org", "verwaltung@example.org"]
    async with db_session.session_scope() as session:
        eintraege = (await session.scalars(select(AuditEvent).order_by(AuditEvent.id))).all()
    aktionen = [e.action for e in eintraege]
    assert aktionen == ["konto.anlegen", "konto.rollen", "konto.sperren", "konto.aendern"]
    assert all("startpasswort" not in str(e.after) for e in eintraege)
    # Das Protokoll nennt nur, dass ein Passwort gesetzt wurde, geschwärzt wie jedes Passwort.
    assert eintraege[-1].after == {"aktiv": False, "passwort": "[geschwärzt]"}


@pytest.mark.db
async def test_schluessel_der_instanz_widerrufen(db: None) -> None:
    app = baue_app()
    kopf = await sitzung(app, await konto("verwaltung@example.org", [Role.ADMIN]))
    person = await konto("api@example.org", [Role.CONTRIBUTOR])
    eigenes = await projekt("Schnittstelle", [person])
    kopf_person = await sitzung(app, person)
    async with client_fuer(app) as client:
        angelegt = await client.post(
            "/api/v1/api-keys",
            headers=kopf_person,
            json={"name": "Auswertung", "project_ids": [str(eigenes.id)], "scopes": ["lesen"]},
        )
        assert angelegt.status_code == 201, angelegt.text
        geheim = angelegt.json()["secret"]
        liste = await client.get("/api/v1/admin/api-keys", headers=kopf)
        (eintrag,) = liste.json()
        assert eintrag["account_email"] == "api@example.org"
        assert geheim not in liste.text
        assert (
            await client.get("/api/v1/projects", headers={"X-Api-Key": geheim})
        ).status_code == 200
        weg = await client.delete(f"/api/v1/admin/api-keys/{eintrag['id']}", headers=kopf)
        assert weg.status_code == 204
        assert (
            await client.get("/api/v1/projects", headers={"X-Api-Key": geheim})
        ).status_code == 401


@pytest.mark.db
async def test_protokoll_mit_filtern_und_csv(db: None) -> None:
    app = baue_app()
    kopf = await sitzung(app, await konto("verwaltung@example.org", [Role.ADMIN]))
    async with client_fuer(app) as client:
        await client.patch(
            "/api/v1/admin/settings", headers=kopf, json={"banner_text": "=SUMME(A1:A2)"}
        )
        await client.patch("/api/v1/admin/settings", headers=kopf, json={"instance_name": "Aue"})
        await client.put("/api/v1/operations/offline", headers=kopf, json={"offline": True})
        alle = await client.get("/api/v1/admin/audit", headers=kopf)
        assert alle.status_code == 200, alle.text
        assert [e["action"] for e in alle.json()["events"]] == [
            "dienst.schalten",
            "einstellungen.aendern",
            "einstellungen.aendern",
        ]
        assert alle.json()["actions"] == ["dienst.schalten", "einstellungen.aendern"]
        assert alle.json()["next_before"] is None
        gefiltert = await client.get(
            "/api/v1/admin/audit?action=einstellungen.aendern&actor=verwaltung", headers=kopf
        )
        assert len(gefiltert.json()["events"]) == 2
        niemand = await client.get("/api/v1/admin/audit?actor=fremd", headers=kopf)
        assert niemand.json()["events"] == []
        zu_gross = await client.get(f"/api/v1/admin/audit?before={2**63}", headers=kopf)
        assert zu_gross.status_code == 422
        assert zu_gross.json()["error"]["fields"] == ["before"]
        datei = await client.get(
            "/api/v1/admin/audit.csv?action=einstellungen.aendern", headers=kopf
        )
    assert datei.status_code == 200
    assert datei.headers["content-type"].startswith("text/csv")
    zeilen = list(csv.reader(io.StringIO(datei.text)))
    assert zeilen[0] == [
        "id",
        "zeit",
        "wer",
        "aktion",
        "objektart",
        "objekt",
        "vorher",
        "nachher",
        "anfrage",
    ]
    assert len(zeilen) == 3
    assert zeilen[1][7] == '{"banner_text":"=SUMME(A1:A2)"}'
    assert zeilen[1][2] == "verwaltung@example.org"


def test_tabellenzellen_ohne_formeln() -> None:
    from feldblick.spreadsheet import cell

    assert cell("=1+1") == "'=1+1"
    assert cell("-3") == "'-3"
    assert cell({"a": 1}) == '{"a":1}'
    assert cell(None) == ""


@pytest.mark.db
async def test_verwaiste_dateien_nach_einem_tag(db: None, tmp_path: Path) -> None:
    """Ein abgebrochener Upload hinterlässt Dateien ohne Foto, die Aufbewahrung räumt sie ab."""
    settings = einstellungen(DATA_DIR=str(tmp_path))
    storage = Storage(settings.data_dir)
    person = await konto("ablage@example.org", [Role.CONTRIBUTOR])
    eigenes = await projekt("Ablage", [person])
    genutzt = await _foto(eigenes.id, storage, tmp_path / "a.jpg", timedelta(days=1))
    (tmp_path / "b.jpg").write_bytes(os.urandom(64))
    verwaist = storage.store_original(tmp_path / "b.jpg")
    storage.derived_path(verwaist, "klein.webp").parent.mkdir(parents=True)
    storage.derived_path(verwaist, "klein.webp").write_bytes(b"x")
    (tmp_path / "c.jpg").write_bytes(os.urandom(64))
    frisch = storage.store_original(tmp_path / "c.jpg")
    zwischen = storage.new_temp()
    alt = (UHR - timedelta(days=2)).timestamp()
    for pfad in (
        storage.original_path(genutzt.storage_key),
        storage.original_path(verwaist),
        storage.derived_dir(verwaist),
        zwischen,
    ):
        os.utime(pfad, (alt, alt))
    neu = (UHR - timedelta(hours=2)).timestamp()
    os.utime(storage.original_path(frisch), (neu, neu))

    async with db_session.session_scope() as session:
        ergebnis = await retention.run(session, settings, UHR)
    assert ergebnis.orphan_files == 1
    assert ergebnis.photos == 0
    assert storage.original_path(genutzt.storage_key).exists()
    assert not storage.original_path(verwaist).exists()
    assert not storage.derived_dir(verwaist).exists()
    # Jünger als ein Tag bleibt, der Upload kann noch laufen.
    assert storage.original_path(frisch).exists()
    assert not zwischen.exists()

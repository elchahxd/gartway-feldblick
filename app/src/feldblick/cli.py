"""Kommandozeile von Feldblick."""

from __future__ import annotations

import asyncio
import os
import secrets
import sys
from collections.abc import Awaitable, Callable
from typing import Annotated

import typer

from feldblick import __version__
from feldblick.config import hash_token, load_or_exit

# Fehlerausgaben ohne lokale Variablen, damit keine Geheimnisse ins Protokoll gelangen.
app = typer.Typer(
    help="Feldblick auf der Kommandozeile",
    no_args_is_help=True,
    pretty_exceptions_show_locals=False,
)
worker_app = typer.Typer(help="Analyse-Worker", no_args_is_help=True)
konto_app = typer.Typer(help="Konten verwalten", no_args_is_help=True)
db_app = typer.Typer(help="Datenbank", no_args_is_help=True)
kandidaten_app = typer.Typer(help="Kandidatenlisten der Artbestimmung", no_args_is_help=True)
geodaten_app = typer.Typer(help="Geodaten für den Lebensraumkontext", no_args_is_help=True)
pruefsaetze_app = typer.Typer(help="Prüfsätze mit Herkunft", no_args_is_help=True)
validierung_app = typer.Typer(help="Validierungsläufe und Kennzahlen", no_args_is_help=True)
reifegrad_app = typer.Typer(help="Reifegrad je Arbeitsablauf", no_args_is_help=True)
demo_app = typer.Typer(help="Demo mit Fotos aus offenen Quellen", no_args_is_help=True)
sicherung_app = typer.Typer(help="Sicherungen vermerken", no_args_is_help=True)
ableitungen_app = typer.Typer(help="Abgeleitete Dateien der Fotos", no_args_is_help=True)
originale_app = typer.Typer(help="Abgelegte Originale der Fotos", no_args_is_help=True)
freigaben_app = typer.Typer(help="Öffentliche Freigaben", no_args_is_help=True)
demo_paket_app = typer.Typer(
    help="Demo-Pakete mit vorberechneten Ergebnissen", no_args_is_help=True
)
app.add_typer(worker_app, name="worker")
app.add_typer(kandidaten_app, name="kandidaten")
app.add_typer(geodaten_app, name="geodaten")
app.add_typer(pruefsaetze_app, name="pruefsaetze")
# Einzahl als Kurzform, etwa `feldblick pruefsatz labels-uebernehmen`.
app.add_typer(pruefsaetze_app, name="pruefsatz", hidden=True)
app.add_typer(validierung_app, name="validierung")
app.add_typer(reifegrad_app, name="reifegrad")
app.add_typer(konto_app, name="konto")
app.add_typer(db_app, name="db")
app.add_typer(demo_app, name="demo")
app.add_typer(sicherung_app, name="sicherung")
app.add_typer(ableitungen_app, name="ableitungen")
app.add_typer(originale_app, name="originale")
app.add_typer(freigaben_app, name="freigaben")
app.add_typer(demo_paket_app, name="demo-paket")


def _run[T](factory: Callable[[], Awaitable[T]]) -> T:
    from feldblick.db import session as db_session

    settings = load_or_exit()

    async def runner() -> T:
        db_session.configure(settings.database_url.get_secret_value(), pool_size=2)
        try:
            return await factory()
        finally:
            await db_session.dispose()

    return asyncio.run(runner())


@app.callback()
def hauptbefehl() -> None:
    """Feldblick auf der Kommandozeile."""


@app.command("pruefen")
def pruefen() -> None:
    """Prüft eine laufende Instanz und nennt bei Lücken den nächsten Schritt."""
    import httpx
    from sqlalchemy.exc import SQLAlchemyError

    from feldblick import selfcheck
    from feldblick.db.session import session_scope

    settings = load_or_exit()

    async def work() -> list[selfcheck.Check]:
        try:
            async with session_scope() as session:
                checks = await selfcheck.database_checks(session, settings)
        except (OSError, SQLAlchemyError):
            checks = [selfcheck.Check("Datenbank", selfcheck.Outcome.FAILED, "nicht erreichbar")]
        async with httpx.AsyncClient() as client:
            checks.append(await selfcheck.language_model_check(settings, client))
        return checks

    checks = _run(work)
    breite = max(len(c.name) for c in checks)
    for c in checks:
        typer.echo(f"{c.name:<{breite}}  {c.outcome.value:<10}  {c.detail}")
    if selfcheck.failed(checks):
        raise typer.Exit(1)


@app.command("version")
def version() -> None:
    """Gibt die Version aus."""
    typer.echo(__version__)


@app.command("server")
def server(
    host: Annotated[str, typer.Option(help="Adresse, an der der Server lauscht")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port")] = 8000,
) -> None:
    """Startet Oberfläche und Schnittstelle."""
    import uvicorn

    from feldblick.logs import configure_logging
    from feldblick.server.app import create_app
    from feldblick.server.proxy import trusted_proxies

    settings = load_or_exit()
    configure_logging(settings.log_level)
    uvicorn.run(
        create_app(settings),
        host=host,
        port=port,
        proxy_headers=True,
        forwarded_allow_ips=trusted_proxies(os.environ),
        log_config=None,
    )


@app.command("start")
def start(
    host: Annotated[str, typer.Option(help="Adresse, an der der Server lauscht")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port")] = 8000,
    warten: Annotated[int, typer.Option(help="Sekunden, die auf die Datenbank gewartet wird")] = 60,
) -> None:
    """Prüft die Konfiguration, wartet auf die Datenbank, migriert und startet den Server."""
    import uvicorn

    from feldblick.db import migrate
    from feldblick.db import session as db_session
    from feldblick.logs import configure_logging
    from feldblick.server.app import create_app
    from feldblick.server.proxy import trusted_proxies

    settings = load_or_exit()
    configure_logging(settings.log_level)
    url = settings.database_url.get_secret_value()

    async def erreichbar() -> tuple[bool, str | None]:
        db_session.configure(url, pool_size=1)
        try:
            for _ in range(max(1, warten // 2)):
                if await db_session.ping():
                    return True, await db_session.schema_revision()
                await asyncio.sleep(2)
            return False, None
        finally:
            await db_session.dispose()

    ok, revision = asyncio.run(erreichbar())
    if not ok:
        typer.echo("Die Datenbank ist nicht erreichbar.", err=True)
        raise typer.Exit(1)
    if migrate.upgrade_unless_newer(url, revision):
        typer.echo("Die Datenbank ist auf dem neuesten Stand.")
    else:
        typer.echo(
            f"Die Datenbank trägt das Schema {revision} einer neueren Version. "
            "Diese Version läuft ohne Migration darauf weiter.",
            err=True,
        )
    uvicorn.run(
        create_app(settings),
        host=host,
        port=port,
        proxy_headers=True,
        forwarded_allow_ips=trusted_proxies(os.environ),
        log_config=None,
    )


@app.command("geheimnisse")
def geheimnisse_anlegen(
    ziel: Annotated[str, typer.Option(help="Ordner für die Geheimnisse")] = "/geheim",
    host: Annotated[str, typer.Option(help="Host der Datenbank")] = "db",
    datenbank: Annotated[str, typer.Option(help="Name der Datenbank")] = "feldblick",
) -> None:
    """Legt fehlende Geheimnisse als Dateien an, vorhandene bleiben unverändert."""
    from pathlib import Path

    from feldblick import geheimnisse

    neu = geheimnisse.create(Path(ziel), host=host, database=datenbank)
    if neu:
        typer.echo(f"Neu angelegt in {ziel}: {', '.join(neu)}.")
    else:
        typer.echo(f"Alle Geheimnisse liegen bereits in {ziel}.")


@app.command("kosten")
def kosten_rechnen(
    annahmen: Annotated[
        str,
        typer.Option(
            help="TOML-Datei mit Preisen und Messwerten, Vorlage deploy/kosten.beispiel.toml"
        ),
    ],
) -> None:
    """Kosten im Monat für GPU nach Bedarf gegen Dauerbetrieb aus eingetragenen Preisen."""
    from pathlib import Path

    from feldblick import kosten

    try:
        werte = kosten.Annahmen.lesen(Path(annahmen))
    except kosten.FehlendeWerteError as fehler:
        typer.echo(f"{fehler} Die Übersicht rechnet nur mit eingetragenen Werten.", err=True)
        raise typer.Exit(2) from None
    typer.echo(kosten.bericht(werte))


@worker_app.command("token")
def worker_token() -> None:
    """Erzeugt ein Worker-Token und seinen Hash für WORKER_TOKENS."""
    token = "fbw_" + secrets.token_urlsafe(32)
    typer.echo(f"Token für den Worker (nur einmal sichtbar): {token}")
    typer.echo(f"Eintrag für WORKER_TOKENS: {hash_token(token)}")


@db_app.command("migrieren")
def db_migrieren() -> None:
    """Führt alle Migrationen aus."""
    from feldblick.db import migrate

    settings = load_or_exit()
    migrate.upgrade(settings.database_url.get_secret_value())
    typer.echo("Die Datenbank ist auf dem neuesten Stand.")


@konto_app.command("anlegen")
def konto_anlegen(
    email: Annotated[str, typer.Option("--email", help="E-Mail-Adresse des Kontos")],
    rolle: Annotated[
        str,
        typer.Option("--rolle", help="erfassung, begutachtung, projektleitung oder administration"),
    ],
    name: Annotated[str, typer.Option("--name", help="Anzeigename")] = "",
) -> None:
    """Legt ein lokales Konto an. Das Passwort kommt aus FELDBLICK_PASSWORT oder der Eingabe."""
    from feldblick import audit
    from feldblick.accounts import create_account, parse_role
    from feldblick.db.session import session_scope

    try:
        role = parse_role(rolle)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from None
    password = os.environ.get("FELDBLICK_PASSWORT") or typer.prompt(
        "Passwort", hide_input=True, confirmation_prompt="Passwort wiederholen"
    )

    async def work() -> str:
        async with session_scope() as session:
            account = await create_account(session, email, name, password, role)
            await audit.record(
                session,
                actor=None,
                actor_label="Kommandozeile",
                action=audit.ACCOUNT_CREATE,
                object_type="account",
                object_id=account.id,
                after={"rolle": role.value},
            )
            return account.email

    try:
        address = _run(work)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from None
    typer.echo(f"Das Konto {address} ist angelegt.")


@kandidaten_app.command("bauen")
def kandidaten_bauen(
    groesse: Annotated[
        int | None,
        typer.Option(min=10, max=20000, help="Zahl der Arten, ohne Angabe die der Gruppe"),
    ] = None,
    gruppe: Annotated[
        str,
        typer.Option(help="Artengruppe: gefaesspflanzen, bestaeuber, pilze oder moose"),
    ] = "gefaesspflanzen",
    ziel: Annotated[str, typer.Option(help="Ordner der Listen")] = "daten/kandidaten",
) -> None:
    """Baut die Liste der häufigsten Arten einer Gruppe in Deutschland aus der GBIF-API."""
    from pathlib import Path

    from feldblick.taxa import candidates

    definition = candidates.GROUPS.get(gruppe)
    if definition is None:
        typer.echo(f"Unbekannte Artengruppe {gruppe}.", err=True)
        raise typer.Exit(2)
    manifest = asyncio.run(
        candidates.build(Path(ziel), size=groesse or definition.size, group=gruppe)
    )
    typer.echo(f"{manifest['size']} Arten in {ziel}/{manifest['id']} geschrieben.")


@kandidaten_app.command("laden")
def kandidaten_laden(
    ordner: Annotated[list[str], typer.Argument(help="Ordner mit liste.json und manifest.json")],
) -> None:
    """Übernimmt eine oder mehrere Kandidatenlisten in die Datenbank."""
    from pathlib import Path

    from feldblick.config import get_settings
    from feldblick.db import session as db_session
    from feldblick.taxa import candidates

    async def work() -> list[tuple[str, int]]:
        loaded = []
        for folder in ordner:
            async with db_session.session_scope() as db:
                liste = await candidates.load(db, Path(folder), get_settings().data_dir)
                loaded.append((liste.slug, liste.size))
        return loaded

    for slug, size in _run(work):
        typer.echo(f"{slug}: {size} Arten geladen.")


@pruefsaetze_app.command("bauen")
def pruefsaetze_bauen(
    satz: Annotated[list[str] | None, typer.Option(help="Kennung eines Satzes")] = None,
    alle: Annotated[bool, typer.Option(help="Alle Sätze in fester Reihenfolge")] = False,
    daten: Annotated[
        str, typer.Option(help="Datenverzeichnis der Bilder")
    ] = "~/feldblick-daten/pruefsaetze",
) -> None:
    """Baut Prüfsätze mit Manifest und Datenblatt. Setzt nach Abbrüchen fort."""
    from pathlib import Path

    from feldblick.validation import build

    slugs = list(build.SETS) if alle else list(satz or [])
    unknown = sorted(set(slugs) - set(build.SETS))
    if not slugs or unknown:
        typer.echo(f"Bekannte Sätze: {', '.join(build.SETS)}", err=True)
        raise typer.Exit(2)
    built = asyncio.run(build.build(slugs, Path(daten).expanduser(), Path.cwd()))
    for manifest in built:
        typer.echo(f"{manifest.slug}: {len(manifest.entries)} Einträge")


@pruefsaetze_app.command("holen")
def pruefsaetze_holen(
    satz: Annotated[list[str] | None, typer.Option(help="Kennung eines Satzes")] = None,
    alle: Annotated[bool, typer.Option(help="Alle Sätze mit Bildern")] = False,
    daten: Annotated[
        str, typer.Option(help="Datenverzeichnis der Bilder")
    ] = "~/feldblick-daten/pruefsaetze",
) -> None:
    """Lädt die Bilder der Sätze genau nach den Manifesten im Repository, mit Prüfsumme."""
    from pathlib import Path

    from feldblick.validation import build, holen

    slugs = list(build.SETS) if alle else list(satz or [])
    unknown = sorted(set(slugs) - set(build.SETS))
    if not slugs or unknown:
        typer.echo(f"Bekannte Sätze: {', '.join(build.SETS)}", err=True)
        raise typer.Exit(2)
    ziel = Path(daten).expanduser()
    fehlend = 0
    for slug in slugs:
        manifest = Path.cwd() / "daten" / "pruefsaetze" / slug / "manifest.json"
        ergebnis = asyncio.run(holen.holen(manifest, ziel))
        fehlend += len(ergebnis.fehlend)
        typer.echo(
            f"{slug}: {ergebnis.vorhanden} vorhanden, {ergebnis.geladen} geladen, "
            f"{len(ergebnis.fehlend)} fehlen"
        )
    if fehlend:
        typer.echo(
            "Fehlende Dateien sind an der Quelle nicht mehr abrufbar oder haben eine andere "
            "Prüfsumme. Der Satz lässt sich dann nur mit `pruefsaetze bauen` neu zusammenstellen.",
            err=True,
        )
        raise typer.Exit(1)


@pruefsaetze_app.command("begutachtung")
def pruefsaetze_begutachtung(
    projekt: Annotated[str, typer.Option(help="Kennung des Projekts")],
    ziel: Annotated[str, typer.Option(help="Ordner für das Manifest")] = ".",
) -> None:
    """Schreibt den Begutachtungs-Prüfsatz eines Projekts als Manifest."""
    import uuid
    from pathlib import Path

    from feldblick.db import session as db_session
    from feldblick.validation.sets import review

    async def work() -> int:
        async with db_session.session_scope() as db:
            built = await review.export(db, uuid.UUID(projekt), Path(ziel))
            return len(built.entries)

    typer.echo(f"{_run(work)} Einträge geschrieben.")


@pruefsaetze_app.command("laden")
def pruefsaetze_laden(
    manifest: Annotated[str, typer.Argument(help="Pfad des Manifests")],
) -> None:
    """Übernimmt ein Manifest als Prüfsatz in die Datenbank."""
    from pathlib import Path

    from feldblick.db import session as db_session
    from feldblick.validation import build

    async def work() -> int:
        async with db_session.session_scope() as db:
            dataset = await build.load(db, Path(manifest))
            return dataset.item_count

    typer.echo(f"{_run(work)} Einträge geladen.")


@pruefsaetze_app.command("labels-uebernehmen")
def pruefsaetze_labels_uebernehmen(
    datei: Annotated[str, typer.Argument(help="CSV des Sichtungsbogens")],
    durch: Annotated[str, typer.Option(help="Wer gesichtet hat, erscheint als Herkunft")],
    satz: Annotated[str, typer.Option(help="Kennung des Prüfsatzes")] = "aufnahmearten",
    datum: Annotated[
        str | None, typer.Option(help="Tag der Sichtung als JJJJ-MM-TT, Standard heute")
    ] = None,
    konfig: Annotated[
        str, typer.Option(help="Konfiguration des neuen Laufs")
    ] = "config/validierung/cpu.yaml",
    ungueltige_auslassen: Annotated[
        bool, typer.Option(help="Gültige Zeilen übernehmen, auch wenn andere ungültig sind")
    ] = False,
    lauf: Annotated[
        bool, typer.Option(help="Prüfsatz laden und den Lauf der Bildzuordnung neu anlegen")
    ] = True,
) -> None:
    """Übernimmt die Sichtung der Aufnahmearten aus dem Sichtungsbogen. Gesichtete Labels
    gelten danach nicht mehr als vorläufig, das Manifest erhält eine neue Fassung."""
    from datetime import UTC, datetime
    from pathlib import Path

    from feldblick.validation import build, commands, datasheets, sichtung
    from feldblick.validation import manifest as manifest_module

    if not durch.strip():
        raise typer.BadParameter("Bitte angeben, wer gesichtet hat.", param_hint="--durch")
    repo = Path.cwd()
    path = sichtung.manifest_path(repo, satz)
    if not path.exists():
        typer.echo(f"Manifest {path} fehlt.", err=True)
        raise typer.Exit(2)
    current = manifest_module.read(path)
    reading = sichtung.read_csv(
        Path(datei).read_text(encoding="utf-8"), {e.id for e in current.entries}
    )
    for problem in reading.problems:
        typer.echo(problem, err=True)
    if reading.problems and not (ungueltige_auslassen and reading.changes):
        typer.echo(
            f"{len(reading.problems)} ungültige Zeilen, nichts übernommen. Mit "
            "--ungueltige-auslassen werden die gültigen übernommen.",
            err=True,
        )
        raise typer.Exit(1)
    if not reading.changes:
        typer.echo("Die Datei enthält keine gesichteten Einträge.", err=True)
        raise typer.Exit(1)
    when = (
        datetime.fromisoformat(datum).replace(tzinfo=UTC)
        if datum
        else datetime.now(UTC).replace(microsecond=0)
    )
    try:
        applied = sichtung.apply(current, reading.changes, durch, when)
    except ValueError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(2) from error
    manifest_module.write(applied.manifest, path.parent)
    sheet = repo / "docs" / "validierung" / "pruefsaetze" / f"{satz}.md"
    sheet.write_text(datasheets.render(applied.manifest), encoding="utf-8")
    typer.echo(
        f"{sichtung.labels(applied.sighted)} gesichtet, {applied.changed} geändert, "
        f"{applied.open} noch vorläufig. Manifest {path} in Fassung "
        f"{applied.manifest.built_at:%Y%m%d}."
    )
    if not lauf:
        return
    from feldblick.db import session as db_session

    settings = load_or_exit()

    async def work() -> str:
        async with db_session.session_scope() as db:
            await build.load(db, path)
        return await commands.run(
            settings,
            slug=satz,
            version=applied.manifest.built_at.strftime("%Y%m%d"),
            workflow="bildzuordnung",
            config_path=Path(konfig),
            simulator=False,
            wait=False,
            report_dir=None,
        )

    typer.echo(_run(work))


@validierung_app.command("run")
def validierung_run(
    pruefsatz: Annotated[str, typer.Option(help="Kennung des Prüfsatzes")],
    ablauf: Annotated[str, typer.Option(help="Arbeitsablauf, etwa artbestimmung")],
    konfig: Annotated[str, typer.Option(help="Konfiguration als YAML")],
    version: Annotated[str | None, typer.Option(help="Version des Prüfsatzes")] = None,
    simulator: Annotated[
        bool, typer.Option(help="Lauf gegen den Simulator, die Aufträge tragen die Wahrheit")
    ] = False,
    warten: Annotated[bool, typer.Option(help="Auf das Ende des Laufs warten")] = False,
    bericht: Annotated[
        str | None, typer.Option(help="Bericht nach dem Ende hierhin kopieren")
    ] = None,
) -> None:
    """Legt einen Validierungslauf als Auftrag an. Worker führen ihn aus."""
    from pathlib import Path

    from feldblick.validation import commands

    if ablauf not in commands.WORKFLOWS:
        raise typer.BadParameter(f"Ablauf {ablauf} unbekannt", param_hint="--ablauf")
    settings = load_or_exit()
    result = _run(
        lambda: commands.run(
            settings,
            slug=pruefsatz,
            version=version,
            workflow=ablauf,
            config_path=Path(konfig),
            simulator=simulator,
            wait=warten,
            report_dir=Path(bericht) if bericht else None,
        )
    )
    typer.echo(result)


@validierung_app.command("bericht")
def validierung_bericht(
    lauf: Annotated[str, typer.Option(help="Kennung des Laufs")],
    ziel: Annotated[str, typer.Option(help="Ordner für Bericht und Diagramme")],
) -> None:
    """Kopiert Bericht, Diagramme und Kennzahlen eines Laufs, etwa nach docs/validierung/."""
    from pathlib import Path

    from feldblick.validation import commands

    settings = load_or_exit()
    typer.echo(_run(lambda: commands.copy_report(settings, lauf, Path(ziel))))


@validierung_app.command("auswerten")
def validierung_auswerten(
    lauf: Annotated[str, typer.Option(help="Kennung eines abgeschlossenen Laufs")],
) -> None:
    """Wertet einen abgeschlossenen Lauf mit der aktuellen Auswertung neu aus."""
    from feldblick.validation import commands

    load_or_exit()
    typer.echo(_run(lambda: commands.reevaluate(lauf)))


@validierung_app.command("vergleich")
def validierung_vergleich(
    lauf: Annotated[list[str], typer.Option(help="Kennungen der Läufe, mehrfach angeben")],
    ziel: Annotated[str, typer.Option(help="Datei für den Vergleich")],
) -> None:
    """Vergleicht mehrere Läufe desselben Ablaufs in einem Bericht."""
    from pathlib import Path

    from feldblick.validation import commands

    typer.echo(_run(lambda: commands.compare(lauf, Path(ziel))))


@validierung_app.command("uebernehmen")
def validierung_uebernehmen(
    lauf: Annotated[str, typer.Option(help="Kennung eines Laufs der Artbestimmung")],
    grund: Annotated[str, typer.Option(help="Grund für die neue Fassung")],
) -> None:
    """Übernimmt Temperatur, Konformitätswerte und Gewicht des Vorwissens als neue Fassung."""
    from feldblick.validation import commands

    settings = load_or_exit()
    typer.echo(_run(lambda: commands.activate(settings, lauf, grund)))


@validierung_app.command("kalibrierung-ausliefern")
def validierung_kalibrierung_ausliefern(
    lauf: Annotated[list[str], typer.Option(help="Lauf der Artbestimmung je Modell, mehrfach")],
    ziel: Annotated[str, typer.Option(help="Datei der mitgelieferten Kalibrierung")] = (
        "config/kalibrierung/artbestimmung.json"
    ),
) -> None:
    """Schreibt Temperatur, Konformitätswerte und Vorwissen je Modell in die mitgelieferte
    Kalibrierung, die der Server beim Start für Modelle ohne Eintrag einspielt."""
    from pathlib import Path

    from feldblick.validation import commands

    settings = load_or_exit()
    typer.echo(_run(lambda: commands.export_calibrations(settings, lauf, Path(ziel))))


@validierung_app.command("messung")
def validierung_messung(
    ziel: Annotated[str, typer.Option(help="Ordner für messung-gpu.json und messung-gpu.md")],
    konfig: Annotated[
        str | None, typer.Option(help="Nur Läufe dieser Konfiguration, etwa standard@1")
    ] = None,
    simulator: Annotated[bool, typer.Option(help="Läufe gegen den Simulator")] = False,
    gpu_log: Annotated[
        str | None, typer.Option(help="CSV von nvidia-smi mit Zeit, belegtem und ganzem Speicher")
    ] = None,
    preis: Annotated[
        float | None, typer.Option(help="Stundenpreis der GPU in Euro für die Kosten")
    ] = None,
    kaltstart: Annotated[
        list[float] | None,
        typer.Option(help="Gemessener Start des Workers in Sekunden, mehrfach angeben"),
    ] = None,
) -> None:
    """Bericht des Messpakets aus den letzten Läufen je Ablauf, mit Speicher und Kaltstart."""
    from datetime import datetime
    from pathlib import Path
    from zoneinfo import ZoneInfo

    from feldblick.validation import messung

    load_or_exit()
    laeufe, sitzungen = _run(lambda: messung.laden(konfig, simulator))
    daten, text = messung.bericht(
        laeufe,
        simulator=simulator,
        speicher_gpu=messung.speicher(Path(gpu_log) if gpu_log else None),
        kaltstart=messung.kaltstarts(sitzungen) or messung.kaltstart_messungen(kaltstart or []),
        preis_eur_stunde=preis,
        erstellt=datetime.now(ZoneInfo("Europe/Berlin")).strftime("%d.%m.%Y %H:%M"),
    )
    json_pfad, md_pfad = messung.schreiben(Path(ziel), daten, text, simulator)
    typer.echo(f"{len(laeufe)} Läufe im Bericht {md_pfad} und {json_pfad}.")


REIFEGRAD_DATEI = "daten/validierung/reifegrad.yaml"
REIFEGRAD_DOKUMENT = "docs/validierung/reifegrad.md"


@reifegrad_app.command("pruefen")
def reifegrad_pruefen(
    datei: Annotated[str, typer.Option(help="Einstufung als YAML")] = REIFEGRAD_DATEI,
    wurzel: Annotated[str, typer.Option(help="Wurzel des Repositorys für die Verweise")] = ".",
) -> None:
    """Prüft Obergrenzen und Verweise der Einstufung."""
    from pathlib import Path

    from feldblick.validation import maturity

    file = maturity.load(Path(datei))
    found = maturity.problems(file, Path(wurzel))
    for problem in found:
        typer.echo(problem, err=True)
    if found:
        raise typer.Exit(1)
    typer.echo(f"{len(file.ablaeufe)} Arbeitsabläufe geprüft, alle Nachweise vorhanden.")


@reifegrad_app.command("dokument")
def reifegrad_dokument(
    datei: Annotated[str, typer.Option(help="Einstufung als YAML")] = REIFEGRAD_DATEI,
    ziel: Annotated[str, typer.Option(help="Dokument mit dem Abschnitt")] = REIFEGRAD_DOKUMENT,
) -> None:
    """Erneuert den Abschnitt „Stand je Arbeitsablauf“ im Dokument."""
    from pathlib import Path

    from feldblick.validation import maturity

    path = Path(ziel)
    block = maturity.render(maturity.load(Path(datei)))
    path.write_text(maturity.replace_block(path.read_text(encoding="utf-8"), block), "utf-8")
    typer.echo(f"Abschnitt in {ziel} erneuert.")


@reifegrad_app.command("laden")
def reifegrad_laden(
    datei: Annotated[str, typer.Option(help="Einstufung als YAML")] = REIFEGRAD_DATEI,
) -> None:
    """Schreibt geänderte Einstufungen als neue Fassung in die Datenbank."""
    from pathlib import Path

    from feldblick.db import session as db_session
    from feldblick.validation import maturity

    file = maturity.load(Path(datei))

    async def work() -> list[str]:
        async with db_session.session_scope() as db:
            return await maturity.store(db, file)

    changed = _run(work)
    typer.echo(f"Neue Fassung für {', '.join(changed)}." if changed else "Keine Änderung.")


@geodaten_app.command("schutzgebiete")
def geodaten_schutzgebiete(
    manifest: Annotated[
        str | None,
        typer.Option(help="Pfad des Manifests, ohne Angabe unter DATA_DIR/geodaten/schutzgebiete"),
    ] = None,
    kategorie: Annotated[
        list[str] | None, typer.Option(help="Nur diese Kategorien, etwa NSG oder FFH")
    ] = None,
    ebene: Annotated[
        list[str] | None,
        typer.Option(help="Ebenenname des WFS je Kategorie überschreiben, etwa NSG=ns:Ebene"),
    ] = None,
) -> None:
    """Importiert die Schutzgebiete des BfN aus dem WFS und schreibt das Manifest."""
    from dataclasses import replace
    from pathlib import Path

    from feldblick import external
    from feldblick.db import session as db_session
    from feldblick.errors import AppError
    from feldblick.geo import protected

    overrides = dict(item.split("=", 1) for item in (ebene or []) if "=" in item)
    codes = [c.upper() for c in kategorie] if kategorie else list(protected.BY_CODE)
    unknown = sorted((set(codes) | set(overrides)) - set(protected.BY_CODE))
    if unknown:
        typer.echo(f"Unbekannte Kategorie {', '.join(unknown)}.", err=True)
        raise typer.Exit(2)
    chosen = [
        replace(protected.BY_CODE[c], layer=overrides.get(c, protected.BY_CODE[c].layer))
        for c in codes
    ]
    settings = load_or_exit()

    async def work() -> protected.ImportResult:
        async with db_session.session_scope() as db, external.client() as http:
            return await protected.import_all(db, settings, http, chosen)

    try:
        result = _run(work)
    except AppError as exc:
        typer.echo(f"Import abgebrochen ({exc.code}).", err=True)
        raise typer.Exit(1) from None
    # Im Container ist das Arbeitsverzeichnis schreibgeschützt, DATA_DIR ist beschreibbar.
    ziel = Path(manifest or settings.data_dir / "geodaten" / "schutzgebiete" / "manifest.json")
    for layer in result.layers:
        typer.echo(f"{layer.category}: {layer.features} Gebiete")
    try:
        protected.write_manifest(ziel, result)
    except OSError as exc:
        typer.echo(
            f"{result.total} Schutzgebiete importiert, Manifest nicht geschrieben "
            f"({exc.strerror}).",
            err=True,
        )
        raise typer.Exit(1) from None
    typer.echo(f"{result.total} Schutzgebiete importiert, Manifest in {ziel}.")


@demo_app.command("einrichten")
def demo_einrichten(
    fotos: Annotated[str, typer.Option(help="Ordner für die geladenen Demofotos")] = "demo/fotos",
    paket: Annotated[
        str | None, typer.Option(help="Ordner eines Demo-Pakets mit vorberechneten Ergebnissen")
    ] = None,
    zugaenge: Annotated[
        str | None,
        typer.Option(help="Datei für die Passwörter der Demokonten statt der Konsole"),
    ] = None,
) -> None:
    """Lädt die Demofotos nach Manifest und richtet Konten, Projekt und Erhebungen ein."""
    from pathlib import Path

    from feldblick import demo

    settings = load_or_exit()
    manifest = demo.load_manifest()
    ordner = Path(fotos)

    async def work() -> demo.SetupResult:
        await demo.fetch_photos(manifest, ordner, typer.echo)
        result = await demo.setup(settings, manifest, ordner, typer.echo)
        ordner_paket = Path(paket) if paket else demo.PAKET
        if (ordner_paket / "paket.json").exists():
            result.replayed = await demo.replay(settings, ordner_paket, result.project_id)
        return result

    result = _run(work)
    if not result.created:
        typer.echo(
            "Die Demo ist bereits eingerichtet. Neue Passwörter für die Demokonten gibt "
            "`feldblick demo zugaenge`."
        )
    else:
        typer.echo(f"Die Demo ist eingerichtet, {result.photos} Fotos aufgenommen.")
        _zugaenge(result.passwords, zugaenge)
    if result.replayed:
        typer.echo(f"{result.replayed} vorberechnete Ergebnisse aus dem Demo-Paket übernommen.")
    else:
        typer.echo("Ohne Demo-Paket rechnet der Analyse-Worker die Fotos im Hintergrund.")


def _zugaenge(passwords: dict[str, str], datei: str | None = None) -> None:
    """Gibt die Passwörter auf die Konsole oder in eine Datei, nie in ein Protokoll.

    Im Container ist die Konsole das Protokoll des Containers. Dort gehen die Passwörter in
    eine Datei im Volume der Geheimnisse, `make demo` zeigt sie danach einmal an.
    """
    zeilen = [f"{email}  {password}" for email, password in passwords.items()]
    if datei is None:
        typer.echo("Demokonten, die Passwörter erscheinen nur hier:")
        for zeile in zeilen:
            typer.echo(f"  {zeile}")
        return
    import os

    os.makedirs(os.path.dirname(datei) or ".", exist_ok=True)
    handle = os.open(datei, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        stream.write("\n".join(zeilen) + "\n")
    typer.echo(f"Die Passwörter der Demokonten stehen in {datei}.")


@demo_app.command("zugaenge")
def demo_zugaenge(
    datei: Annotated[
        str | None,
        typer.Option(help="Datei für die Passwörter der Demokonten statt der Konsole"),
    ] = None,
) -> None:
    """Setzt neue Passwörter für die Demokonten und gibt sie aus."""
    from feldblick import demo

    _zugaenge(_run(demo.reset_passwords), datei)


@demo_app.command("paket")
def demo_paket(
    ziel: Annotated[str, typer.Option(help="Ordner für das Demo-Paket")] = "demo/paket",
) -> None:
    """Schreibt die Ergebnisse der Worker für die Demofotos als Demo-Paket."""
    from pathlib import Path

    from feldblick import demo

    settings = load_or_exit()
    anzahl = _run(lambda: demo.export_package(settings, Path(ziel)))
    typer.echo(f"{anzahl} Ergebnisse in {ziel}/paket.json")


@demo_paket_app.command("importieren")
def demo_paket_importieren(
    archiv: Annotated[str, typer.Argument(help="Archiv .tar.gz aus dem Messpaket oder ein Ordner")],
) -> None:
    """Übernimmt die Ergebnisse eines Demo-Pakets in die eingerichtete Demo."""
    import tarfile
    import tempfile
    from pathlib import Path

    from feldblick import demo
    from feldblick.db import session as db_session

    settings = load_or_exit()
    quelle = Path(archiv)
    with tempfile.TemporaryDirectory() as ablage:
        if quelle.is_dir():
            ordner = quelle
        else:
            with tarfile.open(quelle) as tar:
                tar.extractall(ablage, filter="data")
            ordner = Path(ablage)
        pakete = [p.parent for p in ordner.rglob("paket.json")]
        if len(pakete) != 1:
            typer.echo("Das Archiv enthält kein oder mehr als ein Demo-Paket.", err=True)
            raise typer.Exit(2)

        async def work() -> int:
            async with db_session.session_scope() as db:
                projekt = await demo.demo_project(db)
            if projekt is None:
                typer.echo("Es gibt keine Demo. Zuerst `feldblick demo einrichten`.", err=True)
                raise typer.Exit(2)
            return await demo.replay(settings, pakete[0], projekt.id)

        anzahl = _run(work)
    typer.echo(f"{anzahl} Ergebnisse aus dem Demo-Paket übernommen.")


@sicherung_app.command("vermerken")
def sicherung_vermerken(
    ort: Annotated[str, typer.Option(help="Verzeichnis oder Ziel der Sicherung")],
    groesse: Annotated[int, typer.Option(help="Größe in Bytes", min=0)] = 0,
) -> None:
    """Vermerkt eine abgeschlossene Sicherung im Protokoll, für die Überwachung."""
    from feldblick import audit
    from feldblick.db import session as db_session
    from feldblick.monitoring.alerts import BACKUP_ACTION

    async def vermerken() -> None:
        async with db_session.session_scope() as db:
            await audit.record(
                db,
                actor=None,
                actor_label="Sicherung",
                action=BACKUP_ACTION,
                object_type="sicherung",
                after={"ort": ort[:300], "bytes": groesse},
            )

    _run(vermerken)
    typer.echo("Sicherung vermerkt.")


@ableitungen_app.command("erneuern")
def ableitungen_erneuern() -> None:
    """Schreibt fehlende Vorschaubilder und Kachelpyramiden aus den Originalen neu."""
    from feldblick.db import session as db_session
    from feldblick.photos import ingest
    from feldblick.photos.storage import Storage

    settings = load_or_exit()

    async def erneuern() -> ingest.RenewResult:
        async with db_session.session_scope() as db:
            return await ingest.renew_derivatives(
                db, Storage(settings.data_dir), settings.upload_max_pixels
            )

    result = _run(erneuern)
    total = result.renewed + result.present + len(result.missing)
    typer.echo(f"Abgeleitete Dateien für {result.renewed} von {total} Fotos neu geschrieben.")
    if result.missing:
        typer.echo(
            f"Das Original fehlt für {len(result.missing)} von {total} Fotos, "
            f"etwa {result.missing[0]}.",
            err=True,
        )
        raise typer.Exit(1)


@originale_app.command("bereinigen")
def originale_bereinigen() -> None:
    """Bereinigt abgelegte Originale erneut nach den Regeln dieser Version."""
    from feldblick.db import session as db_session
    from feldblick.photos import ingest
    from feldblick.photos.storage import Storage

    settings = load_or_exit()

    async def bereinigen() -> ingest.ResanitizeResult:
        async with db_session.session_scope() as db:
            return await ingest.resanitize_originals(
                db, Storage(settings.data_dir), settings.upload_max_pixels
            )

    result = _run(bereinigen)
    typer.echo(f"{result.rewritten} von {result.checked} Originalen neu geschrieben.")
    if result.missing:
        typer.echo(
            f"Das Original fehlt für {len(result.missing)} Dateien, etwa {result.missing[0]}.",
            err=True,
        )
    if result.rejected:
        typer.echo(
            f"{len(result.rejected)} Originale bestehen die Prüfung nicht und sind unverändert, "
            f"etwa {result.rejected[0]}. Die zugehörigen Fotos am besten löschen und neu "
            "hochladen.",
            err=True,
        )
    if result.missing or result.rejected:
        raise typer.Exit(1)


@freigaben_app.command("im-protokoll")
def freigaben_im_protokoll() -> None:
    """Nennt Freigaben, deren Zugang im Text der Standardeingabe steht, ohne den Zugang."""
    from feldblick.db import session as db_session
    from feldblick.share_tokens import FoundShare, shares_with_hashes, token_hashes

    zeilen = (zeile.decode("utf-8", "replace") for zeile in sys.stdin.buffer)
    hashes = token_hashes(zeilen)

    async def suchen() -> list[FoundShare]:
        async with db_session.session_scope() as db:
            return await shares_with_hashes(db, hashes)

    gefunden = _run(suchen)
    for freigabe in gefunden:
        stand = "widerrufen" if freigabe.revoked else "gültig"
        typer.echo(
            f"{freigabe.share_id}  {stand}  angelegt {freigabe.created_at:%Y-%m-%d}  "
            f"Erhebung {freigabe.survey_name}"
        )
    gueltig = sum(1 for freigabe in gefunden if not freigabe.revoked)
    typer.echo(
        f"{len(hashes)} Zugänge im Text, {len(gefunden)} davon gehören zu Freigaben dieser "
        f"Instanz, {gueltig} davon sind gültig."
    )


def main() -> None:
    app()

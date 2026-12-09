"""Entwicklungsbetrieb in einem Prozess: Anwendung, App-Worker, Analyse-Simulator,
Sprachmodell-Simulator und Attrappen der externen Dienste.

`make dev` startet diesen Betrieb. Die Datenbank ist `feldblick_entwicklung` auf dem Server
aus `make testdb`, mit `ENTWICKLUNG_NEU=1` wird sie vorher neu angelegt. Für jede Rolle gibt
es ein Konto `<rolle>@feldblick.test` mit dem Passwort aus `ENTWICKLUNG_PASSWORT`. Die
Oberfläche kommt aus `web/dist` (`pnpm build`) oder aus dem Vite-Server (`pnpm --filter web
dev`), der `/api` an diesen Prozess weiterreicht. Externe Dienste antworten aus
Aufzeichnungen und Attrappen, nichts verlässt den Rechner, die Grundkarte eingeschlossen.
Landbedeckung und Schutzgebiete sind synthetisch und decken nur die Gegend der Testfotos ab.
Die Anwendung lauscht auf `ENTWICKLUNG_PORT`, der Sprachmodell-Simulator auf dem nächsten
Port und die Attrappe der zweiten Grundkarte auf dem übernächsten. Die zweite Grundkarte ist
freigegeben, aber in den Einstellungen der Instanz abgeschaltet, wie im Betrieb ohne sie.

Dieser Betrieb ist nur für Entwicklung und End-to-End-Tests gedacht. Die Voreinstellungen
für Passwort, Sitzungsgeheimnis und Worker-Token sind öffentlich und taugen nicht für einen
erreichbaren Server.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import secrets
import signal
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import asyncpg
import httpx

from feldblick.config import Settings, hash_token

if TYPE_CHECKING:
    from dienst_attrappen import GbifVorwissen

ROLES = {
    "erfassung": "CONTRIBUTOR",
    "begutachtung": "REVIEWER",
    "projektleitung": "MANAGER",
    "administration": "ADMIN",
}
DEFAULT_DATABASE = "postgresql://feldblick:feldblick@localhost:5432/feldblick_entwicklung"
ROOT = Path(__file__).resolve().parents[3]

log = logging.getLogger("feldblick.entwicklung")

# Empfänger für Webhooks im Entwicklungsbetrieb. Die Attrappe nimmt jede Nachricht mit 204 an.
WEBHOOK_RECEIVER = "empfaenger.feldblick.test"
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})


def _environment(port: int, worker_token: str) -> None:
    """Voreinstellungen, die nur fehlen dürfen, wenn niemand außer dem Rechner zugreift."""
    data_dir = Path(os.environ.get("DATA_DIR") or Path.home() / "feldblick-daten" / "entwicklung")
    basemap_style, basemap_attribution = _basemap()
    defaults = {
        "APP_URL": f"http://127.0.0.1:{port}",
        "DATABASE_URL": DEFAULT_DATABASE,
        "SESSION_SECRET": secrets.token_urlsafe(48),
        "DATA_DIR": str(data_dir),
        "WORKER_TOKENS": hash_token(worker_token),
        "LLM_BASE_URL": f"http://127.0.0.1:{port + 1}/v1",
        "LLM_MODEL": "simulator",
        "LLM_CONTEXT_TOKENS": "8192",
        "LLM_EMBEDDING_MODEL": "simulator-einbettung",
        "GPU_PROVIDER": "simulator",
        "GPU_SIMULATOR_START_SECONDS": "8",
        "BASEMAP_URL": f"http://127.0.0.1:{port}/karten/{basemap_style}",
        "BASEMAP_ATTRIBUTION": basemap_attribution,
        # Der Auszug steht für basemap.de und deckt wie sie nur Deutschland ab. Die zweite
        # Grundkarte ist eine Attrappe unter eigener Adresse und zu Beginn abgeschaltet
        # (`services_off` in den Startwerten der Instanz).
        "BASEMAP_COVERAGE": "deutschland",
        "BASEMAP_WORLD_URL": f"http://127.0.0.1:{port + 2}" + "/{z}/{x}/{y}.png",
        # So lang wie die Namensnennung eines echten Dienstes und mit Verweis, damit die
        # Oberfläche beides im Entwicklungsbetrieb zeigt.
        "BASEMAP_WORLD_ATTRIBUTION": (
            "Attrappe einer weltweiten Grundkarte im Entwicklungsbetrieb ({jahr}), Kacheln vom "
            "eigenen Rechner, Namensnennung wie bei einem echten Dienst mit "
            "[Verweis auf die Lizenz](https://creativecommons.org/licenses/by/4.0/)"
        ),
        "BASEMAP_WORLD_MAXZOOM": "19",
        "EXTERNAL_SERVICES": "gbif,globi,eol,worldcover,bfn,basemap,basemap_world,webhooks",
        "WEBHOOK_HOSTS": f"{WEBHOOK_RECEIVER},127.0.0.1,localhost",
        "INSTANCE_CONFIG_FILE": str(ROOT / "config" / "entwicklung" / "instanz.yaml"),
        "ANALYSIS_PATHWAYS_FILE": str(ROOT / "config" / "analysewege.yaml"),
        "OBJECT_SETS_FILE": str(ROOT / "config" / "objekte.yaml"),
        "LOG_LEVEL": "INFO",
    }
    for key, value in defaults.items():
        os.environ.setdefault(key, value)


def _basemap() -> tuple[str, str]:
    """Auszug der Grundkarte aus `make grundkarte`, sonst eine leere Karte. Beide liegen auf dem
    eigenen Server, keine Anfrage verlässt den Rechner."""
    excerpt = ROOT / "web" / "dist" / "karten" / "grundkarte.json"
    if excerpt.exists():
        sources = json.loads(excerpt.read_text(encoding="utf-8"))["sources"]
        return "grundkarte.json", str(sources["grundkarte"]["attribution"])
    return "leer.json", "Entwicklungsbetrieb ohne Grundkarte, damit keine Anfrage das Netz verlässt"


async def _prepare_database(url: str, fresh: bool) -> None:
    plain = url.replace("postgresql+asyncpg://", "postgresql://")
    base, name = plain.rsplit("/", 1)
    admin = await asyncpg.connect(f"{base}/postgres")
    try:
        exists = await admin.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name)
        if exists and fresh:
            await admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = $1", name
            )
            await admin.execute(f'DROP DATABASE "{name}"')
            exists = None
        if not exists:
            await admin.execute(f'CREATE DATABASE "{name}"')
    finally:
        await admin.close()
    connection = await asyncpg.connect(plain)
    try:
        await connection.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        await connection.execute("CREATE EXTENSION IF NOT EXISTS vector")
    finally:
        await connection.close()


async def _accounts(password: str) -> list[str]:
    """Legt die fehlenden Konten je Rolle an und nennt deren Adressen."""
    from sqlalchemy import select

    from feldblick.accounts import create_account
    from feldblick.db import session as db_session
    from feldblick.db.models import Account, Role

    created = []
    async with db_session.session_scope() as db:
        for label, role in ROLES.items():
            email = f"{label}@feldblick.test"
            if await db.scalar(select(Account.id).where(Account.email == email)) is None:
                await create_account(db, email, label.capitalize(), password, Role(role))
                created.append(email)
    return created


def _note_access(data_dir: Path, emails: list[str], password: str) -> Path:
    """Schreibt die Zugänge neu angelegter Konten in eine Datei nur für den Nutzer. Das
    Passwort erscheint nicht im Protokoll."""
    path = data_dir / "entwicklung-zugang.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600)
    path.chmod(0o600)
    path.write_text("".join(f"{email} {password}\n" for email in emails), encoding="utf-8")
    return path


async def _instance_settings(settings: Settings) -> None:
    """Startwerte der Instanz mit dem Hinweisband des Entwicklungsbetriebs."""
    from feldblick import instance_store
    from feldblick.db import session as db_session

    async with db_session.session_scope() as db:
        await instance_store.seed(db, settings.instance_config_file)


async def _candidates(folders: list[Path], data_dir: Path) -> None:
    """Lädt die Kandidatenlisten, die der Datenbank noch fehlen. Ohne Liste schlägt die
    Artbestimmung mit „Kandidatenliste fehlt“ fehl."""
    from sqlalchemy import select

    from feldblick.db import session as db_session
    from feldblick.db.models import CandidateList
    from feldblick.taxa import candidates

    async with db_session.session_scope() as db:
        known = set(await db.scalars(select(CandidateList.slug)))
    for folder in folders:
        manifest = json.loads((folder / candidates.MANIFEST_FILE).read_text(encoding="utf-8"))
        if manifest["id"] in known:
            continue
        async with db_session.session_scope() as db:
            loaded = await candidates.load(db, folder, data_dir)
        log.info("kandidatenliste_geladen %s %s", loaded.slug, loaded.size)


async def _quality(settings: Settings, candidates: Path) -> None:
    """Beispielprüfsätze für Läufe gegen den Simulator und die Einstufung des Reifegrads."""
    from feldblick.db import session as db_session
    from feldblick.validation import beispiele, maturity

    async with db_session.session_scope() as db:
        loaded = await beispiele.load(
            db,
            settings.datasets_root,
            settings.data_dir / "beispielsaetze",
            candidates / "liste.json",
        )
        changed = await maturity.store(db, maturity.load(ROOT / maturity.DEFAULT_FILE))
    log.info("qualitaet_bereit %s %s", loaded, changed)


SACHSEN_ANHALT = {"type": "GADM1", "id": "DEU.13_1", "title": "Sachsen-Anhalt"}


def _taxa(candidates: Path) -> list[dict[str, Any]]:
    taxa: list[dict[str, Any]] = json.loads(
        (candidates / "liste.json").read_text(encoding="utf-8")
    )["taxa"]
    return taxa


SPECIES_PAGE = re.compile(r"/v1/species/(\d+)(/vernacularNames)?")


def _species_pages(taxa: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """Artseiten und Volksnamen im Format von GBIF aus der Kandidatenliste.

    Die Aufzeichnungen enthalten nur wenige Arten. Für die übrigen Arten der Beispielfotos
    beantwortet die Attrappe Artseite und Volksnamen mit den Angaben der Kandidatenliste,
    damit der Steckbrief im Entwicklungsbetrieb nicht leer bleibt."""
    pages: dict[int, dict[str, Any]] = {}
    for taxon in taxa:
        key = int(taxon["taxon_key"])
        name = str(taxon["canonical_name"])
        ranks = ("kingdom", "phylum", "class", "order", "family", "genus")
        names = [
            {"vernacularName": taxon[field], "language": language, "preferred": True}
            for field, language in (("name_de", "deu"), ("name_en", "eng"))
            if taxon.get(field)
        ]
        pages[key] = {
            "seite": {
                "key": key,
                "nubKey": key,
                "scientificName": taxon["scientific_name"],
                "canonicalName": name,
                "authorship": str(taxon["scientific_name"])[len(name) :].strip(),
                "rank": taxon.get("rank", "SPECIES"),
                "taxonomicStatus": "ACCEPTED",
                "species": name,
                **{rank: taxon[rank] for rank in ranks if taxon.get(rank)},
            },
            "namen": {"offset": 0, "limit": 500, "endOfRecords": True, "results": names},
        }
    return pages


def _prior_mock(lists: list[list[dict[str, Any]]]) -> GbifVorwissen:
    """Vorwissen passend zu den Beispielfotos bei Magdeburg.

    Wiesenarten sind in der Nähe häufig, die übrigen Arten folgen ihrer Häufigkeit in
    Deutschland. Seltene Arten fehlen im Umkreis ganz. Der weite Umkreis enthält den engen,
    das Bundesland den weiten. Die Zahlen sind erfunden und stehen nur in der Entwicklung."""
    from analyse_simulator.wiese import BEGLEITER, BLUETEN
    from dienst_attrappen import GbifVorwissen

    meadow = {name for names in BLUETEN.values() for name in names} | set(BEGLEITER)
    near: dict[int, int] = {}
    far: dict[int, int] = {}
    state: dict[int, int] = {}
    for rank, taxon in (item for taxa in lists for item in enumerate(taxa)):
        key, occurrences = int(taxon["taxon_key"]), int(taxon["occurrences"])
        local = occurrences // 6000 if rank < 400 else 0
        if taxon["canonical_name"] in meadow:
            local = max(local, occurrences // 1000)
        wide = local * 6 + occurrences // 1500
        if local:
            near[key] = local
        if wide:
            far[key] = wide
        state[key] = max(wide * 3, occurrences // 40)
    return GbifVorwissen(nah=near, weit=far, land=state, gebiet=dict(SACHSEN_ANHALT))


def _mock_transport(settings: Settings, candidates: list[Path]) -> httpx.MockTransport:
    """GBIF, GloBI und EoL aus Aufzeichnungen, Fundmeldungen im Umkreis, Landbedeckung und
    Schutzgebiete aus Attrappen. Webhooks an den eigenen Rechner gehen wirklich hinaus, damit
    sich ein Empfänger lokal testen lässt, alle anderen nimmt eine Attrappe an."""
    from dienst_attrappen import Dienste, Landbedeckung, Schutzgebiete

    recorded = Dienste()
    lists = [_taxa(folder) for folder in candidates]
    prior = _prior_mock(lists)
    pages = _species_pages([taxon for taxa in lists for taxon in taxa])
    gbif_host = httpx.URL(settings.gbif_api_url).host
    landcover = Landbedeckung()
    protected = Schutzgebiete()
    landcover_host = httpx.URL(settings.worldcover_url.format(tile="N00E000")).host
    wfs_host = httpx.URL(settings.bfn_wfs_url).host

    local = httpx.AsyncHTTPTransport()

    async def answer(request: httpx.Request) -> httpx.Response:
        _record_request(request)
        path = request.url.path
        if request.url.host in LOCAL_HOSTS and request.url.host in settings.webhook_hosts:
            response = await local.handle_async_request(request)
            content = await response.aread()
            await response.aclose()
            return httpx.Response(response.status_code, headers=response.headers, content=content)
        if request.url.host == WEBHOOK_RECEIVER:
            return httpx.Response(204)
        if request.url.host == landcover_host:
            return landcover.antwort(request)
        if request.url.host == wfs_host:
            return protected.antwort(request)
        gbif_prior = request.url.params.get("facet") or "geoDistance" in request.url.params
        if gbif_prior or path.endswith("/geocode/reverse"):
            return prior.antwort(request)
        response = await recorded.antwort(request)
        page = SPECIES_PAGE.fullmatch(path) if request.url.host == gbif_host else None
        if page is None or int(page[1]) not in pages:
            return response
        if page[2] is None and response.status_code == 404:
            return httpx.Response(200, json=pages[int(page[1])]["seite"])
        if page[2] is not None and not response.json().get("results"):
            return httpx.Response(200, json=pages[int(page[1])]["namen"])
        return response

    return httpx.MockTransport(answer)


# Mit ENTWICKLUNG_AUFZEICHNUNG schreibt der Betrieb drei Dateien in dieses Verzeichnis, die der
# Hauptweg im End-to-End-Test durchsucht: jede ausgehende Verbindung (`verbindungen.jsonl`),
# jede Anfrage an Attrappen und Webhook-Empfänger (`anfragen.jsonl`) und das vollständige
# Betriebsprotokoll (`betrieb.log`).
RECORDING = os.environ.get("ENTWICKLUNG_AUFZEICHNUNG")
IMAGE_SIGNATURES = (b"\xff\xd8\xff", b"\x89PNG", b"II*\x00", b"MM\x00*", b"RIFF")


def _append(name: str, entry: dict[str, object]) -> None:
    if RECORDING:
        with (Path(RECORDING) / name).open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _record_request(request: httpx.Request) -> None:
    if not RECORDING:
        return
    body = request.content
    image = any(sig in body for sig in IMAGE_SIGNATURES)
    _append(
        "anfragen.jsonl",
        {
            "host": request.url.host,
            "pfad": request.url.path,
            "abfrage": str(request.url.query, "utf-8"),
            "methode": request.method,
            "laenge": len(body),
            "bilddaten": image,
            "inhalt": "" if image else body.decode("utf-8", "replace"),
        },
    )


def _record_connections() -> None:
    """Hält jedes Ziel fest, zu dem der Prozess eine Verbindung aufbaut."""
    seen: set[str] = set()

    def hook(event: str, args: tuple[object, ...]) -> None:
        if event != "socket.connect" or len(args) < 2:
            return
        address = args[1]
        if not isinstance(address, tuple) or len(address) < 2:
            return
        target = f"{address[0]}:{address[1]}"
        if target not in seen:
            seen.add(target)
            _append("verbindungen.jsonl", {"host": str(address[0]), "port": int(address[1])})

    sys.addaudithook(hook)


def _record_log() -> None:
    Path(str(RECORDING)).mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(Path(str(RECORDING)) / "betrieb.log", encoding="utf-8")
    handler.setLevel(logging.INFO)
    # Dasselbe Format wie im Betrieb, mit allen Zusatzfeldern der Einträge.
    from feldblick.logs import JsonFormatter

    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    for existing in root.handlers:
        existing.setLevel(root.level)
    root.addHandler(handler)
    root.setLevel(min(root.level, logging.INFO))


async def _protected_areas(settings: Settings) -> None:
    """Importiert die Beispielgebiete einmal, wie es `feldblick schutzgebiete importieren` tut."""
    from sqlalchemy import func, select

    from feldblick import external
    from feldblick.db import session as db_session
    from feldblick.db.models import ProtectedArea
    from feldblick.geo import protected

    async with db_session.session_scope() as db:
        if await db.scalar(select(func.count()).select_from(ProtectedArea)):
            return
        async with external.client() as http:
            await protected.import_all(db, settings, http)


async def _serve(app: object, port: int, stop: asyncio.Event) -> None:
    import uvicorn

    server = uvicorn.Server(
        uvicorn.Config(
            app,  # type: ignore[arg-type]
            host="127.0.0.1",
            port=port,
            log_config=None,
            access_log=False,
            lifespan="on",
        )
    )
    task = asyncio.create_task(server.serve())
    await stop.wait()
    server.should_exit = True
    await task


async def _pause(stop: asyncio.Event, seconds: float = 1.0) -> None:
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(stop.wait(), timeout=seconds)


async def _simulator(url: str, token: str, stop: asyncio.Event) -> None:
    """Analyse-Simulator als Worker.

    Mit SIM_GPU_NACH_BEDARF=1 arbeiten zwei Worker wie im Betrieb: einer für die CPU-Warteschlange
    läuft immer, einer für die Warteschlange GPU nur, solange die simulierte GPU-Instanz läuft.
    GPU-Aufträge warten also, bis die Steuerung die Instanz nach Bedarf startet. Hat der GPU-Worker
    gearbeitet und ist danach SIM_LEERLAUF_SEKUNDEN ohne Auftrag, meldet er Leerlauf, und die
    Steuerung stoppt die Instanz. Ohne Arbeit seit dem Start meldet er nichts, ein Start von Hand
    bleibt also stehen. Ohne den Schalter bedient ein Worker beide Warteschlangen."""
    from analyse_simulator import __version__ as simulator_version
    from analyse_simulator.worker import Simulator
    from feldblick.gpu.providers import InstanceState, SimulatorProvider
    from feldblick_protokoll import ANALYSIS_KINDS, Capabilities
    from feldblick_protokoll.client import ProtocolError, WorkerClient
    from feldblick_protokoll.loop import AnalysisOutput, JobControl, run
    from feldblick_protokoll.messages import ClaimedJob

    workdir = Path(tempfile.mkdtemp(prefix="feldblick-entwicklung-"))

    def simulator(worker_id: str) -> Simulator:
        return Simulator(
            worker_id,
            workdir,
            scenario=os.environ.get("SIM_SZENARIO", "normal"),
            cold_start_seconds=float(os.environ.get("SIM_KALTSTART_SEKUNDEN", "2")),
        )

    def capabilities(worker_id: str, queues: list[str]) -> Capabilities:
        return Capabilities(
            worker_id=worker_id,
            queues=queues,
            kinds=sorted(ANALYSIS_KINDS),
            device="cpu",
            code_version=simulator_version,
        )

    async def always(worker_id: str, queues: list[str]) -> None:
        bearbeiter = simulator(worker_id)
        while not stop.is_set():
            try:
                async with WorkerClient(url, token, capabilities(worker_id, queues)) as client:
                    await bearbeiter.warm_up()
                    await run(client, bearbeiter.analyse, workdir, stop=stop)
            except (httpx.HTTPError, OSError):
                await _pause(stop)

    if os.environ.get("SIM_GPU_NACH_BEDARF") != "1":
        await always("simulator-entwicklung", ["CPU", "GPU"])
        return

    idle_after = float(os.environ.get("SIM_LEERLAUF_SEKUNDEN") or 30)
    instance = SimulatorProvider(float(os.environ.get("GPU_SIMULATOR_START_SECONDS") or 0))
    gpu = simulator("simulator-gpu")

    async def instance_session() -> None:
        leaving = asyncio.Event()
        last_work = [datetime.now(UTC)]
        worked = [False]

        async def analyse(
            job: ClaimedJob, images: dict[str, Path], control: JobControl
        ) -> AnalysisOutput:
            try:
                return await gpu.analyse(job, images, control)
            finally:
                last_work[0] = datetime.now(UTC)
                worked[0] = True

        async def watch(client: WorkerClient) -> None:
            try:
                while not stop.is_set():
                    await _pause(stop)
                    if await instance.state() is not InstanceState.RUNNING:
                        return
                    idle = (datetime.now(UTC) - last_work[0]).total_seconds()
                    if worked[0] and idle >= idle_after:
                        worked[0] = False
                        with contextlib.suppress(ProtocolError, httpx.HTTPError):
                            await client.report_idle(idle)
            finally:
                leaving.set()

        try:
            async with WorkerClient(url, token, capabilities(gpu.worker_id, ["GPU"])) as client:
                await gpu.warm_up()
                await asyncio.gather(
                    run(client, analyse, workdir, stop=leaving, wait_seconds=2), watch(client)
                )
        except (httpx.HTTPError, OSError):
            await _pause(stop)

    async def on_instance() -> None:
        while not stop.is_set():
            if await instance.state() is not InstanceState.RUNNING:
                await _pause(stop)
                continue
            await instance_session()

    await asyncio.gather(always("simulator-entwicklung", ["CPU"]), on_instance())


async def main() -> int:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(name)s %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if RECORDING:
        _record_log()
        _record_connections()
    port = int(os.environ.get("ENTWICKLUNG_PORT", "8000"))
    worker_token = os.environ.get("WORKER_TOKEN") or "fbw_entwicklung_" + secrets.token_hex(8)
    _environment(port, worker_token)

    from dienst_attrappen.weltkarte import app as world_map_app
    from feldblick import external
    from feldblick import worker as app_worker
    from feldblick.config import load_or_exit
    from feldblick.db import migrate
    from feldblick.db import session as db_session
    from feldblick.server.app import create_app
    from llm_simulator.server import app as llm_app

    settings = load_or_exit()
    database = settings.database_url.get_secret_value()
    await _prepare_database(database, os.environ.get("ENTWICKLUNG_NEU") == "1")
    await asyncio.to_thread(migrate.upgrade, database)
    db_session.configure(database, pool_size=5)
    # Ohne Vorgabe ein zufälliges Passwort, damit kein festes Passwort im Code steht.
    given = os.environ.get("ENTWICKLUNG_PASSWORT")
    password = given or secrets.token_urlsafe(12)
    created = await _accounts(password)
    if created and not given:
        log.info("entwicklung_zugang %s", _note_access(settings.data_dir, created, password))
    await _instance_settings(settings)
    candidates = Path(
        os.environ.get("ENTWICKLUNG_KANDIDATEN")
        or ROOT / "daten" / "kandidaten" / "gefaesspflanzen-de"
    )
    # Ohne eigene Liste lädt der Betrieb auch die Listen der übrigen Artengruppen.
    lists = [candidates]
    if not os.environ.get("ENTWICKLUNG_KANDIDATEN"):
        lists += sorted(p.parent for p in (ROOT / "daten" / "kandidaten").glob("*/manifest.json"))
        lists = list(dict.fromkeys(lists))
    # Die Attrappen gelten vor allem anderen, damit auch das Einrichten nichts nach außen sendet.
    external.TRANSPORT = _mock_transport(settings, lists)
    await _candidates(lists, settings.data_dir)
    await _quality(settings, candidates)
    await _protected_areas(settings)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    app = create_app(settings, manage_database=False)
    log.info("entwicklung_bereit http://127.0.0.1:%s", port)
    try:
        await asyncio.gather(
            _serve(app, port, stop),
            _serve(llm_app, port + 1, stop),
            _serve(world_map_app, port + 2, stop),
            app_worker.run(settings, stop, "app-entwicklung"),
            _simulator(f"http://127.0.0.1:{port}", worker_token, stop),
        )
    finally:
        await db_session.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

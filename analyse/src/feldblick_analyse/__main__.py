"""Analyse-Worker starten oder Modelle prüfen.

    python -m feldblick_analyse worker
    python -m feldblick_analyse modelle [--probelauf]
    python -m feldblick_analyse laden [--nur MODELL]

Umgebung: `FELDBLICK_URL`, `WORKER_TOKEN`, `WORKER_ID`, `ANALYSE_QUEUES`,
`MODELLE_VERZEICHNIS`, `MODELLE_SPERRE`, `MODELLE_AUSWAHL`, `ANALYSE_MODELLE`,
`ANALYSE_BEVORZUGT`, `ANALYSE_LEERLAUF_MINUTEN`, `ANALYSE_ZWISCHENSPEICHER`
sowie die Angaben zu Gerät und Genauigkeit aus `feldblick_analyse.runtime`.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import socket
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from feldblick_analyse import __version__, lock
from feldblick_analyse.kinds import Context, Output, execute, load, usable
from feldblick_analyse.probe import run_probe
from feldblick_analyse.registry import ModelStore
from feldblick_analyse.runtime import Runtime, RuntimeConfigError
from feldblick_protokoll.messages import ClaimedJob

log = logging.getLogger("feldblick.analyse")

DEFAULT_LOCK = Path(__file__).resolve().parents[3] / "deploy" / "modelle.lock"


@dataclass(frozen=True)
class Prepared:
    runtime: Runtime
    store: ModelStore
    models: list[str]
    kinds: dict[str, str]


def prepare(env: Mapping[str, str]) -> Prepared:
    """Gerät wählen und die gewählten Modelle gegen die Sperre prüfen."""
    runtime = Runtime.from_env(env)
    root = Path(env.get("MODELLE_VERZEICHNIS", str(Path.home() / "feldblick-daten" / "modelle")))
    entries = lock.read_lock(Path(env.get("MODELLE_SPERRE", str(DEFAULT_LOCK))))
    store = ModelStore(root, entries, runtime)
    wanted = [m.strip() for m in env.get("ANALYSE_MODELLE", "").split(",") if m.strip()]
    models = wanted or store.present()
    store.verify(models)
    preferred = [m.strip() for m in env.get("ANALYSE_BEVORZUGT", "").split(",") if m.strip()]
    return Prepared(runtime, store, models, usable(models, preferred))


async def _worker(prepared: Prepared, env: Mapping[str, str]) -> int:
    from feldblick_protokoll import Capabilities
    from feldblick_protokoll.client import WorkerClient
    from feldblick_protokoll.loop import JobControl, run

    if not prepared.kinds:
        print("Keine Analyseart ist mit den vorhandenen Modellen möglich.", file=sys.stderr)
        return 3
    token = _secret(env, "WORKER_TOKEN")
    if not token:
        print("WORKER_TOKEN fehlt.", file=sys.stderr)
        return 2
    runtime = prepared.runtime
    runtime.apply()
    queues = env.get("ANALYSE_QUEUES") or ("GPU" if runtime.is_cuda else "CPU")
    capabilities = Capabilities(
        worker_id=env.get("WORKER_ID", f"analyse-{socket.gethostname()}"),
        queues=[q.strip() for q in queues.split(",")],
        kinds=sorted(prepared.kinds),
        models={m: prepared.store.revision(m) for m in served_models(prepared)},
        device=runtime.describe(),
        code_version=__version__,
    )

    workdir = Path(tempfile.mkdtemp(prefix="feldblick-analyse-"))
    cache = Path(env.get("ANALYSE_ZWISCHENSPEICHER", str(Path.home() / ".cache" / "feldblick")))

    async def analyse(job: ClaimedJob, inputs: dict[str, Path], control: JobControl) -> Output:
        context = Context(
            job,
            inputs,
            control,
            prepared.store,
            model_for(job, prepared),
            workdir / job.job_id,
            cache,
        )
        return await execute(context, capabilities.worker_id)

    idle = env.get("ANALYSE_LEERLAUF_MINUTEN")
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    url = env.get("FELDBLICK_URL", "http://127.0.0.1:8000")
    log.info("worker_bereit %s %s", capabilities.worker_id, ",".join(capabilities.kinds))
    async with WorkerClient(url, token, capabilities) as client:
        await run(
            client,
            analyse,
            workdir,
            stop=stop,
            idle_exit_seconds=float(idle) * 60 if idle else None,
        )
    return 0


def _secret(env: Mapping[str, str], name: str) -> str:
    """Wert aus der Umgebung oder aus der Datei, die `NAME_FILE` nennt."""
    if value := env.get(name, ""):
        return value
    if path := env.get(f"{name}_FILE", ""):
        return Path(path).read_text(encoding="utf-8").strip()
    return ""


def _load_models(env: Mapping[str, str], only: list[str]) -> int:
    from feldblick_analyse import laden

    root = Path(env.get("MODELLE_VERZEICHNIS", str(Path.home() / "feldblick-daten" / "modelle")))
    entries = lock.read_lock(Path(env.get("MODELLE_SPERRE", str(DEFAULT_LOCK))))
    problems = laden.load(
        root,
        entries,
        only=only,
        selected=[m.strip() for m in env.get("MODELLE_AUSWAHL", "").split(",") if m.strip()],
        source=env.get("MODELLE_QUELLE", laden.QUELLE),
        token=_secret(env, "HF_TOKEN") or None,
    )
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


def served_models(prepared: Prepared) -> list[str]:
    """Alle vorhandenen Modelle, die eine der angebotenen Analysearten nutzen kann."""
    kinds = load()
    return sorted(
        m for m in prepared.models if any(m in kinds[k].all_models for k in prepared.kinds)
    )


def model_for(job: ClaimedJob, prepared: Prepared) -> str:
    """Modell für einen Auftrag. Ein Auftrag kann ein bestimmtes Modell verlangen."""
    wanted = job.params.get("model")
    if (
        isinstance(wanted, str)
        and wanted in served_models(prepared)
        and wanted in load()[job.kind].all_models
    ):
        return wanted
    return prepared.kinds[job.kind]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m feldblick_analyse")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("worker", help="Aufträge über das Worker-Protokoll bearbeiten")
    models = commands.add_parser("modelle", help="Modelle gegen die Sperre prüfen")
    models.add_argument("--probelauf", action="store_true", help="jedes Modell einmal ausführen")
    fetch = commands.add_parser("laden", help="fehlende Modelle nach der Sperre laden")
    fetch.add_argument("--nur", action="append", default=[], help="nur dieses Modell laden")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    # Die Bibliothek protokolliert jede Adresse samt Signatur der Eingaben. Signaturen gehören
    # nicht ins Protokoll, deshalb erst ab Warnungen.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if args.command == "laden":
        return _load_models(os.environ, args.nur)
    try:
        prepared = prepare(os.environ)
    except lock.ModelLockError as exc:
        for problem in exc.problems:
            print(problem, file=sys.stderr)
        print(
            "Der Start wird verweigert. Modelle mit `python -m feldblick_analyse laden` laden.",
            file=sys.stderr,
        )
        return 3
    except RuntimeConfigError as exc:
        print(f"Ungültige Angabe in {exc}", file=sys.stderr)
        return 2
    if args.command == "modelle":
        print(f"Gerät: {prepared.runtime.describe()}")
        for name in prepared.models:
            print(f"{name}: geprüft, Revision {prepared.store.revision(name)}")
        if args.probelauf:
            for name in prepared.models:
                result = run_probe(prepared.store, name)
                print(
                    f"{name}: geladen in {result.load_seconds} s, "
                    f"ausgeführt in {result.run_seconds} s, {result.summary}"
                )
        return 0
    return asyncio.run(_worker(prepared, os.environ))


if __name__ == "__main__":
    raise SystemExit(main())

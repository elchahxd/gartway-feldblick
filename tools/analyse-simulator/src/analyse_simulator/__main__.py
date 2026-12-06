"""Startet den Simulator als Worker: `make sim` oder `python -m analyse_simulator`.

Umgebung:
- `FELDBLICK_URL` Adresse der Anwendung, Standard `http://127.0.0.1:8000`
- `WORKER_TOKEN` Worker-Token (Pflicht)
- `SIM_WORKER_ID` Kennung, Standard `simulator-<Rechnername>`
- `SIM_QUEUES` Warteschlangen, Standard `CPU,GPU`
- `SIM_SZENARIO` Standardszenario, Standard `normal`
- `SIM_KALTSTART_SEKUNDEN` Dauer des Kaltstarts, Standard 10
- `SIM_LEERLAUF_SEKUNDEN` beendet den Simulator nach so langem Leerlauf
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import socket
import sys
import tempfile
from pathlib import Path

from analyse_simulator import __version__
from analyse_simulator.scenarios import SCENARIOS, SimulatedCrashError
from analyse_simulator.worker import Simulator
from feldblick_protokoll import ANALYSIS_KINDS, Capabilities
from feldblick_protokoll.client import WorkerClient
from feldblick_protokoll.loop import run

log = logging.getLogger("feldblick.simulator")


async def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    token = os.environ.get("WORKER_TOKEN", "")
    if not token:
        print("WORKER_TOKEN fehlt.", file=sys.stderr)
        return 2
    scenario = os.environ.get("SIM_SZENARIO", "normal")
    if scenario not in SCENARIOS:
        print(f"SIM_SZENARIO muss einer von {', '.join(SCENARIOS)} sein.", file=sys.stderr)
        return 2
    worker_id = os.environ.get("SIM_WORKER_ID", f"simulator-{socket.gethostname()}")
    queues = [q.strip() for q in os.environ.get("SIM_QUEUES", "CPU,GPU").split(",") if q.strip()]
    idle = os.environ.get("SIM_LEERLAUF_SEKUNDEN")
    workdir = Path(tempfile.mkdtemp(prefix="feldblick-sim-"))
    simulator = Simulator(
        worker_id,
        workdir,
        scenario=scenario,
        cold_start_seconds=float(os.environ.get("SIM_KALTSTART_SEKUNDEN", "10")),
    )
    capabilities = Capabilities(
        worker_id=worker_id,
        queues=queues,
        kinds=sorted(ANALYSIS_KINDS),
        device="cpu",
        code_version=__version__,
    )
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    url = os.environ.get("FELDBLICK_URL", "http://127.0.0.1:8000")
    async with WorkerClient(url, token, capabilities) as client:
        await simulator.warm_up()
        log.info("simulator_bereit %s %s", worker_id, scenario)
        while not stop.is_set():
            try:
                await run(
                    client,
                    simulator.analyse,
                    workdir,
                    stop=stop,
                    idle_exit_seconds=float(idle) if idle else None,
                )
                break
            except SimulatedCrashError:
                log.warning("simulierter_absturz, Neustart")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

"""Startet den App-Worker: `python -m feldblick.worker`."""

from __future__ import annotations

import asyncio
import signal

from feldblick.config import load_or_exit
from feldblick.db import session as db_session
from feldblick.logs import configure_logging
from feldblick.worker import run


async def _main() -> None:
    settings = load_or_exit()
    configure_logging(settings.log_level)
    db_session.configure(settings.database_url.get_secret_value())
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    try:
        await run(settings, stop)
    finally:
        await db_session.dispose()


if __name__ == "__main__":
    asyncio.run(_main())

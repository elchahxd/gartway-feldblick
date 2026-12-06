"""Absichtlich unsichere Beispieldatei für app/tests/test_ausgaben.py."""

import logging
import os

log = logging.getLogger(__name__)
print(os.environ)  # befund
log.info("umgebung %s", dict(os.environ))  # befund
print(os.environ.get("HOME"))
print(os.environ["HOME"])

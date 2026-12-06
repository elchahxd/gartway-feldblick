"""Kurzlebige signierte Adressen für Eingaben der Analyse-Worker.

Die Signatur bindet Auftrag, Dateiname und Ablaufzeit. Der Schlüssel wird aus
`SESSION_SECRET` mit eigenem Zweck abgeleitet.
"""

from __future__ import annotations

import hashlib
import hmac
import time

from feldblick.config import Settings

INPUT_TTL_SECONDS = 600
PURPOSE = b"feldblick-worker-eingabe"


def _key(settings: Settings) -> bytes:
    secret = settings.session_secret.get_secret_value().encode("utf-8")
    return hmac.new(secret, PURPOSE, hashlib.sha256).digest()


def signature(settings: Settings, job_id: str, name: str, expires: int) -> str:
    message = f"{job_id}:{name}:{expires}".encode()
    return hmac.new(_key(settings), message, hashlib.sha256).hexdigest()


def input_path(
    settings: Settings,
    job_id: str,
    name: str,
    *,
    ttl: int = INPUT_TTL_SECONDS,
    now: float | None = None,
) -> str:
    expires = int((now if now is not None else time.time()) + ttl)
    sig = signature(settings, job_id, name, expires)
    return f"/api/intern/v1/worker/input/{job_id}/{name}?expires={expires}&sig={sig}"


def verify(
    settings: Settings, job_id: str, name: str, expires: int, sig: str, *, now: float | None = None
) -> bool:
    if expires < (now if now is not None else time.time()):
        return False
    return hmac.compare_digest(signature(settings, job_id, name, expires), sig)

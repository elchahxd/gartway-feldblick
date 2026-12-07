"""Strukturierte Protokolle im JSON-Format mit Schwärzung.

Protokolle enthalten nie Passwörter, Sitzungskennungen, API-Schlüssel,
Worker-Token, Cloud-Zugangsdaten, CSRF-Token oder Zugänge öffentlicher Freigaben.
Pfade von Freigaben stehen dort nur als Vorlage. Koordinaten stehen nur auf
eine Rasterzelle verallgemeinert im Protokoll. Ausnahmen werden nur mit Typ
und Ort protokolliert, nicht mit ihrer Meldung, weil Meldungen fremder
Bibliotheken Eingabewerte enthalten können.
"""

from __future__ import annotations

import contextvars
import json
import logging
import re
import sys
import traceback
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)
job_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("job_id", default=None)

REDACTED = "[geschwärzt]"

_SENSITIVE_KEY = re.compile(
    r"(pass(word|wort)?|pwd|secret|geheim|token|csrf|cookie|authorization|api[-_]?key|"
    r"apikey|session[-_]?(id|key|secret|token)?|credential|set-cookie|x-api-key|"
    r"private[-_]?key|access[-_]?key|client[-_]?secret|signature)",
    re.IGNORECASE,
)
# Zahlen von Tokens sind keine Geheimnisse, obwohl ihr Name „token“ enthält.
_TOKEN_COUNT = re.compile(
    r"^((prompt|completion|total|context|max|max_new|eingabe|ausgabe)_)?tokens$", re.I
)
# Inhalte, die nie protokolliert werden, auch nicht geschwärzt mit Länge.
_CONTENT_KEY = re.compile(r"^(text|body|content|prompt|comment|kommentar)$", re.I)

# Rasterweite in Grad, auf die Koordinaten im Betriebsprotokoll verallgemeinert werden.
GRID_DEGREES = 0.05
_LAT_KEY = re.compile(r"^(lat|latitude|breite|decimallatitude|y_wgs84)$", re.I)
_LON_KEY = re.compile(r"^(lon|lng|long|longitude|laenge|decimallongitude|x_wgs84)$", re.I)
_COORD_QUERY = re.compile(
    r"(?P<key>[?&;](?:lat|lon|lng|latitude|longitude|decimalLatitude|decimalLongitude)=)"
    r"(?P<value>-?\d{1,3}\.\d+)",
    re.I,
)
_COORD_PAIR = re.compile(r"(?P<a>-?\d{1,3}\.\d{3,})(?P<sep>\s*[, ]\s*)(?P<b>-?\d{1,3}\.\d{3,})")


def generalize_coordinate(value: float, grid: float = GRID_DEGREES) -> float:
    """Mittelpunkt der Rasterzelle, in der ein Koordinatenwert liegt."""
    import math

    cell = math.floor(value / grid)
    return round((cell + 0.5) * grid, 6)


def _generalize_match(text: str) -> str:
    return f"{generalize_coordinate(float(text)):.3f}"


def generalize_coordinates_in_text(value: str) -> str:
    """Ersetzt genaue Koordinaten in Adressen und Koordinatenpaaren durch Rasterzellen."""
    value = _COORD_QUERY.sub(lambda m: m.group("key") + _generalize_match(m.group("value")), value)
    return _COORD_PAIR.sub(
        lambda m: (
            _generalize_match(m.group("a")) + m.group("sep") + _generalize_match(m.group("b"))
        ),
        value,
    )


_URL_USERINFO = re.compile(r"(?P<scheme>[a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@", re.I)
_QUERY_SECRET = re.compile(
    r"(?P<key>[?&;](?:password|passwort|token|api[_-]?key|apikey|secret|csrf[_-]?token|"
    r"session|sid|access_token|code|zugang|sig|signature)=)[^&#\s]*",
    re.I,
)
# Der Zugang einer öffentlichen Freigabe steht im Pfad der Leseansicht und ihrer Daten.
_SHARE_PATHS = (
    (re.compile(r"(?P<prefix>/oeffentlich/)/*[^/?#\s\"'<>]+", re.I), "{zugang}"),
    (re.compile(r"(?P<prefix>/api/v1/public/)/*[^/?#\s\"'<>]+", re.I), "{token}"),
)
_BEARER = re.compile(r"(?P<key>\b(?:bearer|basic|token)\s+)[A-Za-z0-9._~+/=-]{6,}", re.I)
_HEADER = re.compile(
    r"(?P<key>\b(?:cookie|set-cookie|authorization|x-api-key|x-csrf-token)\s*[:=]\s*)[^\n,;]+",
    re.I,
)


def redact_path(value: str) -> str:
    """Ersetzt Zugänge öffentlicher Freigaben in Pfaden durch die Vorlage der Route."""
    for pattern, template in _SHARE_PATHS:
        value = pattern.sub(r"\g<prefix>" + template, value)
    return value


def redact_text(value: str) -> str:
    """Schwärzt Zugangsdaten in Adressen, Pfaden, Kopfzeilen und Token-Angaben."""
    value = redact_path(generalize_coordinates_in_text(value))
    value = _URL_USERINFO.sub(lambda m: f"{m.group('scheme')}{REDACTED}@", value)
    value = _QUERY_SECRET.sub(lambda m: f"{m.group('key')}{REDACTED}", value)
    value = _HEADER.sub(lambda m: f"{m.group('key')}{REDACTED}", value)
    return _BEARER.sub(lambda m: f"{m.group('key')}{REDACTED}", value)


def redact(value: Any, depth: int = 0) -> Any:
    """Schwärzt rekursiv sensible Schlüssel und Werte in verschachtelten Objekten."""
    if depth > 12:
        return REDACTED
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for key, item in value.items():
            name = str(key)
            if _TOKEN_COUNT.match(name) and isinstance(item, int):
                result[name] = item
            elif _CONTENT_KEY.match(name) or _SENSITIVE_KEY.search(name):
                result[name] = REDACTED
            elif (_LAT_KEY.match(name) or _LON_KEY.match(name)) and isinstance(item, int | float):
                result[name] = generalize_coordinate(float(item))
            else:
                result[name] = redact(item, depth + 1)
        return result
    if isinstance(value, list | tuple | set):
        return [redact(item, depth + 1) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, int | float | bool) or value is None:
        return value
    return redact_text(type(value).__name__)


def describe_exception(exc: BaseException) -> dict[str, Any]:
    """Typ und Aufrufstelle einer Ausnahme, ohne ihre Meldung."""
    frames = traceback.extract_tb(exc.__traceback__)[-6:]
    chain: list[str] = []
    current: BaseException | None = exc
    while current is not None and len(chain) < 4:
        chain.append(type(current).__module__ + "." + type(current).__qualname__)
        current = current.__cause__ or current.__context__
    return {
        "type": chain[0],
        "chain": chain[1:],
        "frames": [f"{f.filename.rsplit('/', 1)[-1]}:{f.lineno}:{f.name}" for f in frames],
    }


_RESERVED = set(vars(logging.LogRecord("", 0, "", 0, "", None, None))) | {"message", "asctime"}


def _safe_argument(value: Any) -> Any:
    """Argumente fremder Bibliotheken: Zahlen und kurze technische Angaben wie Adressen bleiben,
    längere Texte könnten Inhalte tragen und werden geschwärzt."""
    if isinstance(value, bool | int | float):
        return value
    text = str(value)
    if len(text) <= 100 and "\n" not in text and text.count(" ") <= 2:
        return text
    return REDACTED


def _event(record: logging.LogRecord) -> str:
    if not record.args:
        return record.getMessage()
    args = record.args
    try:
        if isinstance(args, dict):
            return str(record.msg) % {k: _safe_argument(v) for k, v in args.items()}
        return str(record.msg) % tuple(_safe_argument(v) for v in args)
    except (TypeError, ValueError):
        return str(record.msg)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "event": redact_text(_event(record)),
        }
        request_id = request_id_var.get()
        job_id = job_id_var.get()
        if request_id:
            entry["request_id"] = request_id
        if job_id:
            entry["job_id"] = job_id
        extra = {k: v for k, v in record.__dict__.items() if k not in _RESERVED}
        if extra:
            entry.update(redact(extra))
        if record.exc_info and record.exc_info[1] is not None:
            entry["exception"] = describe_exception(record.exc_info[1])
        return json.dumps(entry, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO", stream: Any = None) -> None:
    """Richtet das Wurzelprotokoll mit JSON-Ausgabe ein."""
    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    for existing in list(root.handlers):
        root.removeHandler(existing)
    root.addHandler(handler)
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers = []
        logging.getLogger(name).propagate = True
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("rasterio").setLevel(logging.WARNING)
    logging.getLogger("PIL").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)

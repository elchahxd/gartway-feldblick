"""Technische Konfiguration aus Umgebungsvariablen mit Prüfung beim Start.

Fehlermeldungen nennen immer die Variable und nie ihren Wert.
"""

from __future__ import annotations

import enum
import hashlib
import ipaddress
import os
import re
import socket
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SecretStr,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

TIMEZONE = ZoneInfo("Europe/Berlin")


def utcnow() -> datetime:
    """Aktueller Zeitpunkt in UTC. So wird gespeichert."""
    return datetime.now(UTC)


def now() -> datetime:
    """Aktueller Zeitpunkt in Europe/Berlin. So wird angezeigt und gerechnet."""
    return datetime.now(TIMEZONE)


def today() -> date:
    """Heutiges Datum in Europe/Berlin."""
    return now().date()


def to_local(value: datetime) -> datetime:
    """Wandelt einen Zeitpunkt nach Europe/Berlin. Naive Werte gelten als UTC."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(TIMEZONE)


class ConfigurationError(Exception):
    """Ungültige Konfiguration. Die Meldung enthält keine Werte."""

    def __init__(self, messages: Sequence[str]) -> None:
        self.messages = list(messages)
        super().__init__("\n".join(self.messages))


# --- Einstufung von Endpunkten ------------------------------------------------


class EndpointClass(enum.StrEnum):
    LOCAL = "local"
    EXTERNAL = "external"


@dataclass(frozen=True)
class EndpointClassification:
    host: str
    classification: EndpointClass
    reason: str


Resolver = Callable[[str], list[str]]

_LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa")
_SHARED_NET = ipaddress.ip_network("100.64.0.0/10")


def default_resolver(host: str) -> list[str]:
    """Löst einen Namen auf alle Adressen auf. Fehler ergeben eine leere Liste."""
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except OSError:
        return []
    return sorted({str(info[4][0]) for info in infos})


def is_local_address(value: str) -> bool:
    """Loopback, private, verbindungslokale und gemeinsam genutzte Adressbereiche."""
    try:
        addr = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    if addr.is_loopback or addr.is_link_local:
        return True
    if isinstance(addr, ipaddress.IPv4Address) and addr in _SHARED_NET:
        return True
    return bool(addr.is_private and not addr.is_unspecified and not addr.is_reserved)


_IPV4_PART = re.compile(r"^(0x[0-9a-f]*|0[0-7]*|[1-9][0-9]*)$", re.ASCII)
_HOST_LABEL = re.compile(r"^[a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?$", re.ASCII)
_NUMBER_LIKE = re.compile(r"^(0x.*|[0-9]+)$", re.ASCII)


def ipv4_any_notation(host: str) -> ipaddress.IPv4Address | None:
    """IPv4-Adresse in jeder Schreibweise, die Programme beim Verbinden annehmen.

    Ein bis vier Teile, jeder dezimal, hexadezimal mit `0x` oder oktal mit führender 0. Der
    letzte Teil füllt die übrigen Bytes, `127.1` ist 127.0.0.1 und `134744072` ist 8.8.8.8.
    """
    parts = host.lower().split(".")
    if not 1 <= len(parts) <= 4 or not all(_IPV4_PART.match(part) for part in parts):
        return None
    values = []
    for part in parts:
        if part.startswith("0x"):
            values.append(int(part[2:] or "0", 16))
        elif part.startswith("0") and len(part) > 1:
            values.append(int(part, 8))
        else:
            values.append(int(part))
    *head, last = values
    if any(value > 255 for value in head) or last >= 256 ** (5 - len(values)):
        return None
    number = last
    for index, value in enumerate(head):
        number += value << (8 * (3 - index))
    return ipaddress.IPv4Address(number)


def _address(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return ipv4_any_notation(host)


def _normalized_host(host: str) -> str | None:
    """Host in Kleinbuchstaben und ASCII, wie ihn ein Programm beim Verbinden nutzt."""
    host = host.strip().lower().rstrip(".")
    if host.isascii():
        return host
    try:
        return host.encode("idna").decode("ascii").lower().rstrip(".")
    except UnicodeError:
        return None


def classify_endpoint(url: str, resolver: Resolver = default_resolver) -> EndpointClassification:
    """Stuft einen Endpunkt als lokal oder extern ein.

    Lokal sind localhost, Loopback, private Adressbereiche, Namen, die ausschließlich auf
    private Adressen auflösen, und nicht auflösbare Dienstnamen ohne Punkt (Compose-Netz) oder
    in lokalen Namensräumen. Adressen zählen in jeder Schreibweise. Alles andere gilt als
    extern, auch ein Host, der sich nicht eindeutig lesen lässt.
    """
    parts = urlsplit(url)
    if parts.scheme == "pmtiles" or parts.scheme == "file":
        return EndpointClassification("", EndpointClass.LOCAL, "lokale Datei")
    host = _normalized_host(parts.hostname or "")
    if host is None:
        return EndpointClassification("", EndpointClass.EXTERNAL, "Host nicht lesbar")
    if not host:
        return EndpointClassification(host, EndpointClass.EXTERNAL, "kein Host")
    address = _address(host)
    if address is not None:
        if is_local_address(str(address)):
            return EndpointClassification(host, EndpointClass.LOCAL, "private Adresse")
        return EndpointClassification(host, EndpointClass.EXTERNAL, "öffentliche Adresse")
    if host == "localhost" or host.endswith(".localhost"):
        return EndpointClassification(host, EndpointClass.LOCAL, "localhost")
    labels = host.split(".")
    if len(host) > 253 or not all(_HOST_LABEL.match(label) for label in labels):
        return EndpointClassification(host, EndpointClass.EXTERNAL, "Host nicht lesbar")
    if _NUMBER_LIKE.match(labels[-1]):
        return EndpointClassification(host, EndpointClass.EXTERNAL, "Zahl ohne gültige Adresse")
    addresses = resolver(host)
    if addresses and all(is_local_address(a) for a in addresses):
        return EndpointClassification(host, EndpointClass.LOCAL, "löst auf private Adressen auf")
    if addresses:
        return EndpointClassification(
            host, EndpointClass.EXTERNAL, "löst auf öffentliche Adressen auf"
        )
    if "." not in host:
        return EndpointClassification(host, EndpointClass.LOCAL, "Dienstname im lokalen Netz")
    if host.endswith(_LOCAL_SUFFIXES):
        return EndpointClassification(host, EndpointClass.LOCAL, "lokaler Namensraum")
    return EndpointClassification(host, EndpointClass.EXTERNAL, "nicht auflösbar")


# --- Einstellungen ------------------------------------------------------------


def _split_list(value: Any) -> Any:
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    return value


def _empty_to_none(value: Any) -> Any:
    if isinstance(value, str) and not value.strip():
        return None
    return value


StrList = Annotated[list[str], BeforeValidator(_split_list)]
OptionalStr = Annotated[str | None, BeforeValidator(_empty_to_none)]
OptionalSecret = Annotated[SecretStr | None, BeforeValidator(_empty_to_none)]
OptionalPath = Annotated[Path | None, BeforeValidator(_empty_to_none)]

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
GpuProvider = Literal["none", "simulator", "gce", "scaleway"]

#: Externe Dienste, die einzeln freigegeben werden können.
KNOWN_SERVICES = (
    "gbif",
    "globi",
    "eol",
    "worldcover",
    "basemap",
    "basemap_world",
    "bfn",
    "webhooks",
)
#: basemap.world des BKG als zweite Grundkarte für Gebiete außerhalb der ersten.
BASEMAP_WORLD_URL = (
    "https://sgx.geodatenzentrum.de/gdz_basemapworld_vektor/styles/bm_web_wld_col.json"
)
#: Dienste, die ohne ausdrückliche Nennung in EXTERNAL_SERVICES aus bleiben.
OPT_IN_SERVICES = frozenset({"basemap_world"})
DEFAULT_SERVICES = tuple(name for name in KNOWN_SERVICES if name not in OPT_IN_SERVICES)
_LABEL = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
HOSTNAME = re.compile(rf"^(?=.{{1,253}}$){_LABEL}(\.{_LABEL})*$")
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,253}$")


def _check_http_url(value: str) -> str:
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ValueError("http_url")
    if parts.username or parts.password:
        raise ValueError("url_credentials")
    return value.rstrip("/")


def hash_token(token: str) -> str:
    """SHA-256 eines Worker-Tokens als Hex. Tokens sind zufällig und lang genug."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Settings(BaseModel):
    """Technische Konfiguration. Feldnamen entsprechen den Umgebungsvariablen."""

    model_config = ConfigDict(frozen=True, extra="ignore", populate_by_name=True)

    app_url: str = Field(alias="APP_URL")
    database_url: SecretStr = Field(alias="DATABASE_URL")
    session_secret: SecretStr = Field(alias="SESSION_SECRET")
    data_dir: Path = Field(alias="DATA_DIR")
    worker_tokens: StrList = Field(default_factory=list, alias="WORKER_TOKENS")

    gpu_provider: GpuProvider = Field(default="none", alias="GPU_PROVIDER")
    gpu_idle_minutes: int = Field(default=10, alias="GPU_IDLE_MINUTES", ge=1, le=240)
    gpu_budget_eur_month: float = Field(default=30.0, alias="GPU_BUDGET_EUR_MONTH", ge=0)
    gpu_price_eur_hour: float = Field(default=0.0, alias="GPU_PRICE_EUR_HOUR", ge=0)
    gpu_max_session_minutes: int = Field(
        default=240, alias="GPU_MAX_SESSION_MINUTES", ge=5, le=24 * 60
    )
    gpu_heartbeat_timeout_minutes: int = Field(
        default=15, alias="GPU_HEARTBEAT_TIMEOUT_MINUTES", ge=1, le=240
    )
    gpu_simulator_start_seconds: float = Field(
        default=5.0, alias="GPU_SIMULATOR_START_SECONDS", ge=0, le=3600
    )
    gce_project: OptionalStr = Field(default=None, alias="GCE_PROJECT")
    gce_zone: OptionalStr = Field(default=None, alias="GCE_ZONE")
    gce_instance: OptionalStr = Field(default=None, alias="GCE_INSTANCE")
    gce_credentials_file: OptionalPath = Field(default=None, alias="GCE_CREDENTIALS_FILE")
    scaleway_zone: OptionalStr = Field(default=None, alias="SCALEWAY_ZONE")
    scaleway_server_id: OptionalStr = Field(default=None, alias="SCALEWAY_SERVER_ID")
    scaleway_secret_key: OptionalSecret = Field(default=None, alias="SCALEWAY_SECRET_KEY")

    llm_base_url: str = Field(alias="LLM_BASE_URL")
    llm_model: str = Field(alias="LLM_MODEL", min_length=1)
    llm_context_tokens: int = Field(alias="LLM_CONTEXT_TOKENS", ge=1024, le=1_048_576)
    llm_embedding_model: OptionalStr = Field(default=None, alias="LLM_EMBEDDING_MODEL")
    llm_api_key: OptionalSecret = Field(default=None, alias="LLM_API_KEY")
    llm_max_concurrency: int = Field(default=1, alias="LLM_MAX_CONCURRENCY", ge=1, le=64)
    llm_timeout_seconds: float = Field(default=180.0, alias="LLM_TIMEOUT_SECONDS", gt=0)
    allow_external_llm: bool = Field(default=False, alias="ALLOW_EXTERNAL_LLM")

    external_services: StrList = Field(
        default_factory=lambda: list(DEFAULT_SERVICES), alias="EXTERNAL_SERVICES"
    )
    offline_mode: bool = Field(default=False, alias="OFFLINE_MODE")
    webhook_hosts: StrList = Field(default_factory=list, alias="WEBHOOK_HOSTS")
    gbif_api_url: str = Field(default="https://api.gbif.org/v1", alias="GBIF_API_URL")
    worldcover_url: str = Field(
        default=(
            "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
            "ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"
        ),
        alias="WORLDCOVER_URL",
    )
    bfn_wfs_url: str = Field(
        default="https://geodienste.bfn.de/ogc/wfs/schutzgebiet", alias="BFN_WFS_URL"
    )
    basemap_url: str = Field(
        default="https://sgx.geodatenzentrum.de/gdz_basemapde_vektor/styles/bm_web_col.json",
        alias="BASEMAP_URL",
    )
    basemap_attribution: str | None = Field(
        default=None, alias="BASEMAP_ATTRIBUTION", max_length=600
    )
    basemap_coverage: OptionalStr = Field(default=None, alias="BASEMAP_COVERAGE")
    basemap_world_url: str = Field(
        default=BASEMAP_WORLD_URL,
        alias="BASEMAP_WORLD_URL",
    )
    basemap_world_attribution: str | None = Field(
        default=None, alias="BASEMAP_WORLD_ATTRIBUTION", max_length=600
    )
    basemap_world_maxzoom: int = Field(default=19, alias="BASEMAP_WORLD_MAXZOOM", ge=0, le=22)
    upload_max_bytes: int = Field(
        default=200 * 1024 * 1024, alias="UPLOAD_MAX_BYTES", ge=1024, le=8 * 1024**3
    )
    upload_max_pixels: int = Field(
        default=400_000_000, alias="UPLOAD_MAX_PIXELS", ge=10_000, le=4_000_000_000
    )
    request_limit_per_minute: int = Field(
        default=600, alias="REQUEST_LIMIT_PER_MINUTE", ge=0, le=100_000
    )
    log_level: LogLevel = Field(default="INFO", alias="LOG_LEVEL")
    session_idle_minutes: int = Field(default=60, alias="SESSION_IDLE_MINUTES", ge=5, le=1440)
    session_max_hours: int = Field(default=12, alias="SESSION_MAX_HOURS", ge=1, le=168)
    instance_config_file: OptionalPath = Field(default=None, alias="INSTANCE_CONFIG_FILE")
    analysis_pathways_file: OptionalPath = Field(default=None, alias="ANALYSIS_PATHWAYS_FILE")
    object_sets_file: OptionalPath = Field(default=None, alias="OBJECT_SETS_FILE")
    datasets_dir: OptionalPath = Field(default=None, alias="PRUEFSAETZE_DIR")

    # Benachrichtigung bei Störungen. Ohne Empfänger und ohne Webhook bleibt sie aus.
    alert_emails: StrList = Field(default_factory=list, alias="ALERT_EMAILS")
    alert_webhook_url: OptionalStr = Field(default=None, alias="ALERT_WEBHOOK_URL")
    smtp_host: OptionalStr = Field(default=None, alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT", ge=1, le=65535)
    smtp_security: Literal["starttls", "tls", "keine"] = Field(
        default="starttls", alias="SMTP_SECURITY"
    )
    smtp_user: OptionalStr = Field(default=None, alias="SMTP_USER")
    smtp_password: OptionalSecret = Field(default=None, alias="SMTP_PASSWORD")
    smtp_from: OptionalStr = Field(default=None, alias="SMTP_FROM")

    @field_validator("app_url", "llm_base_url", "gbif_api_url", "bfn_wfs_url")
    @classmethod
    def _url(cls, value: str) -> str:
        return _check_http_url(value)

    @field_validator("alert_webhook_url")
    @classmethod
    def _alert_webhook(cls, value: str | None) -> str | None:
        return _check_http_url(value) if value else None

    @field_validator("alert_emails")
    @classmethod
    def _alert_emails(cls, value: list[str]) -> list[str]:
        for address in value:
            if not EMAIL.match(address):
                raise ValueError("email")
        return value

    @field_validator("basemap_url")
    @classmethod
    def _basemap(cls, value: str) -> str:
        if value.startswith("pmtiles://"):
            return value
        return _check_http_url(value)

    @field_validator("basemap_world_url")
    @classmethod
    def _basemap_world(cls, value: str) -> str:
        """Stildatei oder Vorlage für Rasterkacheln mit {z}, {x} und {y}."""
        marks = [mark in value for mark in ("{z}", "{x}", "{y}")]
        if any(marks) and not all(marks):
            raise ValueError("tile_template")
        plain = value.replace("{z}", "0").replace("{x}", "0").replace("{y}", "0")
        if "{" in plain or "}" in plain:
            raise ValueError("tile_template")
        _check_http_url(plain)
        return value

    @field_validator("basemap_coverage")
    @classmethod
    def _basemap_coverage(cls, value: str | None, info: ValidationInfo) -> str | None:
        from feldblick.geo import coverage

        coverage.resolve(value, str(info.data.get("basemap_url", "")))
        return value

    @field_validator("database_url")
    @classmethod
    def _database_url(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        scheme = raw.split("://", 1)[0] if "://" in raw else ""
        if scheme not in {"postgresql", "postgresql+asyncpg", "postgres"}:
            raise ValueError("database_scheme")
        rest = raw.split("://", 1)[1]
        return SecretStr("postgresql+asyncpg://" + rest)

    @field_validator("session_secret")
    @classmethod
    def _session_secret(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("secret_length")
        return value

    @field_validator("worker_tokens")
    @classmethod
    def _worker_tokens(cls, value: list[str]) -> list[str]:
        result = []
        for entry in value:
            digest = entry.strip().lower()
            if digest.startswith("sha256:"):
                digest = digest[7:]
            if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                raise ValueError("token_hash")
            result.append(digest)
        return result

    @field_validator("webhook_hosts")
    @classmethod
    def _webhook_hosts(cls, value: list[str]) -> list[str]:
        result = set()
        for name in value:
            host = name.strip().lower()
            if not HOSTNAME.match(host):
                raise ValueError("webhook_host")
            result.add(host)
        return sorted(result)

    @field_validator("external_services")
    @classmethod
    def _services(cls, value: list[str]) -> list[str]:
        result = []
        for name in value:
            key = name.strip().lower()
            if key == "keine":
                continue
            if key not in KNOWN_SERVICES:
                raise ValueError("service_list")
            result.append(key)
        return sorted(set(result))

    @model_validator(mode="after")
    def _provider(self) -> Settings:
        if self.gpu_provider == "gce":
            missing = [
                name
                for name, value in (
                    ("GCE_PROJECT", self.gce_project),
                    ("GCE_ZONE", self.gce_zone),
                    ("GCE_INSTANCE", self.gce_instance),
                )
                if not value
            ]
            if missing:
                raise ValueError("gce:" + ",".join(missing))
        if self.gpu_provider == "scaleway":
            missing = [
                name
                for name, value in (
                    ("SCALEWAY_ZONE", self.scaleway_zone),
                    ("SCALEWAY_SERVER_ID", self.scaleway_server_id),
                    ("SCALEWAY_SECRET_KEY", self.scaleway_secret_key),
                )
                if not value
            ]
            if missing:
                raise ValueError("scaleway:" + ",".join(missing))
        # Eine eigene zweite Grundkarte braucht ihre eigene Namensnennung am Kartenrand.
        if (
            "basemap_world" in self.external_services
            and self.basemap_world_url != BASEMAP_WORLD_URL
            and not (self.basemap_world_attribution or "").strip()
        ):
            raise ValueError("world_attribution")
        return self

    @field_validator("worldcover_url")
    @classmethod
    def _worldcover(cls, value: str) -> str:
        if "{tile}" not in value:
            raise ValueError("worldcover_tile")
        _check_http_url(value.replace("{tile}", "N00E000"))
        return value

    @property
    def datasets_root(self) -> Path:
        """Verzeichnis der Bilddateien der Prüfsätze."""
        return self.datasets_dir or self.data_dir / "pruefsaetze"

    def service_enabled(self, name: str) -> bool:
        """Ein Dienst ist freigegeben und die Instanz nicht im Offline-Betrieb."""
        return name in self.external_services and not self.offline_mode

    def worker_token_valid(self, token: str) -> bool:
        import hmac

        digest = hash_token(token)
        return any(hmac.compare_digest(digest, known) for known in self.worker_tokens)

    def endpoints(self) -> dict[str, str]:
        """Konfigurierte Endpunkte nach Variablenname."""
        return {"LLM_BASE_URL": self.llm_base_url, "BASEMAP_URL": self.basemap_url}


_MESSAGES = {
    "missing": "fehlt",
    "http_url": "muss eine Adresse mit http:// oder https:// und Host sein",
    "url_credentials": "darf keine Zugangsdaten in der Adresse enthalten",
    "database_scheme": "muss mit postgresql:// oder postgresql+asyncpg:// beginnen",
    "secret_length": "muss mindestens 32 Zeichen lang sein",
    "token_hash": "muss eine durch Kommas getrennte Liste von SHA-256-Hashes (64 Hexzeichen) sein",
    "service_list": (
        "darf nur gbif, globi, eol, worldcover, basemap, basemap_world, bfn, webhooks "
        "und keine enthalten"
    ),
    "tile_template": (
        "muss eine Stildatei nennen oder eine Vorlage für Kacheln mit {z}, {x} und {y}"
    ),
    "basemap_coverage": (
        "muss deutschland, welt, vier Zahlen West,Süd,Ost,Nord in Grad oder der Pfad "
        "einer GeoJSON-Datei mit einem Polygon oder Multipolygon in WGS 84 sein"
    ),
    "basemap_coverage_size": ("nennt ein zu großes Gebiet, erlaubt sind 2 MB und 20000 Punkte"),
    "worldcover_tile": "muss den Platzhalter {tile} für die Kachel enthalten",
    "email": "muss eine durch Kommas getrennte Liste von E-Mail-Adressen sein",
    "int_parsing": "muss eine ganze Zahl sein",
    "int_type": "muss eine ganze Zahl sein",
    "float_parsing": "muss eine Zahl sein",
    "float_type": "muss eine Zahl sein",
    "bool_parsing": "muss true oder false sein",
    "bool_type": "muss true oder false sein",
    "greater_than_equal": "ist zu klein",
    "greater_than": "ist zu klein",
    "less_than_equal": "ist zu groß",
    "string_too_short": "darf nicht leer sein",
    "literal_error": "hat einen nicht erlaubten Wert",
    "string_type": "muss ein Text sein",
    "path_type": "muss ein Verzeichnispfad sein",
}

_ALLOWED_LITERALS = {
    "LOG_LEVEL": "DEBUG, INFO, WARNING oder ERROR",
    "GPU_PROVIDER": "none, simulator, gce oder scaleway",
    "SMTP_SECURITY": "starttls, tls oder keine",
}


def _describe(error: Mapping[str, Any]) -> list[str]:
    """Formt einen Pydantic-Fehler in deutsche Meldungen ohne Wert um."""
    loc = error.get("loc") or ()
    variable = str(loc[0]) if loc else ""
    kind = str(error.get("type", ""))
    if kind == "value_error":
        ctx_error = error.get("ctx", {}).get("error")
        kind = str(ctx_error) if ctx_error is not None else kind
    if kind.startswith(("gce:", "scaleway:")):
        provider, names = kind.split(":", 1)
        return [
            f"Die Umgebungsvariable {name} fehlt, sie ist für GPU_PROVIDER={provider} nötig."
            for name in names.split(",")
        ]
    if kind == "world_attribution":
        return [
            "Die Umgebungsvariable BASEMAP_WORLD_ATTRIBUTION fehlt, sie ist für eine eigene "
            "zweite Grundkarte in BASEMAP_WORLD_URL nötig."
        ]
    text = _MESSAGES.get(kind, "ist ungültig")
    if kind == "literal_error" and variable in _ALLOWED_LITERALS:
        text = f"muss {_ALLOWED_LITERALS[variable]} sein"
    return [f"Die Umgebungsvariable {variable or 'unbekannt'} {text}."]


def _alias_names() -> set[str]:
    return {str(field.alias) for field in Settings.model_fields.values() if field.alias}


def parse_settings(
    environ: Mapping[str, str] | None = None, resolver: Resolver = default_resolver
) -> Settings:
    """Liest und prüft die Konfiguration. Wirft ConfigurationError ohne Werte.

    Jede Variable NAME kann statt in der Umgebung in einer Datei stehen, deren Pfad NAME_FILE
    nennt. So bleiben Geheimnisse in Containern aus der Umgebung heraus.
    """
    source = os.environ if environ is None else environ
    names = _alias_names()
    data = {key: value for key, value in source.items() if key in names}
    unreadable = []
    for name in sorted(names - data.keys()):
        path = source.get(f"{name}_FILE")
        if not path:
            continue
        try:
            data[name] = Path(path).read_text(encoding="utf-8").strip()
        except OSError:
            unreadable.append(f"Die Datei aus {name}_FILE ist nicht lesbar.")
    if unreadable:
        raise ConfigurationError(unreadable)
    try:
        settings = Settings.model_validate(data)
    except ValidationError as exc:
        errors = exc.errors(include_input=False, include_url=False)
        messages = [m for e in errors for m in _describe(e)]
        raise ConfigurationError(messages) from None
    result = classify_endpoint(settings.llm_base_url, resolver)
    if result.classification is EndpointClass.EXTERNAL and not settings.allow_external_llm:
        raise ConfigurationError(
            [
                f"Der Sprachmodell-Endpunkt in LLM_BASE_URL ist extern ({result.reason}). "
                "Externe Endpunkte sind nur mit ALLOW_EXTERNAL_LLM=true erlaubt."
            ]
        )
    return settings


def endpoint_classes(
    settings: Settings, resolver: Resolver = default_resolver
) -> dict[str, EndpointClassification]:
    return {name: classify_endpoint(url, resolver) for name, url in settings.endpoints().items()}


_cached: Settings | None = None


def get_settings() -> Settings:
    """Einmal geprüfte Konfiguration des Prozesses."""
    global _cached
    if _cached is None:
        _cached = parse_settings()
    return _cached


def override_settings(settings: Settings | None) -> None:
    """Setzt die Konfiguration des Prozesses, etwa in Tests."""
    global _cached
    _cached = settings


def load_or_exit() -> Settings:
    """Startprüfung. Bei einem Fehler endet der Prozess mit deutscher Meldung.

    Geprüft werden die Umgebungsvariablen und die Regeldateien der Analysewege und der
    Objektsätze."""
    from feldblick.analysis import pathways

    try:
        settings = get_settings()
    except ConfigurationError as exc:
        sys.stderr.write("Die Konfiguration ist ungültig.\n")
        for message in exc.messages:
            sys.stderr.write(f"  {message}\n")
        raise SystemExit(2) from None
    from feldblick.analysis import objects

    try:
        objects.configure(settings, pathways.configure(settings))
    except pathways.PathwaysError as exc:
        sys.stderr.write(f"Die Regeldatei {exc.path} ist ungültig.\n")
        for message in exc.messages:
            sys.stderr.write(f"  {message}\n")
        raise SystemExit(2) from None
    return settings

"""Externe Informationsdienste mit Zwischenspeicher und verallgemeinerten Koordinaten.

Alle Anfragen an externe Dienste laufen über `client()`. Der Client setzt den
User-Agent, Zeitgrenzen, die Begrenzung je Host und die Wiederholung bei
vorübergehenden Fehlern (`feldblick.external.transport`). Welche Dienste es gibt,
wozu sie dienen und was an sie geht, steht in `SERVICES` und im Systemstatus.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING

import httpx

from feldblick import __version__
from feldblick.external.transport import ControlledTransport

if TYPE_CHECKING:
    from feldblick.config import Settings

PROJEKT = "+https://github.com/elchahxd/gartway-feldblick"


def user_agent(kontakt: str | None = None) -> str:
    """User-Agent mit dem Kontakt des Betreibers aus `BETREIBER_KONTAKT`, sonst nur dem Projekt."""
    wert = os.environ.get("BETREIBER_KONTAKT", "") if kontakt is None else kontakt
    wert = " ".join(wert.split())
    return (
        f"Feldblick/{__version__} ({wert}; {PROJEKT})"
        if wert
        else f"Feldblick/{__version__} ({PROJEKT})"
    )


USER_AGENT = user_agent()
TIMEOUT = httpx.Timeout(30.0, connect=10.0)

# Tests und Demo setzen hier eine Attrappe ein. Ohne Eintrag gilt der Standard von httpx.
TRANSPORT: httpx.AsyncBaseTransport | None = None


@dataclass(frozen=True)
class ServiceInfo:
    name: str
    purpose_de: str
    purpose_en: str
    sends_de: str
    sends_en: str
    license: str


SERVICES: tuple[ServiceInfo, ...] = (
    ServiceInfo(
        "gbif",
        "Nachweise im Umkreis als Vorwissen, Namensabgleich, Klassifikation, Namen und "
        "Gefährdungskategorie",
        "Nearby occurrences as prior, name matching, classification, names and threat category",
        "Mitte einer Rasterzelle oder wissenschaftliche Namen",
        "Centre of a grid cell or scientific names",
        "CC0 1.0 und CC BY 4.0 je Datensatz",
    ),
    ServiceInfo(
        "globi",
        "Dokumentierte Interaktionen bestätigter Taxa",
        "Documented interactions of confirmed taxa",
        "Wissenschaftliche Namen",
        "Scientific names",
        "je Studie, siehe Quellenangaben",
    ),
    ServiceInfo(
        "eol",
        "Seitenkennung und Verweis auf die Artseite",
        "Page identifier and link to the species page",
        "Wissenschaftliche Namen",
        "Scientific names",
        "je Inhalt, siehe Lizenzangabe",
    ),
    ServiceInfo(
        "worldcover",
        "Landbedeckung am Fundort",
        "Land cover at the location",
        "Bytebereiche einer Kachel von 3 mal 3 Grad, keine Koordinaten",
        "Byte ranges of a 3 by 3 degree tile, no coordinates",
        "CC BY 4.0",
    ),
    ServiceInfo(
        "basemap",
        "Grundkarte im Browser",
        "Base map in the browser",
        "Kartenausschnitt der Ansicht",
        "Map extent of the view",
        "CC BY 4.0",
    ),
    ServiceInfo(
        "basemap_world",
        "Zweite Grundkarte im Browser für Ausschnitte außerhalb des Gebiets der ersten",
        "Second base map in the browser for extents outside the area of the first",
        "Kartenausschnitt der Ansicht",
        "Map extent of the view",
        "CC BY 4.0, außerhalb Deutschlands ODbL 1.0",
    ),
    ServiceInfo(
        "bfn",
        "Schutzgebiete, nur beim Import",
        "Protected areas, import only",
        "Keine Ortsangaben, nur Ebenennamen",
        "No locations, only layer names",
        "dl-de/by-2-0",
    ),
    ServiceInfo(
        "webhooks",
        "Benachrichtigung eigener Systeme über fertige Aufträge, nur an Hosts aus WEBHOOK_HOSTS",
        "Notifying own systems about finished jobs, only to hosts from WEBHOOK_HOSTS",
        "Kennungen, Art und Status eines Auftrags, keine Orte und keine Fotos",
        "Identifiers, kind and status of a job, no locations and no photos",
        "keine Daten Dritter",
    ),
)


def service_bases(settings: Settings) -> dict[str, list[str]]:
    """Schema, Host und Port je Dienst aus der Konfiguration, etwa für die Verbindungsprüfung."""
    from feldblick.external.eol import API as EOL_API
    from feldblick.external.globi import API as GLOBI_API

    def base(url: str) -> str:
        parsed = httpx.URL(url.replace("{tile}", "N00E000").replace("pmtiles://", "https://"))
        return str(parsed.copy_with(path="/", query=None, fragment=None))

    return {
        "gbif": [base(settings.gbif_api_url)],
        "globi": [base(GLOBI_API)],
        "eol": [base(EOL_API)],
        "worldcover": [base(settings.worldcover_url)],
        "basemap": [base(settings.basemap_url)] if "://" in settings.basemap_url else [],
        "basemap_world": [base(settings.basemap_world_url.replace("{", "").replace("}", ""))],
        "bfn": [base(settings.bfn_wfs_url)],
        "webhooks": [f"https://{host}/" for host in settings.webhook_hosts],
    }


def service_hosts(settings: Settings) -> dict[str, list[str]]:
    """Hosts, mit denen jeder Dienst spricht, aus der Konfiguration."""
    return {
        name: [httpx.URL(url).host for url in urls]
        for name, urls in service_bases(settings).items()
    }


def client() -> httpx.AsyncClient:
    """HTTP-Client für externe Dienste, ohne Weiterleitungen und mit festen Zeitgrenzen."""
    inner = TRANSPORT if TRANSPORT is not None else httpx.AsyncHTTPTransport()
    return httpx.AsyncClient(
        transport=ControlledTransport(inner),
        timeout=TIMEOUT,
        follow_redirects=False,
        headers={"user-agent": USER_AGENT},
    )

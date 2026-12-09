"""Grundkarten der Oberfläche mit Namensnennung.

Die erste Grundkarte ist basemap.de des BKG oder eine eigene Stildatei. Die zweite Grundkarte
gilt außerhalb des Gebiets der ersten und ist nur nach Freigabe des Dienstes `basemap_world`
aktiv. Voreingestellt ist dafür basemap.world des BKG, das außerhalb Deutschlands Daten von
OpenStreetMap und Natural Earth zeigt.

Die Namensnennung steht am Kartenrand. In der Konfiguration wird `[Text](https://…)` zu einem
Verweis und `{jahr}` zum laufenden Jahr, weil die Lizenzgeber das Jahr des letzten Datenbezugs
verlangen und der Browser die Kacheln bei jedem Aufruf neu bezieht.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from feldblick.config import Settings

SERVICE = "basemap"
WORLD_SERVICE = "basemap_world"

_BKG = "[BKG](https://www.bkg.bund.de)"
_CC_BY = "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)"
_ODBL = "[ODbL v. 1.0](https://opendatacommons.org/licenses/odbl/1-0/)"
_SOURCES = (
    "https://sgx.geodatenzentrum.de/web_public/gdz/lizenz/deu/nutzungsbedingungen_basemapworld.pdf"
)

#: Quellenvermerk nach den Nutzungsbedingungen von basemap.de.
BASEMAP_DE = f"© GeoBasis-DE / {_BKG} ({{jahr}}) {_CC_BY}"
#: Quellenvermerk nach den Nutzungsbedingungen von basemap.world, gekürzt wie dort erlaubt:
#: die Datenquellen für Deutschland stehen im verlinkten Dokument.
BASEMAP_WORLD = (
    f"© basemap.de / {_BKG} ({{jahr}}) {_CC_BY}, außerhalb Deutschlands "
    f"© Open Street Map Mitwirkende {_ODBL}, © OpenMapTiles, [Datenquellen]({_SOURCES})"
)
BASEMAP_WORLD_EN = (
    f"© basemap.de / {_BKG} ({{jahr}}) {_CC_BY}, outside Germany "
    f"© OpenStreetMap contributors {_ODBL}, © OpenMapTiles, [data sources]({_SOURCES})"
)

_LINK = re.compile(r"\[([^\[\]]{1,120})\]\((https?://[^\s()<>\"']{1,300})\)")


@dataclass(frozen=True)
class Link:
    text: str
    url: str


@dataclass(frozen=True)
class Attribution:
    """Namensnennung als reiner Text und die Verweise darin in der Reihenfolge des Textes."""

    text: str
    links: tuple[Link, ...]


def attribution(raw: str, year: int) -> Attribution:
    links: list[Link] = []

    def plain(match: re.Match[str]) -> str:
        links.append(Link(match[1], match[2]))
        return match[1]

    text = _LINK.sub(plain, raw.replace("{jahr}", str(year)))
    return Attribution(" ".join(text.split()), tuple(links))


def world_kind(url: str) -> Literal["raster", "style"]:
    """Eine Vorlage mit {z}, {x} und {y} liefert Rasterkacheln, alles andere ist eine Stildatei."""
    return "raster" if "{z}" in url else "style"


def origin(url: str) -> str | None:
    """Herkunft einer Grundkarte für die Richtlinie des Browsers, eine lokale Datei hat keine."""
    parts = urlsplit(url.replace("{", "").replace("}", ""))
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}"


def origins(settings: Settings) -> list[str]:
    """Fremde Herkünfte, von denen der Browser Kartendaten laden darf.

    Die zweite Grundkarte zählt nur, wenn ihr Dienst in EXTERNAL_SERVICES freigegeben ist. So
    sperrt der Browser sie auch dann, wenn die Oberfläche sie fälschlich anfragen würde."""
    urls = [settings.basemap_url]
    if WORLD_SERVICE in settings.external_services and not settings.offline_mode:
        urls.append(settings.basemap_world_url)
    found = [origin(url) for url in urls]
    return list(dict.fromkeys(item for item in found if item))

"""Attrappe der GBIF-API für das ortsbezogene Vorwissen.

Sie beantwortet Umkreissuche, Fundmeldungen mit Koordinaten, Rückwärtsgeokodierung, Suche
nach Gebiet und Monatsfacette mit festen, aus den Parametern abgeleiteten Zahlen und zeichnet
jede Anfrage auf. So lässt sich prüfen, welche Koordinaten die Anwendung verlassen.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable
from dataclasses import dataclass, field

import httpx

BERLIN = {"type": "GADM1", "id": "DEU.3_1", "title": "Berlin"}


@dataclass
class GbifVorwissen:
    """Antwortet wie die GBIF-API.

    `nah` legt Nachweise je Art im Umkreis fest, `weit` die im Umkreis von 50 km (ohne
    Angabe wie `nah`), `land` die im Bundesland und `monate` die Monatsverteilung."""

    nah: dict[int, int] = field(default_factory=dict)
    weit: dict[int, int] | None = None
    land: dict[int, int] = field(default_factory=dict)
    monate: dict[int, dict[int, int]] = field(default_factory=dict)
    gebiet: dict[str, str] = field(default_factory=lambda: dict(BERLIN))
    offline: bool = False
    anfragen: list[httpx.Request] = field(default_factory=list)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.antwort)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=self.transport())

    @staticmethod
    def _facette(feld: str, werte: Iterable[tuple[int, int]]) -> dict[str, object]:
        counts = [{"name": str(k), "count": v} for k, v in sorted(werte, key=lambda x: -x[1]) if v]
        return {
            "offset": 0,
            "limit": 0,
            "count": sum(c["count"] for c in counts),  # type: ignore[misc]
            "results": [],
            "facets": [{"field": feld, "counts": counts}],
        }

    def antwort(self, request: httpx.Request) -> httpx.Response:
        self.anfragen.append(request)
        if self.offline:
            raise httpx.ConnectError("offline")
        pfad = request.url.path
        parameter = request.url.params
        if pfad.endswith("/geocode/reverse"):
            return httpx.Response(
                200, json=[{"type": "GADM0", "id": "DEU", "title": "Germany"}, self.gebiet]
            )
        if parameter.get("facet") == "month":
            schluessel = int(parameter["taxon_key"])
            verteilung = self.monate.get(schluessel) or {m: 100 for m in range(1, 13)}
            return httpx.Response(200, json=self._facette("MONTH", verteilung.items()))
        if "geoDistance" in parameter:
            breite, laenge, radius = parameter["geoDistance"].split(",")
            quelle = self.weit if radius == "50km" and self.weit is not None else self.nah
            if not parameter.get("facet"):
                return httpx.Response(
                    200,
                    json=self._fundmeldungen(
                        float(breite),
                        float(laenge),
                        float(radius.removesuffix("km")),
                        quelle,
                        parameter,
                    ),
                )
            return httpx.Response(200, json=self._facette("SPECIES_KEY", quelle.items()))
        if "gadmGid" in parameter:
            return httpx.Response(200, json=self._facette("SPECIES_KEY", self.land.items()))
        return httpx.Response(404, json={"fehler": "unbekannt"})

    @staticmethod
    def _fundmeldungen(
        breite: float,
        laenge: float,
        radius_km: float,
        quelle: dict[int, int],
        parameter: httpx.QueryParams,
    ) -> dict[str, object]:
        """Fundmeldungen einer Art um wenige Häufungen, fest aus dem Artschlüssel abgeleitet."""
        schluessel = int(parameter["taxon_key"])
        anzahl = quelle.get(schluessel, 0)
        grenze = int(parameter.get("limit", "20"))
        jahre = [int(j) for j in parameter.get("year", "2020,2026").split(",")]
        zufall = random.Random(schluessel)
        haeufungen = [
            (radius_km * 0.8 * math.sqrt(zufall.random()), zufall.uniform(0, 2 * math.pi))
            for _ in range(3)
        ]
        ergebnisse = []
        for nummer in range(min(anzahl, grenze)):
            abstand, winkel = haeufungen[nummer % len(haeufungen)]
            nord = abstand * math.sin(winkel) + zufall.gauss(0, radius_km / 12)
            ost = abstand * math.cos(winkel) + zufall.gauss(0, radius_km / 12)
            ergebnisse.append(
                {
                    "key": schluessel * 1000 + nummer,
                    "speciesKey": schluessel,
                    "basisOfRecord": "HUMAN_OBSERVATION",
                    "license": "http://creativecommons.org/licenses/by/4.0/legalcode",
                    "datasetKey": f"attrappe-{nummer % 3}",
                    "decimalLatitude": round(breite + nord / 111.32, 5),
                    "decimalLongitude": round(
                        laenge + ost / (111.32 * math.cos(math.radians(breite))), 5
                    ),
                    "year": zufall.randint(jahre[0], jahre[-1]),
                }
            )
        return {
            "offset": 0,
            "limit": grenze,
            "endOfRecords": anzahl <= grenze,
            "count": anzahl,
            "results": ergebnisse,
        }

    def koordinaten(self) -> list[str]:
        """Alle Koordinaten, die die Anwendung gesendet hat."""
        gesendet = []
        for anfrage in self.anfragen:
            p = anfrage.url.params
            if "geoDistance" in p:
                gesendet.append(",".join(p["geoDistance"].split(",")[:2]))
            if "lat" in p:
                gesendet.append(f"{p['lat']},{p['lng']}")
        return gesendet

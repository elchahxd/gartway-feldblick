"""Die Attrappe antwortet aus den Aufzeichnungen und mit den gewünschten Fehlern."""

from __future__ import annotations

import json

import httpx
import pytest

from dienst_attrappen import DATEN, Dienste


def test_aufzeichnungen_sind_gueltiges_json() -> None:
    dateien = sorted(DATEN.rglob("*.json"))
    assert len(dateien) == 21
    for datei in dateien:
        json.loads(datei.read_text("utf-8"))


async def test_antworten_und_fehlerfaelle() -> None:
    dienste = Dienste()
    async with httpx.AsyncClient(transport=dienste.transport()) as http:
        treffer = await http.get(
            "https://api.gbif.org/v1/species/match", params={"name": "Bellis perennis"}
        )
        assert treffer.json()["usageKey"] == 3117424
        unbekannt = await http.get(
            "https://api.gbif.org/v1/species/match", params={"name": "Planta inventa"}
        )
        assert unbekannt.json()["matchType"] == "HIGHERRANK"
        ohne = await http.get("https://api.gbif.org/v1/species/1/iucnRedListCategory")
        assert ohne.status_code == 204
        globi = await http.get(
            "https://api.globalbioticinteractions.org/interaction",
            params={"sourceTaxon": "Bellis perennis", "interactionType": "parasitizedBy"},
        )
        assert globi.status_code == 500
        seite = await http.get("https://eol.org/api/pages/1.0/482128.json")
        assert seite.json()["taxonConcept"]["identifier"] == 482128

        dienste.fehler_vorab["eol.org"] = 1
        assert (await http.get("https://eol.org/api/pages/1.0/482128.json")).status_code == 503
        dienste.aus.add("eol.org")
        with pytest.raises(httpx.ConnectError):
            await http.get("https://eol.org/api/pages/1.0/482128.json")
    assert dienste.hosts().count("eol.org") == 3

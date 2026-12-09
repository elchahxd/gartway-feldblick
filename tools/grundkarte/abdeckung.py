"""Gebiet der Grundkarte basemap.de als vereinfachter Umriss.

    uv run python tools/grundkarte/abdeckung.py [--toleranz 400] [--stand 2026]

basemap.de liefert Kacheln nur für das deutsche Staatsgebiet samt Küstenmeer. Die Oberfläche
braucht dieses Gebiet, um außerhalb davon einen Hinweis zu zeigen oder auf die zweite Grundkarte
zu wechseln. Das Werkzeug lädt die Ebene Staat der Verwaltungsgebiete 1:250 000 (VG250) aus dem
WFS des BKG, vereinigt Landfläche, Küstenmeer und den deutschen Teil des Bodensees, schließt
Löcher, vereinfacht den Umriss und legt ihn als GeoJSON in das Paket der Anwendung.

Die Rechnung läuft in PostGIS auf der Datenbank der Tests (`TEST_DATABASE_URL`) und legt dort
nur vorübergehende Tabellen an.

Quelle: © BKG (Jahr des Datenbezugs) dl-de/by-2-0, Verwaltungsgebiete 1:250 000. Der Umriss ist
vereinigt und vereinfacht, also verändert.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import date
from pathlib import Path

import asyncpg
import httpx

WFS = (
    "https://sgx.geodatenzentrum.de/wfs_vg250?service=WFS&version=2.0.0&request=GetFeature"
    "&typeNames=vg250:vg250_sta&outputFormat=application/json&srsName=EPSG:4326"
)
WURZEL = Path(__file__).resolve().parents[2]
ZIEL = WURZEL / "app" / "src" / "feldblick" / "geo" / "daten" / "basemap-de.geojson"
DATENBANK = "postgresql://feldblick:feldblick@localhost:5432/feldblick_test"
# Die Ebene Staat führt auch die Teile des Bodensees der Nachbarstaaten. Sie gehören nicht dazu.
STAAT = "Deutschland"


def laden() -> list[dict[str, object]]:
    antwort = httpx.get(WFS, timeout=120, headers={"user-agent": "feldblick-werkzeug"})
    antwort.raise_for_status()
    merkmale = antwort.json()["features"]
    eigene = [m for m in merkmale if str(m["properties"].get("gen", "")).startswith(STAAT)]
    if not eigene:
        raise SystemExit("Die Antwort des WFS enthält keine Fläche für Deutschland.")
    return eigene


async def umriss(
    merkmale: list[dict[str, object]], toleranz: float
) -> tuple[dict[str, object], int]:
    verbindung = await asyncpg.connect(os.environ.get("TEST_DATABASE_URL", DATENBANK))
    try:
        await verbindung.execute("CREATE TEMP TABLE teile (g geometry)")
        for merkmal in merkmale:
            await verbindung.execute(
                "INSERT INTO teile VALUES "
                "(ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON($1), 4326), 3035))",
                json.dumps(merkmal["geometry"]),
            )
        # Erst vereinigen, dann je Teilfläche nur den Außenring behalten. Das Schließen mit
        # 300 m verbindet Flächen, die nur ein schmaler Spalt trennt, etwa Inseln im Watt.
        zeile = await verbindung.fetchrow(
            """
            WITH ganz AS (SELECT ST_Buffer(ST_Buffer(ST_Union(g), 300), -300) AS g FROM teile),
                 ringe AS (
                     SELECT ST_MakePolygon(ST_ExteriorRing((ST_Dump(g)).geom)) AS g FROM ganz
                 ),
                 einfach AS (
                     SELECT ST_SimplifyPreserveTopology(ST_Union(g), $1) AS g FROM ringe
                 )
            SELECT ST_AsGeoJSON(ST_Transform(g, 4326), 4) AS geojson, ST_NPoints(g) AS punkte
            FROM einfach
            """,
            toleranz,
        )
    finally:
        await verbindung.close()
    assert zeile is not None
    return json.loads(zeile["geojson"]), int(zeile["punkte"])


def main() -> int:
    eingabe = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    eingabe.add_argument("--toleranz", type=float, default=400.0, help="Vereinfachung in Metern")
    eingabe.add_argument("--stand", type=int, default=date.today().year, help="Jahr des Bezugs")
    eingabe.add_argument("--ziel", type=Path, default=ZIEL)
    wahl = eingabe.parse_args()
    geometrie, punkte = asyncio.run(umriss(laden(), wahl.toleranz))
    merkmal = {
        "type": "Feature",
        "properties": {
            "name": "deutschland",
            "quelle": f"© BKG ({wahl.stand}) dl-de/by-2-0, Verwaltungsgebiete 1:250 000",
            "bearbeitung": (
                "Landfläche, Küstenmeer und deutscher Teil des Bodensees vereinigt, Löcher "
                f"geschlossen, auf {wahl.toleranz:g} m vereinfacht"
            ),
        },
        "geometry": geometrie,
    }
    wahl.ziel.parent.mkdir(parents=True, exist_ok=True)
    wahl.ziel.write_text(
        json.dumps(merkmal, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    print(f"{wahl.ziel} mit {punkte} Punkten und {wahl.ziel.stat().st_size} Byte")
    return 0


if __name__ == "__main__":
    sys.exit(main())

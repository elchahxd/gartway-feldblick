"""Gleicht den Prüfsatz `pflanzen-de-2026` mit dem Katalog von TreeOfLife-200M ab.

Aufruf im Wurzelverzeichnis, DuckDB ist keine Abhängigkeit des Projekts:
`uv run --with duckdb python tools/messungen/trainingsdaten.py [REVISION ...]`

TreeOfLife-200M (`imageomics/TreeOfLife-200M`, Katalog unter CC0) ist der Trainingsdatensatz
von BioCLIP 2 (Revision `a8f38b4`) und BioCLIP 2.5 (Revision `main` ab 28.05.2026). DuckDB
liest aus `dataset/catalog.parquet` nur die nötigen Spalten über HTTP, rund 3 GB je Revision.
Gesucht werden Zeilen, deren GBIF-Kennung (`source_id`) im Prüfsatz vorkommt, und
iNaturalist-Fotos der 150 Arten des Prüfsatzes. Aus `metadata/eol_metadata/media_manifest.csv`
kommen die iNaturalist-Fotos, die über die Encyclopedia of Life in den Datensatz gelangten.
Ausgabe ist je Revision eine JSON-Zeile mit Treffern und den höchsten Kennungen.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb

WURZEL = Path(__file__).resolve().parents[2]
MANIFEST = WURZEL / "daten" / "pruefsaetze" / "pflanzen-de-2026" / "manifest.json"
QUELLE = "hf://datasets/imageomics/TreeOfLife-200M@{rev}/dataset/{pfad}"
FOTO = r"photos/([0-9]+)"


def _verbindung() -> duckdb.DuckDBPyConnection:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    eintraege = manifest["entries"]
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs; SET threads = 4; SET memory_limit = '3GB'")
    con.execute("CREATE TABLE ids (i VARCHAR)")
    con.executemany("INSERT INTO ids VALUES (?)", [[e["external_id"]] for e in eintraege])
    con.execute("CREATE TABLE fotos (p BIGINT)")
    con.executemany(
        "INSERT INTO fotos VALUES (?)",
        [[int(e["labels"]["foto"].rsplit("/", 1)[1])] for e in eintraege],
    )
    con.execute("CREATE TABLE namen (n VARCHAR)")
    con.executemany(
        "INSERT INTO namen VALUES (?)",
        [[n] for n in sorted({e["labels"]["name"] for e in eintraege})],
    )
    return con


def katalog(con: duckdb.DuckDBPyConnection, rev: str) -> dict[str, object]:
    url = QUELLE.format(rev=rev, pfad="catalog.parquet")
    con.execute(
        f"""CREATE OR REPLACE TABLE t AS
        SELECT source_id, data_source, publisher,
               TRY_CAST(regexp_extract(source_url, '{FOTO}', 1) AS BIGINT) AS foto
        FROM read_parquet('{url}')
        WHERE source_id IN (SELECT i FROM ids)
           OR ((genus || ' ' || species) IN (SELECT n FROM namen)
               AND source_url LIKE '%inaturalist%')"""  # noqa: S608 (feste Werte, keine Eingabe)
    )

    def eins(sql: str) -> object:
        zeile = con.execute(sql).fetchone()
        return zeile[0] if zeile else None

    return {
        "revision": rev,
        "zeilen_der_arten": eins("SELECT count(*) FROM t"),
        "gbif_treffer": eins(
            "SELECT count(*) FROM t WHERE data_source = 'gbif' AND source_id IN (SELECT i FROM ids)"
        ),
        "foto_treffer": eins("SELECT count(*) FROM t WHERE foto IN (SELECT p FROM fotos)"),
        "hoechste_foto_kennung": eins("SELECT max(foto) FROM t"),
        "hoechste_gbif_kennung": eins(
            "SELECT max(TRY_CAST(source_id AS BIGINT)) FROM t WHERE data_source = 'gbif'"
        ),
        "kleinste_foto_kennung_pruefsatz": eins("SELECT min(p) FROM fotos"),
        "kleinste_gbif_kennung_pruefsatz": eins("SELECT min(TRY_CAST(i AS BIGINT)) FROM ids"),
    }


def eol(con: duckdb.DuckDBPyConnection) -> dict[str, object]:
    url = QUELLE.format(rev="main", pfad="metadata/eol_metadata/media_manifest.csv")
    con.execute(
        f"""CREATE OR REPLACE TABLE e AS
        SELECT TRY_CAST(regexp_extract("Medium Source URL", '{FOTO}', 1) AS BIGINT) AS p
        FROM read_csv('{url}', header = true, all_varchar = true)
        WHERE "Medium Source URL" LIKE '%inaturalist%'"""  # noqa: S608 (feste Werte, keine Eingabe)
    )
    anzahl, hoechste = con.execute("SELECT count(*), max(p) FROM e").fetchone() or (0, None)
    treffer = con.execute("SELECT count(*) FROM e JOIN fotos USING (p)").fetchone()
    return {
        "quelle": "eol",
        "inaturalist_fotos": anzahl,
        "hoechste_foto_kennung": hoechste,
        "foto_treffer": treffer[0] if treffer else None,
    }


def main(revisionen: list[str]) -> None:
    con = _verbindung()
    for rev in revisionen or ["a8f38b4388579862c56ae57d6f094c2ac0e92e12", "main"]:
        print(json.dumps(katalog(con, rev)), flush=True)
    print(json.dumps(eol(con)), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])

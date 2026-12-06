# Überschneidung des Prüfsatzes mit den Trainingsdaten

Stand 06.12.2026. Geprüft wurde, ob Bilder des Prüfsatzes `pflanzen-de-2026` in den Trainingsdaten von BioCLIP 2 oder BioCLIP 2.5 vorkommen. Ein Bild, das ein Modell im Training gesehen hat, würde seine Genauigkeit zu hoch erscheinen lassen.

## Ergebnis

Für beide Modelle wurde kein Bild des Prüfsatzes in den Trainingsdaten gefunden. Eine Überschneidung ist über die Kennungen der Beobachtungen und Fotos ausgeschlossen. Die Kennzahlen in README, `messung-cpu.md` und dem Modellvergleich bleiben unverändert.

| Modell | Trainingsdaten | geprüfte Bilder | Katalogzeilen der 150 Arten | gefunden |
|---|---|---|---|---|
| BioCLIP 2 | TreeOfLife-200M, Revision `a8f38b4` | 2790 | 6.029.973 | 0 |
| BioCLIP 2.5 | TreeOfLife-200M, Revision `97e23408` vom 28.05.2026 | 2790 | 6.029.140 | 0 |

Zusätzlich wurden 3.000.014 Fotos von iNaturalist aus der Liste der Encyclopedia of Life geprüft, die in beide Fassungen eingeflossen ist. Auch dort fand sich kein Bild des Prüfsatzes.

## Quellen

- Katalog `dataset/catalog.parquet` von `imageomics/TreeOfLife-200M` auf Hugging Face, CC0. Die Beschreibung des Datensatzes nennt Revision `a8f38b4388579862c56ae57d6f094c2ac0e92e12` als Trainingsdaten von BioCLIP 2. Die aktuelle Fassung ab Commit `97e23408` vom 28.05.2026 nennt sie als Trainingsdaten von BioCLIP 2.5. Sie entfernt rund 2,9 Millionen Bilder und fügt 21,8 Millionen hinzu, überwiegend von Observation.org.
- Die Bilder von iNaturalist und Observation.org stammen in beiden Fassungen aus dem GBIF-Snapshot vom 01.05.2024 (DOI 10.15468/dl.bfv433).
- `metadata/eol_metadata/media_manifest.csv` für die Bilder der Encyclopedia of Life.
- Modellkarte von `imageomics/bioclip-2.5-vith14`. Sie nennt TreeOfLife-200M mit 19 Millionen zusätzlichen Bildern, aber keinen Stichtag. Die Gewichte sind vom 10.02.2026.

## Verfahren

Der Prüfsatz besteht aus 2790 Fotos von iNaturalist, beobachtet ab dem 01.01.2026, mit GBIF-Kennung der Beobachtung und Foto-Kennung von iNaturalist im Manifest. `tools/messungen/trainingsdaten.py` liest mit DuckDB nur die nötigen Spalten des Katalogs direkt aus den entfernten Parquet-Dateien und behält zwei Arten von Zeilen.

1. Zeilen, deren GBIF-Kennung (`source_id`) im Prüfsatz vorkommt.
2. Zeilen der 150 Arten des Prüfsatzes mit einer Adresse bei iNaturalist. Aus ihrer Adresse liest das Skript die Foto-Kennung und vergleicht sie mit den Foto-Kennungen des Prüfsatzes.

Prüfsummen der Bilder enthält der Katalog nicht, auch die Tabelle `provenance` nicht. Ein Abgleich über Prüfsummen war deshalb nicht möglich.

Aufruf im Wurzelverzeichnis, ohne Anmeldung bei Hugging Face.

```bash
uv run --with duckdb python tools/messungen/trainingsdaten.py
```

## Zahlen

| | BioCLIP 2 | BioCLIP 2.5 | Prüfsatz |
|---|---|---|---|
| GBIF-Kennungen im Katalog, höchste | 4.847.262.315 | 4.847.262.315 | ab 5.938.288.212 |
| Foto-Kennungen von iNaturalist, höchste | 367.672.379 | 367.672.379 | ab 604.461.823 |
| Treffer über GBIF-Kennung | 0 | 0 | |
| Treffer über Foto-Kennung | 0 | 0 | |

Die Kennungen des Prüfsatzes liegen deutlich über allen Kennungen der Trainingsdaten. Das passt zum Stichtag, der GBIF-Snapshot ist mehr als anderthalb Jahre älter als die älteste Beobachtung des Prüfsatzes.

## Grenzen

Erkannt werden Bilder mit derselben Beobachtung oder demselben Foto bei iNaturalist. Lädt jemand dasselbe Bild auch bei einer anderen Plattform hoch, etwa bei Observation.org, trägt es dort eine andere Kennung. Ohne Prüfsummen lässt sich das nicht abgleichen. Die Bilder aus GBIF, darunter alle von Observation.org, stammen aus dem Snapshot vom 01.05.2024 und damit von vor dem Beginn des Prüfsatzes am 01.01.2026. Für die übrigen Quellen nennt der Datensatz keinen Stichtag.

Als Gegenprobe ohne diese Annahme wurden die 54 Bilder des Prüfteils weggelassen, die vor dem 11.02.2026 beobachtet wurden, also vor den Gewichten von BioCLIP 2.5. Die Top-1-Genauigkeit ohne Vorwissen ändert sich innerhalb der Intervalle nicht.

| Modell | Prüfteil, 1674 Bilder | ab 11.02.2026, 1620 Bilder |
|---|---|---|
| BioCLIP 2 | 0,921 (0,909 bis 0,933) | 0,919 (0,906 bis 0,931) |
| BioCLIP 2.5 | 0,960 (0,951 bis 0,969) | 0,959 (0,949 bis 0,970) |

Die Intervalle sind 95-%-Bootstrap-Intervalle über die Bilder. Gemessen mit den gespeicherten Ergebnissen der Läufe [cpu-3](laeufe/artbestimmung-pflanzen-de-2026-cpu-3/bericht.md) und [bioclip25-cpu-1](laeufe/artbestimmung-pflanzen-de-2026-bioclip25-cpu-1/bericht.md).

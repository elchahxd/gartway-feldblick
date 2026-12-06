# Datenblatt Blüten zählen, Eindhoven Wildflower Dataset

Kennung `blueten-ewd`, Manifest `daten/pruefsaetze/blueten-ewd/manifest.json`.

## Zweck

Blütenzählung in Draufsichten auf etwa einen Quadratmeter Vegetation.

## Herkunft

Eindhoven Wildflower Dataset (doi:10.34894/U4VQJ6, DataverseNL, CC BY 4.0) mit Rahmen um jede Blüte oder jeden Blütenstand und dem Artnamen. Die Fotos sind senkrecht von oben aufgenommen und decken etwa einen Quadratmeter ab.

- Eindhoven Wildflower Dataset. Lizenz CC-BY-4.0. Zitiert als „Schouten, G., Michielsen, B. S. H. T., Gravendeel, B. (2024). Eindhoven Wildflower Dataset. DataverseNL, doi:10.34894/U4VQJ6, Version 1“.

## Auswahlverfahren

Aus den Landschaftstypen Grünland, Acker und Straßenrand je eine feste Zahl von Fotos, nach Dateiname sortiert und mit festem Startwert gezogen. Die Aufteilung ist je Landschaftstyp geschichtet, 40 Prozent Kalibrierung und 60 Prozent Prüfung.

## Zahlen des gebauten Satzes

| Angabe | Wert |
|---|---|
| Einträge | 60 |
| Kalibrierteil | 24 |
| Prüfteil | 36 |
| Gebaut | 01.12.2026 22:09 UTC |
| Startwert | 20261201 |
| Codeversion | 0.1.0 |
| fotos im datensatz | 2002 |
| je landschaft | Grassland 30, Cropland 15, Roadside 15 |
| blueten | 2092 |
| arten | 43 |
| eintraege | 60 |

## Lizenzverteilung

| Lizenz | Einträge |
|---|---|
| CC-BY-4.0 | 60 |

## Bekannte Verzerrungen

Alle Fotos stammen aus der Umgebung einer Stadt in den Niederlanden, aus einem Frühjahr und Sommer. Die Annotation zählt Blütenstände von Korbblütlern als eine Blüte, kleine und verdeckte Blüten fehlen oft. Die Rahmen sind für eine Artbestimmung gezogen, nicht als vollständige Zählung gedacht.

## Risiko, dass Bilder im Training der Modelle vorkamen

Die offenen Erkennungsmodelle (OWLv2, Grounding DINO) sind auf großen allgemeinen Bildsammlungen trainiert. Ob Fotos dieses Satzes darin vorkommen, ist nicht bekannt. Der Satz wurde 2024 veröffentlicht, nach dem Training von OWLv2.

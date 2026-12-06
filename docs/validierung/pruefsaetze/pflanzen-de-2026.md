# Datenblatt Pflanzen Deutschland 2026

Kennung `pflanzen-de-2026`, Manifest `daten/pruefsaetze/pflanzen-de-2026/manifest.json`.

## Zweck

Artbestimmung und ihre Kalibrierung an Fotos von Gefäßpflanzen aus Deutschland.

## Herkunft

Forschungstaugliche Beobachtungen von iNaturalist, wie GBIF sie als Datensatz doi:10.15468/ab3s5x veröffentlicht. Die Fotos liegen bei iNaturalist im offenen Datenbestand und werden in der Größe `medium` (längste Kante 500 Pixel) geladen.

- iNaturalist Research-grade Observations über GBIF. Lizenz je Nachweis und Foto, hier nur CC0 1.0 und CC BY 4.0. Zitiert als „iNaturalist contributors, iNaturalist (2026). iNaturalist Research-grade Observations. iNaturalist.org. Occurrence dataset https://doi.org/10.15468/ab3s5x accessed via GBIF.org on 2026-12-01“.

## Auswahlverfahren

Die 150 Arten mit den meisten Nachweisen der Kandidatenliste `gefaesspflanzen-de`. Je Art bis zu 20 Nachweise aus Deutschland mit Beobachtungsdatum ab 01.01.2026, sortiert nach GBIF-Kennung, höchstens drei je beobachtender Person und ein Foto je Nachweis. Nachweis und Foto müssen jeweils CC0 1.0 oder CC BY 4.0 tragen. Bilder mit einem Wahrnehmungs-Hash im Abstand bis 6 Bit gelten als Doppel, es bleibt das erste. Die Aufteilung ist je Art geschichtet, 40 Prozent Kalibrierung und 60 Prozent Prüfung, mit festem Startwert.

## Zahlen des gebauten Satzes

| Angabe | Wert |
|---|---|
| Einträge | 2790 |
| Kalibrierteil | 1116 |
| Prüfteil | 1674 |
| Gebaut | 01.12.2026 22:11 UTC |
| Startwert | 20261201 |
| Codeversion | 0.1.0 |
| arten angefragt | 150 |
| arten mit eintrag | 150 |
| arten unter 20 | 28 |
| je art min | 2 |
| je art max | 20 |
| dubletten entfernt | 0 |
| personen | 261 |
| abgewiesen | download 0, lizenz_foto 714, name 13, person_voll 102 |
| eintraege | 2790 |

## Lizenzverteilung

| Lizenz | Einträge |
|---|---|
| CC-BY-4.0 | 2135 |
| CC0-1.0 | 655 |

## Bekannte Verzerrungen

Forschungstauglich heißt, dass mindestens zwei Drittel der Bestimmenden auf iNaturalist übereinstimmen. Das ist keine Bestimmung durch Fachleute, Fehler im Label sind möglich. Die Fotos zeigen meist auffällige Merkmale wie Blüten und stammen vor allem aus Städten und ihrer Umgebung. Nahaufnahmen überwiegen, Draufsichten auf Probeflächen fehlen fast ganz. Häufige Arten sind bevorzugt, seltene und schwer bestimmbare Arten fehlen. Die Beobachtungen liegen in den Monaten, in denen 2026 schon beobachtet wurde, späte Blüher sind daher seltener.

## Risiko, dass Bilder im Training der Modelle vorkamen

Die Beobachtungen stammen von 2026. Die Trainingsdaten von BioCLIP 2 und BioCLIP 2.5 (TreeOfLife-200M) beruhen auf einem Abzug von GBIF vom 01.05.2024. Ein Abgleich über die Kennungen der Beobachtungen und Fotos fand kein Foto des Satzes im Katalog (`docs/validierung/datenueberschneidung.md`). Grenzen bleiben. Ein Foto kann älter sein als das angegebene Datum, dieselbe Person kann dieselbe Pflanze früher schon hochgeladen haben, und Stil und Motivwahl der Fotos gleichen den Trainingsdaten stark. Die Messung schätzt daher die Leistung auf ähnlichen Fotos, nicht auf Draufsichten aus Erhebungen.

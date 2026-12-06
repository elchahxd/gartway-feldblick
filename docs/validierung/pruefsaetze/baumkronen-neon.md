# Datenblatt Baumkronen NeonTreeEvaluation

Kennung `baumkronen-neon`, Manifest `daten/pruefsaetze/baumkronen-neon/manifest.json`.

## Zweck

Kronenerkennung und Kronenzählung in Luftbildern.

## Herkunft

Prüfteil des NeonTreeEvaluation-Benchmarks (Weinstein und andere, Zenodo doi:10.5281/zenodo.5914554, Version 0.2.2, CC BY 4.0). Die RGB-Kacheln mit 10 cm Bodenauflösung werden einzeln über HTTP-Range-Anfragen aus `evaluation.zip` gelesen, die Rahmen der Kronen kommen aus `annotations.zip`.

- NeonTreeEvaluation Benchmark. Lizenz CC-BY-4.0. Zitiert als „Weinstein, B. G., Graves, S. J., Marconi, S., Singh, A., Zare, A., Stewart, D., Bohlman, S. A., White, E. P. (2021). A benchmark dataset for canopy crown detection and delineation in co-registered airborne RGB, LiDAR and hyperspectral imagery from the National Ecological Observation Network. PLOS Computational Biology 17(7). Daten doi:10.5281/zenodo.5914554, Version 0.2.2“.

## Auswahlverfahren

Alle RGB-Kacheln mit Annotation. Die Aufteilung ist je NEON-Standort geschichtet, 40 Prozent Kalibrierung und 60 Prozent Prüfung, mit festem Startwert.

## Zahlen des gebauten Satzes

| Angabe | Wert |
|---|---|
| Einträge | 194 |
| Kalibrierteil | 78 |
| Prüfteil | 116 |
| Gebaut | 01.12.2026 22:09 UTC |
| Startwert | 20261201 |
| Codeversion | 0.1.0 |
| annotationen | 226 |
| kacheln | 194 |
| kronen | 6633 |
| standorte | 22 |
| annotationen ohne kachel | 32 |
| annotations zip sha256 | 2b765abc14c3492479ba929933a86aa2b5c0a8ce6142dc5d458be606eb3c20ff |
| eintraege | 194 |

## Lizenzverteilung

| Lizenz | Einträge |
|---|---|
| CC-BY-4.0 | 194 |

## Bekannte Verzerrungen

Die Kacheln stammen von Standorten des NEON-Netzes in den USA mit dortigen Waldtypen, Sensoren und Flughöhen. Mitteleuropäische Mischwälder, Streuobst und Hecken fehlen. Die Rahmen sind von Hand gezogen, bei dichten Beständen unterscheiden sich Annotierende deutlich.

## Risiko, dass Bilder im Training der Modelle vorkamen

Das genutzte Kronenmodell (DeepForest) stammt aus derselben Arbeitsgruppe und ist an NEON-Daten derselben Standorte trainiert. Die Auswertekacheln sind laut Benchmark vom Training getrennt, Standorte und Sensoren sind aber gleich. Die Messung überschätzt deshalb die Leistung auf Luftbildern aus Deutschland.

# Probelauf der Modelle

Dieser Lauf belegt, dass jedes Modell der Sperre mit den gesperrten Gewichten auf der CPU lädt und einmal rechnet. Eingabe ist ein erzeugtes Rauschbild mit 640 mal 448 Pixeln. Die Zahl der Erkennungen auf diesem Bild sagt nichts über die Qualität. Gemessen ist nur die Zeit für Laden und eine Ausführung.

- Datum: 01.12.2026
- Befehl: `MODELLE_VERZEICHNIS=~/feldblick-daten/modelle ANALYSE_GERAET=cpu uv run python -m feldblick_analyse modelle --probelauf`
- Hardware: Entwicklungsumgebung mit 4 vCPU und 15 GiB Arbeitsspeicher, keine GPU
- Software: PyTorch 2.15.0 (CPU), transformers 5.25.0, open_clip 4.2.2
- Einstufung: mit echtem Modell auf der CPU ausgeführt, keine Qualitätsmessung

| Modell | Revision | Laden | Ausführung | Ausgabe |
|---|---|---|---|---|
| bioclip-2 | 2957b32 | 5,85 s | 0,46 s | Merkmale mit 768 Werten für ein Bild und zwei Texte |
| deepforest-tree | cc21436 | 0,36 s | 0,87 s | 0 Kronen auf 400 mal 400 Pixeln |
| dinov2-base | f9e44c8 | 0,31 s | 0,34 s | Raster 28 mal 28 mit 768 Kanälen |
| dinov3-vitb16 | 5931719 | 0,11 s | 0,38 s | Raster 28 mal 28 mit 768 Kanälen |
| grounding-dino-tiny | a2bb814 | 0,79 s | 5,30 s | 2 Erkennungen bei Schwelle 0,3 |
| owlv2-base-ensemble | cfd3195 | 0,37 s | 3,20 s | 0 Erkennungen bei Schwelle 0,3 |
| siglip2-base-patch16-224 | 75de2d5 | 1,85 s | 0,31 s | Wahrscheinlichkeiten für zwei Klassen |

Die Ladezeiten gelten bei warmem Dateicache. Beim ersten Laden nach dem Start des Rechners dauert BioCLIP 2 etwa 14 Sekunden.

## Bildzuordnung mit SigLIP 2

Die Analyseart `capture_kind` des Analyse-Workers lief mit den Beschreibungen aus `config/analysewege.yaml` (Satz `v1`, vier Beschreibungen je Klasse) auf der CPU. Eingabe war ein erzeugtes Rauschbild als JPEG mit 4000 mal 3000 Pixeln, das vor der Zuordnung auf höchstens 1024 Pixel verkleinert wird.

- Datum: 01.12.2026
- Hardware: Entwicklungsumgebung mit 4 vCPU (Intel Xeon 2,1 GHz), keine GPU
- Modell: siglip2-base-patch16-224, Revision 75de2d5
- Einstufung: mit echtem Modell auf der CPU gemessen, keine Qualitätsmessung

| Lauf | Dauer |
|---|---|
| erster Auftrag, Laden des Modells und Textmerkmale eingeschlossen | 5,18 s |
| zweiter Auftrag mit geladenem Modell | 0,27 s |

Beide Läufe ergaben dieselbe Verteilung. Wie gut die Zuordnung echte Fotos trifft, ist nicht geprüft. Die Messung folgt mit dem Prüfsatz der Aufnahmearten in der Validierung.

## Artbestimmung mit BioCLIP 2

Die Analyseart `species` des Analyse-Workers lief mit der Kandidatenliste „Gefäßpflanzen Deutschland“ (4.000 Arten, 7.184 Texte) auf der CPU. Eingabe war ein erzeugtes Rauschbild als JPEG mit 4000 mal 3000 Pixeln.

- Datum: 01.12.2026
- Hardware: Entwicklungsumgebung mit 4 vCPU (Intel Xeon 2,1 GHz), keine GPU
- Modell: bioclip-2, Revision 2957b32
- Einstufung: mit echtem Modell auf der CPU gemessen, keine Qualitätsmessung

| Lauf | Dauer |
|---|---|
| erster Auftrag, Laden des Modells und Textmerkmale aller 4.000 Arten eingeschlossen | 295,5 s |
| zweiter Auftrag mit geladenem Modell und Textmerkmalen im Speicher | 0,55 s |
| dritter Auftrag mit Textmerkmalen aus dem Zwischenspeicher auf der Platte | 0,64 s |

Alle drei Läufe ergaben dieselben 20 Kandidaten mit denselben Werten. Die Textmerkmale entstehen also einmal je Liste, Modell und Textfassung, danach kostet ein Bild auf der CPU rund eine halbe Sekunde. Wie gut die Bestimmung echte Fotos trifft, ist nicht geprüft. Die Messung folgt mit dem Prüfsatz der Arten in der Validierung.

## Strukturanalyse mit DINOv3 in der Vorschauqualität

Die Analyseart `structure` lief über vividRGB 0.1.0 mit DINOv3 ViT-B/16 in der Vorschauqualität auf der CPU, mit automatischer Clusterzahl. Eingabe war ein erzeugtes JPEG mit 4000 mal 3000 Pixeln aus drei Flächen mit Rauschen, das auf 768 mal 576 Pixel verkleinert wird.

- Datum: 01.12.2026
- Hardware: Entwicklungsumgebung mit 4 vCPU (Intel Xeon 2,1 GHz), keine GPU
- Modell: dinov3-vitb16, Revision 5931719
- Einstellung: Ausschnitte 10 Prozent der kurzen Seite, 494 Ausschnitte mit 224 Pixeln, halbe Überlappung, keine Spiegelungen
- Einstufung: mit echtem Modell auf der CPU gemessen, keine Qualitätsmessung

| Lauf | Dauer |
|---|---|
| erster Auftrag mit Laden des Modells | 75,9 s |
| zweiter Auftrag mit geladenem Modell | 68,6 s |
| davon Kalibrierung der Projektion | 19,9 s |
| davon dichte Merkmale | 51,3 s |
| davon Cluster (K-Means, automatisch fünf gewählt) | 0,7 s |

Beide Läufe ergaben dieselbe Clusterkarte. Die volle Qualität mit Spiegelungen und 2048 Pixeln ist auf der CPU nicht praktikabel und wird auf der GPU gemessen (Messpaket). Wie gut die Cluster echte Vegetationsstrukturen trennen, ist nicht geprüft.


## Kronenerkennung mit DeepForest

Die Analyseart `crowns` lief mit dem RetinaNet von DeepForest auf der CPU. Eingabe war ein erzeugtes Orthofoto mit 2000 mal 2000 Pixeln und angegebener Bodenauflösung von 10 cm, mit 220 dunklen, unscharfen Kreisen auf hellem Grund und Rauschen. Das Bild bleibt in Originalgröße und zerfällt in 49 Kacheln von 400 Pixeln.

- Datum: 01.12.2026
- Hardware: Entwicklungsumgebung mit 4 vCPU (Intel Xeon 2,1 GHz), keine GPU. Parallel lief die Testsuite, die Werte sind deshalb eher zu hoch.
- Modell: deepforest-tree, Revision cc21436
- Einstellung: Kacheln 400 Pixel, ein Viertel Überlappung, Wert ab 0,1, Zusammenführung mit IoU 0,15
- Einstufung: mit echtem Modell auf der CPU gemessen, keine Qualitätsmessung

| Lauf | Dauer |
|---|---|
| erster Auftrag mit Laden des Modells | 54,2 s |
| zweiter Auftrag mit geladenem Modell | 46,6 s |

Beide Läufe ergaben dieselben 257 Rahmen nach dem Zusammenführen, 236 Rahmen entfielen an Kachelgrenzen und als Überdeckung. Die Zahl sagt nichts über die Güte aus, weil die Kreise keine echten Kronen sind. Etwa eine Sekunde je Kachel bedeutet für ein Orthofoto von einem Hektar bei 10 cm (1000 mal 1000 Pixel, 16 Kacheln) etwa 15 Sekunden auf der CPU.

## Objekterkennung mit OWLv2

Die Analyseart `detection` lief mit OWLv2 Base (Ensemble) und dem Objektsatz `blueten` mit 15 Beschreibungen auf der CPU. Eingabe war ein erzeugtes JPEG mit 1600 mal 1200 Pixeln und 60 gelben Kreisen auf grünem Grund, zerlegt in vier Kacheln von 1024 Pixeln.

- Datum: 01.12.2026
- Hardware: wie oben, parallel lief die Testsuite
- Modell: owlv2-base-ensemble, Revision cfd3195
- Einstufung: mit echtem Modell auf der CPU gemessen, keine Qualitätsmessung

| Lauf | Dauer |
|---|---|
| erster Auftrag mit Laden des Modells | 23,1 s |
| zweiter Auftrag mit geladenem Modell | 22,4 s |

Beide Läufe ergaben dieselben 50 Rahmen. Etwa 5,5 Sekunden je Kachel auf der CPU. Ob die Rahmen echte Blüten treffen, ist nicht geprüft und folgt mit dem Prüfsatz der Blütenzählung.

# Validierungslauf und Kennzahlen

Ein Validierungslauf misst einen Arbeitsablauf auf einem Prüfsatz (`docs/validierung/pruefsaetze.md`) mit einer festen Konfiguration. Er nimmt denselben Weg wie die Fotos im Betrieb. Jeder Eintrag des Prüfsatzes wird ein gewöhnlicher Analyseauftrag auf der Warteschlange, mit den Parametern aus `config/analysewege.yaml` und `config/objekte.yaml`, und wird vom Simulator, vom Analyse-Worker auf der CPU oder auf der GPU bearbeitet. Die Ergebnisse stehen je Eintrag in `validation_result`, die Kennzahlen in `validation_run.metrics`, der Bericht mit Diagrammen unter `DATA_DIR/validierung/<lauf>/`.

## Lauf starten

```bash
feldblick pruefsaetze laden daten/pruefsaetze/pflanzen-de-2026/manifest.json
```

```bash
feldblick validierung run --pruefsatz pflanzen-de-2026 --ablauf artbestimmung --konfig config/validierung/standard.yaml --warten --bericht docs/validierung/laeufe/artbestimmung-standard
```

Arbeitsabläufe sind `artbestimmung`, `bildzuordnung`, `kronen`, `blueten`, `struktur` und `beschreibung`. Der Lauf ist ein Auftrag `validation.run` des App-Workers. Er legt die Analyseaufträge mit niedriger Priorität an, damit Fotos aus Projekten vorgehen. Sobald kein Auftrag des Laufs mehr offen ist, legt der Takt des App-Workers die Auswertung `validation.evaluate` an. Die Beschreibung braucht keinen Analyse-Worker und läuft direkt gegen den Sprachmodell-Endpunkt. Die Bilder liest die Anwendung aus `PRUEFSAETZE_DIR` (ohne Angabe `DATA_DIR/pruefsaetze`), Pfade außerhalb dieses Verzeichnisses werden abgewiesen.

Weitere Befehle

| Befehl | Zweck |
|---|---|
| `feldblick validierung bericht --lauf <kennung> --ziel <ordner>` | Bericht, Diagramme und `kennzahlen.json` eines Laufs kopieren |
| `feldblick validierung vergleich --lauf <a> --lauf <b> --ziel <datei>` | mehrere Konfigurationen desselben Ablaufs in einer Tabelle |
| `feldblick validierung uebernehmen --lauf <kennung> --grund <text>` | Temperatur, Konformitätswerte und Gewicht des Vorwissens als neue Fassung im Modellregister aktivieren |

## Konfiguration

Konfigurationen liegen in `config/validierung/` und folgen dem Schema `config/validierungslauf.schema.json`. Jede hat einen Namen, eine Version und einen Grund (`standard@1`). Ändert sich eine Angabe, steigt die Version. Die Konfiguration legt Kandidatenliste, Niveaus der Vorhersagemengen, Vorwissen mit den zu prüfenden Gewichten, IoU-Grenzen, Startwerte der Strukturanalyse und die Warteschlange je Ablauf fest. Temperatur, Konformitätsschwellen, Gewicht des Vorwissens und Schwellen der Erkennung stehen nicht darin. Der Lauf wählt sie auf dem Kalibrierteil und berichtet nur den Prüfteil. Übernommen werden sie erst mit `feldblick validierung uebernehmen`, das eine neue Fassung mit Grund im Modellregister anlegt.

## Art der Prüfung

Der Bericht nennt im ersten Satz, wie die Zahlen entstanden sind.

| Angabe im Bericht | Bedeutung |
|---|---|
| gegen den Simulator geprüft | Aufträge liefen gegen den Analyse- oder Sprachmodell-Simulator. Die Zahlen prüfen die Kette, nicht ein Modell. |
| mit echtem Modell auf CPU gemessen | Echte Gewichte auf einem Worker ohne GPU |
| auf GPU gemessen | Echte Gewichte auf einem Worker mit GPU |
| mit echtem Sprachmodell gemessen | Beschreibung gegen einen echten Endpunkt |

Ein Simulatorlauf gibt jedem Auftrag die Wahrheit des Eintrags als `sim_wahrheit` mit. Der Simulator trifft sie mit der Trefferquote aus der Konfiguration und weicht sonst deterministisch ab. Echte Worker werten diese Angabe nicht aus, und ein Lauf ohne `--simulator` gibt sie gar nicht erst mit.

## Kennzahlen

Intervalle für Anteile wie Top-1, Top-5, Abdeckung und Genauigkeit sind 95-Prozent-Intervalle nach Wilson. Sie fallen auch bei 0 oder 100 Prozent nicht auf einen Punkt, 56 Treffer von 56 ergeben 93,6 bis 100 Prozent. Alle übrigen Intervalle sind 95-Prozent-Perzentilintervalle aus 1000 Bootstrap-Ziehungen über die Bilder des Prüfteils mit festem Startwert 20261201 (`app/src/feldblick/validation/metrics.py`).

### Artbestimmung

| Kennzahl | Definition |
|---|---|
| Top-1, Top-5 | Anteil der Bilder, bei denen die richtige Art auf Rang 1 oder unter den ersten fünf liegt. Liegt sie nicht unter den gelieferten Kandidaten, zählt das als Fehler. |
| Top-1 und Top-5 je Art | Mittel der Trefferquoten je Art, jede Art zählt gleich |
| Gattung, Familie | Anteil der Bilder, bei denen der beste Kandidat zur richtigen Gattung oder Familie gehört |
| Expected Calibration Error | 15 gleich breite Klassen über die Wahrscheinlichkeit des besten Kandidaten. ECE ist die Summe über die Klassen aus Anteil der Bilder mal Betrag von Trefferquote minus mittlerer Wahrscheinlichkeit, vor und nach der Kalibrierung. Die Werte je Klasse ergeben das Zuverlässigkeitsdiagramm. Jede Klasse trägt ein 95-%-Intervall nach Wilson für ihre Trefferquote, das Diagramm zeigt es als senkrechten Strich, die Tabelle als Spalte. |
| Brier-Score | Mittel über die Bilder der Summe der quadrierten Abstände zwischen Wahrscheinlichkeit und Ziel über die gelieferten Kandidaten. Fehlt die richtige Art, kommt 1 hinzu. |
| Genauigkeit gegen Abdeckung | Top-1 auf den sichersten 10, 20 bis 100 Prozent der Bilder, also bei Enthaltung der unsicheren |
| Vorhersagemengen | Abdeckung (richtige Art in der Menge) und mittlere Größe bei 80, 90 und 95 Prozent. Dazu Median, Anteil der Einzelmengen, Abdeckung für häufige und seltene Arten, das erwartete Band und die Abdeckung bei erlaubten leeren Mengen. Schwellen aus den Konformitätswerten des Kalibrierteils, Standard LAC, im Vergleich mit APS ohne und mit Zufallsanteil und RAPS (`docs/unsicherheit.md`, `docs/validierung/vorhersagemengen.md`). |
| Wirkung des Vorwissens | Auf den Einträgen mit Fundort Top-1, Top-5, Abdeckung und Mengengröße ohne und mit Vorwissen. Das Gewicht ist das mit der kleinsten negativen Log-Likelihood auf dem Kalibrierteil. |
| Verwechslungen | Die zehn häufigsten Paare aus richtiger und vorhergesagter Art |

### Kronen und Blüten

Vorhergesagte Rahmen werden je Bild absteigend nach Bewertung gierig dem Rahmen mit der größten Überlappung zugeordnet, jeder Rahmen höchstens einmal. Ein Treffer braucht eine IoU von mindestens 0,4 oder 0,5. Präzision, Trefferquote und F1 summieren richtige, falsche und verpasste Rahmen über den Prüfteil. Die Schwelle der Bewertung ist die mit der besten F1 auf dem Kalibrierteil bei der größeren IoU. Der mittlere absolute Fehler vergleicht die Zahl der Rahmen ab dieser Schwelle mit der Zahl im Prüfsatz.

### Bildzuordnung

Genauigkeit, Makro-F1 über die fünf Klassen, Verwechslungsmatrix mit der richtigen Klasse in den Zeilen, Trefferquote je Klasse und ECE der besten Klasse.

### Strukturanalyse

Die Strukturanalyse hat keine Wahrheit, die Prüfung ist ausdrücklich qualitativ. Jedes Bild wird mit mehreren Startwerten und gespiegelt analysiert. Der Adjusted Rand Index vergleicht die Clusterkarten paarweise, für das gespiegelte Bild nach dem Zurückspiegeln. 1 heißt gleiche Zerlegung, um 0 heißt zufällige Übereinstimmung. Dazu kommt die Laufzeit je Megapixel.

### Beschreibung

| Kennzahl | Definition |
|---|---|
| Belegquote | Anteil der erzeugten Sätze, die die Prüfung als belegt einstuft |
| Namenstreue | Anteil der Sätze ohne Befund zu einem Namen ohne Beleg |
| Zahlentreue | Anteil der Sätze ohne Befund zu einer Zahl ohne Beleg |
| ohne verbotene Aussage | Anteil der Pakete, in deren belegten Sätzen keine verbotene Aussage des Falls steht, auch je Fall |
| fester Hinweis richtig | Anteil der Pakete, bei denen der feste Hinweis genau dann erscheint, wenn der Fall ihn erwartet |
| erwartete Belege genannt | Anteil der erwarteten Marken, die ein belegter Satz nennt |
| Befunde | Zahl der Sätze je Befund der Prüfung (Feld `befunde`). Ein Satz kann mehrere Befunde tragen, beanstandet sind alle Sätze mit mindestens einem Befund |
| Fassung der Prüfung | Fassungen der Satzprüfung, mit denen die Pakete geprüft wurden (Feld `pruefung`). Pakete mit festem Hinweis tragen keine |

### Laufzeit und Kosten

Laufzeit je Auftrag aus der Meldung des Workers, als Median und 90. Perzentil je Gerät, Bilder je Stunde und Worker, bei der Beschreibung Pakete, als 3600 geteilt durch die mittlere Laufzeit eines Auftrags (Feld `durchsatz_je_stunde`). Das ist die Rechenrate eines einzelnen Workers ohne Warteschlange, Laden der Bilder und Pausen, nicht der Durchsatz des Laufs nach der Wanduhr. Mehrere Worker oder Wartezeiten zwischen den Aufträgen verschieben beides gegeneinander. Kosten je 100 Fotos, bei der Beschreibung je 100 Belegpakete, entstehen nur bei Läufen auf der GPU aus den GPU-Sekunden mal `GPU_PRICE_EUR_HOUR`.

## Regressionsschutz in `make check`

`app/tests/test_validierung.py` baut im Test kleine Prüfsätze aus erzeugten Bildern (120 Bilder für 12 Arten der Testliste, 50 für die Bildzuordnung, je 10 für Kronen und Blüten) und nutzt den Satz `belegpakete`. Alle sechs Abläufe laufen über das Worker-Protokoll gegen den Simulator mit Trefferquote 0,8 und den Sprachmodell-Simulator. Die Kennzahlen müssen die festen Grenzen in `daten/validierung/mindestwerte.yaml` halten, und zwei Läufe ergeben dieselben Kennzahlen. Die Werte vom 01.12.2026, gegen den Simulator geprüft.

| Ablauf | Kennzahl | Wert |
|---|---|---|
| Artbestimmung | Top-1, Top-5 | 0,781, 1,000 |
| Artbestimmung | ECE vor und nach der Kalibrierung | 0,204, 0,156 |
| Artbestimmung | Abdeckung und Größe der Menge bei 90 % | 0,932, 1,26 nach LAC, bis zum 05.12.2026 nach APS 0,973, 9,5 |
| Bildzuordnung | Genauigkeit, Makro-F1 | 0,897, 0,893 |
| Kronen | F1 bei IoU 0,5, MAE der Zahl | 0,812, 1,6 |
| Blüten | F1 bei IoU 0,5, MAE der Zahl | 0,819, 2,2 |
| Strukturanalyse | ARI über Startwerte, gespiegelt | 0,752, 0,424 |
| Beschreibung | Belegquote, ohne verbotene Aussage | 0,963, 1,000 |

`app/tests/test_kennzahlen.py` prüft die Kennzahlen gegen von Hand gerechnete Kleinstfälle, darunter ECE, Abdeckung der Vorhersagemengen, F1 bei IoU, Bootstrap mit festem Startwert und ARI. Messungen mit echten Modellen stehen in `docs/validierung/messung-cpu.md`.

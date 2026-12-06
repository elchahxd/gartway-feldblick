# Validierungslauf kronen

Dieser Lauf ist mit echtem Modell auf CPU gemessen.

| Angabe | Wert |
|---|---|
| Lauf | `c81953e1-8a1a-41e9-90b0-b87af039b79b` |
| Prüfsatz | `baumkronen-neon` in Version 20261201 |
| Konfiguration | `cpu@1`, Alle Analysen auf der CPU-Warteschlange für Messungen ohne GPU. |
| Startwert | 20261201 |
| Modelle | deepforest-tree@cc21436bc5d572dde8ff5f93c1e71a32f563cace |
| Geräte | cpu Intel(R) Xeon(R) Processor @ 2.30GHz (4 Threads, 16 GB) |
| Codeversion | 0.1.0 |
| Ergebnisse | 194, davon fehlgeschlagene Aufträge 0 |
| Abgeschlossen | 02.12.2026 05:37 UTC |

## Kronenerkennung

Kalibrierteil 78 Bilder, Prüfteil 116 Bilder. Die Schwelle 0,30 stammt aus dem Kalibrierteil mit der besten F1.

| IoU | richtig | falsch | verpasst | Präzision | Trefferquote | F1 | 95-%-Intervall F1 |
|---|---|---|---|---|---|---|---|
| 0,4 | 2252 | 663 | 1351 | 0,773 | 0,625 | 0,691 | 0,662 bis 0,719 |
| 0,5 | 2013 | 902 | 1590 | 0,691 | 0,559 | 0,618 | 0,581 bis 0,653 |

Mittlerer absoluter Fehler der Zahl je Bild 7,83 (95-%-Intervall 5,741 bis 10,165) bei im Mittel 31,1 Objekten je Bild.

## Laufzeit und Kosten

| Gerät | Aufträge | Median ms | 90. Perzentil ms | Durchsatz je Stunde |
|---|---|---|---|---|
| cpu Intel(R) Xeon(R) Processor @ 2.30GHz (4 Threads, 16 GB) | 194 | 2846,9 | 3322,7 | 1244 |

Kosten je 100 Fotos nicht bestimmt. Kosten nur für Läufe auf der GPU mit eingestelltem Preis.

# Validierungslauf blueten

Dieser Lauf ist mit echtem Modell auf CPU gemessen.

| Angabe | Wert |
|---|---|
| Lauf | `1b30074a-6665-44cb-976c-d5238d36a473` |
| Prüfsatz | `blueten-ewd` in Version 20261201 |
| Konfiguration | `cpu@1`, Alle Analysen auf der CPU-Warteschlange für Messungen ohne GPU. |
| Startwert | 20261201 |
| Modelle | owlv2-base-ensemble@cfd3195ba4ea9592eec887ded089f4c08eff231d |
| Geräte | cpu Intel(R) Xeon(R) Processor @ 2.10GHz (4 Threads, 16 GB), cpu Intel(R) Xeon(R) Processor @ 2.30GHz (4 Threads, 16 GB) |
| Codeversion | 0.1.0 |
| Ergebnisse | 60, davon fehlgeschlagene Aufträge 0 |
| Abgeschlossen | 02.12.2026 05:48 UTC |

## Blütenzählung

Kalibrierteil 24 Bilder, Prüfteil 36 Bilder. Die Schwelle 0,25 stammt aus dem Kalibrierteil mit der besten F1.

| IoU | richtig | falsch | verpasst | Präzision | Trefferquote | F1 | 95-%-Intervall F1 |
|---|---|---|---|---|---|---|---|
| 0,4 | 579 | 1060 | 787 | 0,353 | 0,424 | 0,385 | 0,326 bis 0,439 |
| 0,5 | 558 | 1081 | 808 | 0,341 | 0,408 | 0,371 | 0,312 bis 0,424 |

Mittlerer absoluter Fehler der Zahl je Bild 33,53 (95-%-Intervall 21,444 bis 47,250) bei im Mittel 37,9 Objekten je Bild.

## Laufzeit und Kosten

| Gerät | Aufträge | Median ms | 90. Perzentil ms | Durchsatz je Stunde |
|---|---|---|---|---|
| cpu Intel(R) Xeon(R) Processor @ 2.10GHz (4 Threads, 16 GB) | 35 | 65625,0 | 83806,7 | 45 |
| cpu Intel(R) Xeon(R) Processor @ 2.30GHz (4 Threads, 16 GB) | 25 | 53256,3 | 80947,5 | 52 |

Kosten je 100 Fotos nicht bestimmt. Kosten nur für Läufe auf der GPU mit eingestelltem Preis.

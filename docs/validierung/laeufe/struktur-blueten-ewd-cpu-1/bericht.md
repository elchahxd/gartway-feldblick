# Validierungslauf struktur

Dieser Lauf ist mit echtem Modell auf CPU gemessen.

| Angabe | Wert |
|---|---|
| Lauf | `a3645660-4f78-4e02-b0ad-9337b422d7e8` |
| Prüfsatz | `blueten-ewd` in Version 20261201 |
| Konfiguration | `cpu@1`, Alle Analysen auf der CPU-Warteschlange für Messungen ohne GPU. |
| Startwert | 20261201 |
| Modelle | dinov3-vitb16@5931719e67bbdb9737e363e781fb0c67687896bc |
| Geräte | cpu Intel(R) Xeon(R) Processor @ 2.30GHz (2 Threads, 16 GB) |
| Codeversion | 0.1.0 |
| Ergebnisse | 40, davon fehlgeschlagene Aufträge 0 |
| Abgeschlossen | 03.12.2026 22:15 UTC |

## Strukturanalyse

Das ist eine qualitative Prüfung der Stabilität und keine Genauigkeit. Verglichen werden die Clusterkarten desselben Bildes mit verschiedenen Startwerten und mit dem gespiegelten Bild (Adjusted Rand Index, 1 heißt gleiche Zerlegung).

| Kennzahl | Wert |
|---|---|
| Bilder | 10 |
| ARI über Startwerte, Mittel | 0,672 |
| ARI über Startwerte, kleinster | 0,270 |
| ARI gespiegelt, Mittel | 0,568 |
| ARI gespiegelt, kleinster | 0,347 |
| Sekunden je Megapixel, Median | 10,50 |
| Sekunden je Megapixel, 90. Perzentil | 23,92 |

## Laufzeit und Kosten

| Gerät | Aufträge | Median ms | 90. Perzentil ms | Durchsatz je Stunde |
|---|---|---|---|---|
| cpu Intel(R) Xeon(R) Processor @ 2.30GHz (2 Threads, 16 GB) | 40 | 316050,5 | 720104,1 | 10 |

Kosten je 100 Fotos nicht bestimmt. Kosten nur für Läufe auf der GPU mit eingestelltem Preis.

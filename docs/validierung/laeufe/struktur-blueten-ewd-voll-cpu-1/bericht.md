# Validierungslauf struktur

Dieser Lauf ist mit echtem Modell auf CPU gemessen.

| Angabe | Wert |
|---|---|
| Lauf | `8644a221-4bdd-4181-9f74-c80bb3d95928` |
| Prüfsatz | `blueten-ewd` in Version 20261201 |
| Konfiguration | `cpu-struktur-voll@1`, Volle Qualität auf zwei Bildern auf der CPU, nur zur Messung der Laufzeit. |
| Startwert | 20261201 |
| Modelle | dinov3-vitb16@5931719e67bbdb9737e363e781fb0c67687896bc |
| Geräte | cpu Intel(R) Xeon(R) Processor @ 2.10GHz (2 Threads, 16 GB) |
| Codeversion | 0.1.0 |
| Ergebnisse | 6, davon fehlgeschlagene Aufträge 0 |
| Abgeschlossen | 05.12.2026 10:45 UTC |

## Strukturanalyse

Das ist eine qualitative Prüfung der Stabilität und keine Genauigkeit. Verglichen werden die Clusterkarten desselben Bildes mit verschiedenen Startwerten und mit dem gespiegelten Bild (Adjusted Rand Index, 1 heißt gleiche Zerlegung).

| Kennzahl | Wert |
|---|---|
| Bilder | 2 |
| ARI über Startwerte, Mittel | 0,852 |
| ARI über Startwerte, kleinster | 0,793 |
| ARI gespiegelt, Mittel | 0,683 |
| ARI gespiegelt, kleinster | 0,681 |
| Sekunden je Megapixel, Median | 57,56 |
| Sekunden je Megapixel, 90. Perzentil | 82,29 |

## Laufzeit und Kosten

| Gerät | Aufträge | Median ms | 90. Perzentil ms | Durchsatz je Stunde |
|---|---|---|---|---|
| cpu Intel(R) Xeon(R) Processor @ 2.10GHz (2 Threads, 16 GB) | 6 | 1732836,1 | 2477506,9 | 2 |

Kosten je 100 Fotos nicht bestimmt. Kosten nur für Läufe auf der GPU mit eingestelltem Preis.

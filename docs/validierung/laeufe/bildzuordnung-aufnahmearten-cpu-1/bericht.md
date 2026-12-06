# Validierungslauf bildzuordnung

Dieser Lauf ist mit echtem Modell auf CPU gemessen.

| Angabe | Wert |
|---|---|
| Lauf | `becaea4e-c7da-453e-92dd-609fea88ad42` |
| Prüfsatz | `aufnahmearten` in Version 20261201 |
| Konfiguration | `cpu@1`, Alle Analysen auf der CPU-Warteschlange für Messungen ohne GPU. |
| Startwert | 20261201 |
| Modelle | siglip2-base-patch16-224@75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2 |
| Geräte | cpu Intel(R) Xeon(R) Processor @ 2.30GHz (4 Threads, 16 GB) |
| Codeversion | 0.1.0 |
| Ergebnisse | 278, davon fehlgeschlagene Aufträge 0 |
| Abgeschlossen | 02.12.2026 05:48 UTC |

## Bildzuordnung

Prüfteil 166 Bilder.

| Kennzahl | Wert | 95-%-Intervall |
|---|---|---|
| Genauigkeit | 0,681 | 0,602 bis 0,747 |
| Makro-F1 | 0,685 | |
| ECE | 0,173 | |

### Verwechslungsmatrix

Zeilen nennen die richtige Klasse, Spalten die vorhergesagte.

| richtig | CLOSEUP | TOPDOWN | OBLIQUE | LANDSCAPE | AERIAL |
|---|---|---|---|---|---|
| CLOSEUP | 15 | 8 | 9 | 0 | 0 |
| TOPDOWN | 0 | 26 | 7 | 0 | 0 |
| OBLIQUE | 1 | 1 | 25 | 1 | 1 |
| LANDSCAPE | 0 | 0 | 21 | 17 | 0 |
| AERIAL | 0 | 4 | 0 | 0 | 30 |

## Laufzeit und Kosten

| Gerät | Aufträge | Median ms | 90. Perzentil ms | Durchsatz je Stunde |
|---|---|---|---|---|
| cpu Intel(R) Xeon(R) Processor @ 2.30GHz (4 Threads, 16 GB) | 278 | 792,1 | 1183,5 | 4334 |

Kosten je 100 Fotos nicht bestimmt. Kosten nur für Läufe auf der GPU mit eingestelltem Preis.

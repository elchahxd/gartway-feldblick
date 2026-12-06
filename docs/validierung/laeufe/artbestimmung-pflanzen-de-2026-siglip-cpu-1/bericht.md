# Validierungslauf artbestimmung

Dieser Lauf ist mit echtem Modell auf CPU gemessen.

| Angabe | Wert |
|---|---|
| Lauf | `99d819f4-5ca8-47f1-bc85-1395a23adad4` |
| Prüfsatz | `pflanzen-de-2026` in Version 20261201 |
| Konfiguration | `cpu-siglip@1`, SigLIP 2 als allgemeine Vergleichsgröße der Artbestimmung auf der CPU. |
| Startwert | 20261201 |
| Modelle | siglip2-base-patch16-224@75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2 |
| Geräte | cpu Intel(R) Xeon(R) Processor @ 2.30GHz (4 Threads, 16 GB) |
| Codeversion | 0.1.0 |
| Ergebnisse | 2790, davon fehlgeschlagene Aufträge 0 |
| Abgeschlossen | 02.12.2026 17:12 UTC |

## Artbestimmung

Kalibrierteil 1116 Bilder, Prüfteil 1674 Bilder. Bei 679 Bildern des Prüfteils war die richtige Art nicht unter den gelieferten Kandidaten. Die Temperatur 0,732 stammt aus dem Kalibrierteil.

| Kennzahl | Wert | 95-%-Intervall |
|---|---|---|
| Top-1 | 0,158 | 0,141 bis 0,176 |
| Top-5 | 0,351 | 0,328 bis 0,374 |
| Top-1 gemittelt je Art | 0,150 | |
| Top-5 gemittelt je Art | 0,338 | |
| Gattung des besten Kandidaten richtig | 0,372 | |
| Familie des besten Kandidaten richtig | 0,538 | |
| ECE vor der Kalibrierung | 0,042 | |
| ECE nach der Kalibrierung | 0,070 | 0,058 bis 0,088 |
| Brier-Score nach der Kalibrierung | 0,946 | |

![Zuverlässigkeit](zuverlaessigkeit.svg)

### Vorhersagemengen

| Niveau | Abdeckung | 95-%-Intervall | mittlere Größe |
|---|---|---|---|
| 80 % | 0,594 | 0,571 bis 0,618 | 20,00 |
| 90 % | 0,594 | 0,571 bis 0,618 | 20,00 |
| 95 % | 0,594 | 0,571 bis 0,618 | 20,00 |

![Mengen](mengen.svg)

### Genauigkeit gegen Abdeckung

| Anteil mit Antwort | Top-1 |
|---|---|
| 0,1 | 0,524 |
| 0,2 | 0,418 |
| 0,3 | 0,338 |
| 0,4 | 0,296 |
| 0,5 | 0,257 |
| 0,6 | 0,228 |
| 0,7 | 0,205 |
| 0,8 | 0,185 |
| 0,9 | 0,170 |
| 1,0 | 0,158 |

![Enthaltung](enthaltung.svg)

### Wirkung des Vorwissens

Gewicht 1,00, gewählt auf 1116 Bildern des Kalibrierteils mit Fundort. Verglichen auf 1674 Bildern des Prüfteils mit Fundort.

| Variante | Top-1 | 95-%-Intervall | Top-5 | Abdeckung 90 % | Größe 90 % |
|---|---|---|---|---|---|
| ohne Vorwissen | 0,158 | 0,141 bis 0,176 | 0,351 | 0,594 | 20,00 |
| mit Vorwissen | 0,434 | 0,411 bis 0,458 | 0,593 | 0,594 | 20,00 |

### Häufigste Verwechslungen

| richtig | vorhergesagt | Anzahl |
|---|---|---|
| *Anemone nemorosa* | *Anemone sylvestris* | 9 |
| *Lamium purpureum* | *Lamium amplexicaule* | 9 |
| *Lathyrus pratensis* | *Hippocrepis comosa* | 9 |
| *Primula elatior* | *Primula veris* | 9 |
| *Veronica persica* | *Veronica dillenii* | 9 |
| *Fragaria vesca* | *Fragaria moschata x vesca* | 8 |
| *Veronica chamaedrys* | *Veronica dillenii* | 8 |
| *Convolvulus arvensis* | *Calystegia pulchra* | 7 |
| *Cornus sanguinea* | *Cornus sericea* | 7 |
| *Epilobium hirsutum* | *Epilobium roseum* | 7 |

## Laufzeit und Kosten

| Gerät | Aufträge | Median ms | 90. Perzentil ms | Durchsatz je Stunde |
|---|---|---|---|---|
| cpu Intel(R) Xeon(R) Processor @ 2.30GHz (4 Threads, 16 GB) | 2790 | 362,9 | 435,0 | 1078 |

Kosten je 100 Fotos nicht bestimmt. Kosten nur für Läufe auf der GPU mit eingestelltem Preis.

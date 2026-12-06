# Validierungslauf artbestimmung

Dieser Lauf ist mit echtem Modell auf CPU gemessen.

| Angabe | Wert |
|---|---|
| Lauf | `5a435eb3-7256-424f-813a-5e659ebd130c` |
| Prüfsatz | `pflanzen-de-2026` in Version 20261201 |
| Konfiguration | `cpu-siglip@1`, SigLIP 2 als allgemeine Vergleichsgröße der Artbestimmung auf der CPU. |
| Startwert | 20261201 |
| Modelle | siglip2-base-patch16-224@75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2 |
| Geräte | cpu Intel(R) Xeon(R) Processor @ 2.30GHz (2 Threads, 16 GB) |
| Codeversion | 0.1.0 |
| Ergebnisse | 2790, davon fehlgeschlagene Aufträge 0 |
| Abgeschlossen | 03.12.2026 21:59 UTC |

## Artbestimmung

Kalibrierteil 1116 Bilder, Prüfteil 1674 Bilder. Bei 677 Bildern des Prüfteils war die richtige Art nicht unter den gelieferten Kandidaten. Die Temperatur 0,730 stammt aus dem Kalibrierteil.

| Kennzahl | Wert | 95-%-Intervall |
|---|---|---|
| Top-1 | 0,159 | 0,142 bis 0,177 |
| Top-5 | 0,355 | 0,332 bis 0,378 |
| Top-1 gemittelt je Art | 0,152 | |
| Top-5 gemittelt je Art | 0,342 | |
| Gattung des besten Kandidaten richtig | 0,372 | |
| Familie des besten Kandidaten richtig | 0,538 | |
| ECE vor der Kalibrierung | 0,041 | |
| ECE nach der Kalibrierung | 0,071 | 0,060 bis 0,090 |
| Brier-Score nach der Kalibrierung | 0,945 | |

![Zuverlässigkeit](zuverlaessigkeit.svg)

### Vorhersagemengen

| Niveau | Abdeckung | 95-%-Intervall | mittlere Größe |
|---|---|---|---|
| 80 % | 0,596 | 0,572 bis 0,619 | 20,00 |
| 90 % | 0,596 | 0,572 bis 0,619 | 20,00 |
| 95 % | 0,596 | 0,572 bis 0,619 | 20,00 |

![Mengen](mengen.svg)

### Genauigkeit gegen Abdeckung

| Anteil mit Antwort | Top-1 |
|---|---|
| 0,1 | 0,524 |
| 0,2 | 0,421 |
| 0,3 | 0,334 |
| 0,4 | 0,294 |
| 0,5 | 0,257 |
| 0,6 | 0,229 |
| 0,7 | 0,205 |
| 0,8 | 0,186 |
| 0,9 | 0,171 |
| 1,0 | 0,159 |

![Enthaltung](enthaltung.svg)

### Wirkung des Vorwissens

Gewicht 1,00, gewählt auf 1116 Bildern des Kalibrierteils mit Fundort. Verglichen auf 1674 Bildern des Prüfteils mit Fundort.

| Variante | Top-1 | 95-%-Intervall | Top-5 | Abdeckung 90 % | Größe 90 % |
|---|---|---|---|---|---|
| ohne Vorwissen | 0,159 | 0,142 bis 0,177 | 0,355 | 0,596 | 20,00 |
| mit Vorwissen | 0,435 | 0,412 bis 0,459 | 0,594 | 0,596 | 20,00 |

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
| cpu Intel(R) Xeon(R) Processor @ 2.30GHz (2 Threads, 16 GB) | 2790 | 411,6 | 554,2 | 5327 |

Kosten je 100 Fotos nicht bestimmt. Kosten nur für Läufe auf der GPU mit eingestelltem Preis.

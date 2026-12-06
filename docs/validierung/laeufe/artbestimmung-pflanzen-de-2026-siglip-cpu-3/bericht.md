# Validierungslauf artbestimmung

Dieser Lauf ist mit echtem Modell auf CPU gemessen.

| Angabe | Wert |
|---|---|
| Lauf | `542c19b4-db46-48cf-a49a-4f378e0ec3c3` |
| Prüfsatz | `pflanzen-de-2026` in Version 20261201 |
| Konfiguration | `cpu-siglip@1`, SigLIP 2 als allgemeine Vergleichsgröße der Artbestimmung auf der CPU. |
| Startwert | 20261201 |
| Modelle | siglip2-base-patch16-224@75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2 |
| Geräte | cpu Intel(R) Xeon(R) Processor @ 2.10GHz (4 Threads, 16 GB) |
| Codeversion | 0.1.0 |
| Ergebnisse | 2790, davon fehlgeschlagene Aufträge 0 |
| Abgeschlossen | 06.12.2026 01:00 UTC |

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
| ECE vor der Kalibrierung | 0,041 | 0,032 bis 0,059 |
| ECE nach der Kalibrierung | 0,071 | 0,060 bis 0,090 |
| Brier-Score nach der Kalibrierung | 0,945 | |

![Zuverlässigkeit](zuverlaessigkeit.svg)

### Vorhersagemengen

Verfahren LAC. Die Menge enthält immer mindestens den besten Kandidaten. Das erwartete Band gilt für Mengen, die auch leer sein dürfen. Ist die Top-1-Genauigkeit höher als das Niveau, liegt die Abdeckung mit Mindestmenge deshalb darüber.

| Niveau | Abdeckung | 95-%-Intervall | mittlere Größe | Median | Einzelmengen | erwartetes Band | Abdeckung bei erlaubten leeren Mengen |
|---|---|---|---|---|---|---|---|
| 80 % | 0,596 | 0,572 bis 0,619 | 20,00 | 20,0 | 0,000 | 0,800 bis 0,801 | 0,596 |
| 90 % | 0,596 | 0,572 bis 0,619 | 20,00 | 20,0 | 0,000 | 0,900 bis 0,901 | 0,596 |
| 95 % | 0,596 | 0,572 bis 0,619 | 20,00 | 20,0 | 0,000 | 0,950 bis 0,951 | 0,596 |

Vergleich der Verfahren bei 90 % auf demselben Kalibrierteil. RAPS stimmt seinen Aufschlag (0,001 je Rang ab Rang 21) auf 325 Bildern des Kalibrierteils ab und bestimmt die Schwelle auf den übrigen 791. Selten heißt weniger Fundmeldungen als der Median der Arten im Prüfteil.

| Verfahren | Abdeckung | 95-%-Intervall | mittlere Größe | Median | Einzelmengen | häufige Arten | seltene Arten |
|---|---|---|---|---|---|---|---|
| LAC | 0,596 | 0,572 bis 0,619 | 20,00 | 20,0 | 0,000 | 0,578 | 0,616 |
| APS ohne Zufallsanteil | 0,596 | 0,572 bis 0,619 | 20,00 | 20,0 | 0,000 | 0,578 | 0,616 |
| APS mit Zufallsanteil | 0,596 | 0,572 bis 0,619 | 20,00 | 20,0 | 0,000 | 0,578 | 0,616 |
| RAPS | 0,596 | 0,572 bis 0,619 | 20,00 | 20,0 | 0,000 | 0,578 | 0,616 |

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

Gewicht 1,00, gewählt auf 1116 Bildern des Kalibrierteils mit Fundort. Verglichen auf 1674 Bildern des Prüfteils mit Fundort. Das Vorwissen zählt nur Fundmeldungen aus den Jahren vor der Beobachtung, damit die Prüfbilder nicht in ihr eigenes Vorwissen eingehen.

| Variante | Top-1 | 95-%-Intervall | Top-5 | Abdeckung 90 % | Größe 90 % |
|---|---|---|---|---|---|
| ohne Vorwissen | 0,159 | 0,142 bis 0,177 | 0,355 | 0,596 | 20,00 |
| mit Vorwissen | 0,427 | 0,404 bis 0,451 | 0,593 | 0,596 | 20,00 |

Mit Vorwissen.

Vergleich der Verfahren bei 90 % auf demselben Kalibrierteil. RAPS stimmt seinen Aufschlag (0,001 je Rang ab Rang 21) auf 325 Bildern des Kalibrierteils ab und bestimmt die Schwelle auf den übrigen 791. Selten heißt weniger Fundmeldungen als der Median der Arten im Prüfteil.

| Verfahren | Abdeckung | 95-%-Intervall | mittlere Größe | Median | Einzelmengen | häufige Arten | seltene Arten |
|---|---|---|---|---|---|---|---|
| LAC | 0,596 | 0,572 bis 0,619 | 20,00 | 20,0 | 0,000 | 0,578 | 0,616 |
| APS ohne Zufallsanteil | 0,596 | 0,572 bis 0,619 | 20,00 | 20,0 | 0,000 | 0,578 | 0,616 |
| APS mit Zufallsanteil | 0,596 | 0,572 bis 0,619 | 20,00 | 20,0 | 0,000 | 0,578 | 0,616 |
| RAPS | 0,596 | 0,572 bis 0,619 | 20,00 | 20,0 | 0,000 | 0,578 | 0,616 |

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

| Gerät | Aufträge | Median ms | 90. Perzentil ms | Bilder je Stunde und Worker |
|---|---|---|---|---|
| cpu Intel(R) Xeon(R) Processor @ 2.10GHz (4 Threads, 16 GB) | 2790 | 287,3 | 322,5 | 9299 |

Kosten je 100 Fotos nicht bestimmt. Kosten nur für Läufe auf der GPU mit eingestelltem Preis.

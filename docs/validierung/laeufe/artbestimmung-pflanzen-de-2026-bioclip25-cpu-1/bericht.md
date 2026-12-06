# Validierungslauf artbestimmung

Dieser Lauf ist mit echtem Modell auf CPU gemessen.

| Angabe | Wert |
|---|---|
| Lauf | `dd067700-c05c-49b8-824e-dd009e436d66` |
| Prüfsatz | `pflanzen-de-2026` in Version 20261201 |
| Konfiguration | `cpu-bioclip25@1`, BioCLIP 2.5 als neuere Fassung derselben Familie im Vergleich zu BioCLIP 2 auf der CPU. |
| Startwert | 20261201 |
| Modelle | bioclip-2.5-vith14@6e3d04e3d6522012c88181085c5ae666e14c45cd |
| Geräte | cpu Intel(R) Xeon(R) Processor @ 2.10GHz (2 Threads, 16 GB) |
| Codeversion | 0.1.0 |
| Ergebnisse | 2790, davon fehlgeschlagene Aufträge 0 |
| Abgeschlossen | 06.12.2026 00:59 UTC |

## Artbestimmung

Kalibrierteil 1116 Bilder, Prüfteil 1674 Bilder. Bei 5 Bildern des Prüfteils war die richtige Art nicht unter den gelieferten Kandidaten. Die Temperatur 1,577 stammt aus dem Kalibrierteil.

| Kennzahl | Wert | 95-%-Intervall |
|---|---|---|
| Top-1 | 0,960 | 0,950 bis 0,968 |
| Top-5 | 0,992 | 0,987 bis 0,996 |
| Top-1 gemittelt je Art | 0,953 | |
| Top-5 gemittelt je Art | 0,993 | |
| Gattung des besten Kandidaten richtig | 0,985 | |
| Familie des besten Kandidaten richtig | 0,990 | |
| ECE vor der Kalibrierung | 0,021 | 0,016 bis 0,032 |
| ECE nach der Kalibrierung | 0,013 | 0,010 bis 0,024 |
| Brier-Score nach der Kalibrierung | 0,063 | |

![Zuverlässigkeit](zuverlaessigkeit.svg)

### Vorhersagemengen

Verfahren LAC. Die Menge enthält immer mindestens den besten Kandidaten. Das erwartete Band gilt für Mengen, die auch leer sein dürfen. Ist die Top-1-Genauigkeit höher als das Niveau, liegt die Abdeckung mit Mindestmenge deshalb darüber.

| Niveau | Abdeckung | 95-%-Intervall | mittlere Größe | Median | Einzelmengen | erwartetes Band | Abdeckung bei erlaubten leeren Mengen |
|---|---|---|---|---|---|---|---|
| 80 % | 0,960 | 0,950 bis 0,968 | 1,00 | 1,0 | 1,000 | 0,800 bis 0,801 | 0,791 |
| 90 % | 0,960 | 0,950 bis 0,968 | 1,00 | 1,0 | 1,000 | 0,900 bis 0,901 | 0,887 |
| 95 % | 0,960 | 0,950 bis 0,968 | 1,00 | 1,0 | 1,000 | 0,950 bis 0,951 | 0,926 |

Vergleich der Verfahren bei 90 % auf demselben Kalibrierteil. RAPS stimmt seinen Aufschlag (0,200 je Rang ab Rang 1) auf 325 Bildern des Kalibrierteils ab und bestimmt die Schwelle auf den übrigen 791. Selten heißt weniger Fundmeldungen als der Median der Arten im Prüfteil.

| Verfahren | Abdeckung | 95-%-Intervall | mittlere Größe | Median | Einzelmengen | häufige Arten | seltene Arten |
|---|---|---|---|---|---|---|---|
| LAC | 0,960 | 0,950 bis 0,968 | 1,00 | 1,0 | 1,000 | 0,975 | 0,943 |
| APS ohne Zufallsanteil | 0,996 | 0,991 bis 0,998 | 5,87 | 4,0 | 0,237 | 0,998 | 0,994 |
| APS mit Zufallsanteil | 0,979 | 0,970 bis 0,984 | 1,17 | 1,0 | 0,931 | 0,987 | 0,969 |
| RAPS | 0,965 | 0,955 bis 0,973 | 1,03 | 1,0 | 0,970 | 0,980 | 0,948 |

![Mengen](mengen.svg)

### Genauigkeit gegen Abdeckung

| Anteil mit Antwort | Top-1 |
|---|---|
| 0,1 | 1,000 |
| 0,2 | 1,000 |
| 0,3 | 1,000 |
| 0,4 | 1,000 |
| 0,5 | 0,999 |
| 0,6 | 0,997 |
| 0,7 | 0,997 |
| 0,8 | 0,994 |
| 0,9 | 0,989 |
| 1,0 | 0,960 |

![Enthaltung](enthaltung.svg)

### Wirkung des Vorwissens

Gewicht 0,75, gewählt auf 1116 Bildern des Kalibrierteils mit Fundort. Verglichen auf 1674 Bildern des Prüfteils mit Fundort. Das Vorwissen zählt nur Fundmeldungen aus den Jahren vor der Beobachtung, damit die Prüfbilder nicht in ihr eigenes Vorwissen eingehen.

| Variante | Top-1 | 95-%-Intervall | Top-5 | Abdeckung 90 % | Größe 90 % |
|---|---|---|---|---|---|
| ohne Vorwissen | 0,960 | 0,950 bis 0,968 | 0,992 | 0,960 | 1,00 |
| mit Vorwissen | 0,976 | 0,967 bis 0,982 | 0,996 | 0,976 | 1,00 |

Mit Vorwissen.

Vergleich der Verfahren bei 90 % auf demselben Kalibrierteil. RAPS stimmt seinen Aufschlag (0,200 je Rang ab Rang 1) auf 325 Bildern des Kalibrierteils ab und bestimmt die Schwelle auf den übrigen 791. Selten heißt weniger Fundmeldungen als der Median der Arten im Prüfteil.

| Verfahren | Abdeckung | 95-%-Intervall | mittlere Größe | Median | Einzelmengen | häufige Arten | seltene Arten |
|---|---|---|---|---|---|---|---|
| LAC | 0,976 | 0,967 bis 0,982 | 1,00 | 1,0 | 1,000 | 0,984 | 0,966 |
| APS ohne Zufallsanteil | 0,996 | 0,991 bis 0,998 | 3,91 | 3,0 | 0,252 | 0,998 | 0,994 |
| APS mit Zufallsanteil | 0,982 | 0,975 bis 0,987 | 1,04 | 1,0 | 0,975 | 0,991 | 0,972 |
| RAPS | 0,979 | 0,971 bis 0,985 | 1,01 | 1,0 | 0,990 | 0,988 | 0,969 |

### Häufigste Verwechslungen

| richtig | vorhergesagt | Anzahl |
|---|---|---|
| *Galium album* | *Galium mollugo* | 5 |
| *Betula pendula* | *Betula pubescens* | 2 |
| *Erigeron annuus* | *Erigeron strigosus* | 2 |
| *Pinus sylvestris* | *Pinus nigra* | 2 |
| *Plantago lanceolata* | *Plantago media* | 2 |
| *Quercus robur* | *Quercus petraea* | 2 |
| *Symphytum officinale* | *Symphytum bohemicum* | 2 |
| *Vicia cracca* | *Vicia tenuifolia* | 2 |
| *Achillea millefolium* | *Achillea setacea* | 1 |
| *Agrimonia eupatoria* | *Agrimonia procera* | 1 |

## Laufzeit und Kosten

| Gerät | Aufträge | Median ms | 90. Perzentil ms | Bilder je Stunde und Worker |
|---|---|---|---|---|
| cpu Intel(R) Xeon(R) Processor @ 2.10GHz (2 Threads, 16 GB) | 2790 | 1733,5 | 2998,0 | 1373 |

Kosten je 100 Fotos nicht bestimmt. Kosten nur für Läufe auf der GPU mit eingestelltem Preis.

# Validierungslauf artbestimmung

Dieser Lauf ist mit echtem Modell auf CPU gemessen.

| Angabe | Wert |
|---|---|
| Lauf | `9e3596a4-badb-4236-9725-3b24032444c1` |
| Prüfsatz | `pflanzen-de-2026` in Version 20261201 |
| Konfiguration | `cpu@1`, Alle Analysen auf der CPU-Warteschlange für Messungen ohne GPU. |
| Startwert | 20261201 |
| Modelle | bioclip-2@2957b322090f9cb17ae72c71981c7218a28d81e0 |
| Geräte | cpu Intel(R) Xeon(R) Processor @ 2.10GHz (4 Threads, 16 GB) |
| Codeversion | 0.1.0 |
| Ergebnisse | 2790, davon fehlgeschlagene Aufträge 0 |
| Abgeschlossen | 06.12.2026 00:59 UTC |

## Artbestimmung

Kalibrierteil 1116 Bilder, Prüfteil 1674 Bilder. Bei 7 Bildern des Prüfteils war die richtige Art nicht unter den gelieferten Kandidaten. Die Temperatur 0,616 stammt aus dem Kalibrierteil.

| Kennzahl | Wert | 95-%-Intervall |
|---|---|---|
| Top-1 | 0,920 | 0,907 bis 0,933 |
| Top-5 | 0,989 | 0,982 bis 0,993 |
| Top-1 gemittelt je Art | 0,912 | |
| Top-5 gemittelt je Art | 0,986 | |
| Gattung des besten Kandidaten richtig | 0,974 | |
| Familie des besten Kandidaten richtig | 0,986 | |
| ECE vor der Kalibrierung | 0,075 | 0,064 bis 0,087 |
| ECE nach der Kalibrierung | 0,026 | 0,021 bis 0,039 |
| Brier-Score nach der Kalibrierung | 0,125 | |

![Zuverlässigkeit](zuverlaessigkeit.svg)

### Vorhersagemengen

Verfahren LAC. Die Menge enthält immer mindestens den besten Kandidaten. Das erwartete Band gilt für Mengen, die auch leer sein dürfen. Ist die Top-1-Genauigkeit höher als das Niveau, liegt die Abdeckung mit Mindestmenge deshalb darüber.

| Niveau | Abdeckung | 95-%-Intervall | mittlere Größe | Median | Einzelmengen | erwartetes Band | Abdeckung bei erlaubten leeren Mengen |
|---|---|---|---|---|---|---|---|
| 80 % | 0,920 | 0,907 bis 0,933 | 1,00 | 1,0 | 1,000 | 0,800 bis 0,801 | 0,793 |
| 90 % | 0,920 | 0,907 bis 0,933 | 1,00 | 1,0 | 1,000 | 0,900 bis 0,901 | 0,894 |
| 95 % | 0,937 | 0,924 bis 0,947 | 1,06 | 1,0 | 0,940 | 0,950 bis 0,951 | 0,937 |

Vergleich der Verfahren bei 90 % auf demselben Kalibrierteil. RAPS stimmt seinen Aufschlag (0,200 je Rang ab Rang 1) auf 325 Bildern des Kalibrierteils ab und bestimmt die Schwelle auf den übrigen 791. Selten heißt weniger Fundmeldungen als der Median der Arten im Prüfteil.

| Verfahren | Abdeckung | 95-%-Intervall | mittlere Größe | Median | Einzelmengen | häufige Arten | seltene Arten |
|---|---|---|---|---|---|---|---|
| LAC | 0,920 | 0,907 bis 0,933 | 1,00 | 1,0 | 1,000 | 0,935 | 0,904 |
| APS ohne Zufallsanteil | 0,994 | 0,989 bis 0,997 | 6,25 | 4,0 | 0,222 | 0,993 | 0,995 |
| APS mit Zufallsanteil | 0,959 | 0,948 bis 0,967 | 1,28 | 1,0 | 0,832 | 0,970 | 0,946 |
| RAPS | 0,939 | 0,926 bis 0,949 | 1,07 | 1,0 | 0,931 | 0,949 | 0,926 |

![Mengen](mengen.svg)

### Genauigkeit gegen Abdeckung

| Anteil mit Antwort | Top-1 |
|---|---|
| 0,1 | 0,994 |
| 0,2 | 0,997 |
| 0,3 | 0,998 |
| 0,4 | 0,999 |
| 0,5 | 0,998 |
| 0,6 | 0,996 |
| 0,7 | 0,991 |
| 0,8 | 0,977 |
| 0,9 | 0,960 |
| 1,0 | 0,921 |

![Enthaltung](enthaltung.svg)

### Wirkung des Vorwissens

Gewicht 1,00, gewählt auf 1116 Bildern des Kalibrierteils mit Fundort. Verglichen auf 1674 Bildern des Prüfteils mit Fundort. Das Vorwissen zählt nur Fundmeldungen aus den Jahren vor der Beobachtung, damit die Prüfbilder nicht in ihr eigenes Vorwissen eingehen.

| Variante | Top-1 | 95-%-Intervall | Top-5 | Abdeckung 90 % | Größe 90 % |
|---|---|---|---|---|---|
| ohne Vorwissen | 0,920 | 0,907 bis 0,933 | 0,989 | 0,920 | 1,00 |
| mit Vorwissen | 0,968 | 0,959 bis 0,976 | 0,995 | 0,968 | 1,00 |

Mit Vorwissen.

Vergleich der Verfahren bei 90 % auf demselben Kalibrierteil. RAPS stimmt seinen Aufschlag (0,100 je Rang ab Rang 1) auf 325 Bildern des Kalibrierteils ab und bestimmt die Schwelle auf den übrigen 791. Selten heißt weniger Fundmeldungen als der Median der Arten im Prüfteil.

| Verfahren | Abdeckung | 95-%-Intervall | mittlere Größe | Median | Einzelmengen | häufige Arten | seltene Arten |
|---|---|---|---|---|---|---|---|
| LAC | 0,968 | 0,959 bis 0,976 | 1,00 | 1,0 | 1,000 | 0,978 | 0,958 |
| APS ohne Zufallsanteil | 0,995 | 0,991 bis 0,998 | 3,85 | 3,0 | 0,239 | 0,996 | 0,995 |
| APS mit Zufallsanteil | 0,981 | 0,973 bis 0,986 | 1,05 | 1,0 | 0,962 | 0,985 | 0,976 |
| RAPS | 0,976 | 0,967 bis 0,982 | 1,02 | 1,0 | 0,979 | 0,983 | 0,967 |

### Häufigste Verwechslungen

| richtig | vorhergesagt | Anzahl |
|---|---|---|
| *Alnus glutinosa* | *Alnus glutinosa x incana* | 6 |
| *Symphytum officinale* | *Symphytum uplandicum* | 4 |
| *Ficaria verna* | *Ranunculus ficaria* | 3 |
| *Pinus sylvestris* | *Pinus nigra* | 3 |
| *Symphytum officinale* | *Symphytum bohemicum* | 3 |
| *Agrimonia eupatoria* | *Agrimonia procera* | 2 |
| *Angelica sylvestris* | *Angelica spec* | 2 |
| *Betula pendula* | *Betula populifolia* | 2 |
| *Erigeron annuus* | *Erigeron strigosus* | 2 |
| *Fragaria vesca* | *Fragaria moschata x vesca* | 2 |

## Laufzeit und Kosten

| Gerät | Aufträge | Median ms | 90. Perzentil ms | Bilder je Stunde und Worker |
|---|---|---|---|---|
| cpu Intel(R) Xeon(R) Processor @ 2.10GHz (4 Threads, 16 GB) | 2790 | 908,8 | 1051,7 | 2770 |

Kosten je 100 Fotos nicht bestimmt. Kosten nur für Läufe auf der GPU mit eingestelltem Preis.

# Validierungslauf artbestimmung

Dieser Lauf ist mit echtem Modell auf CPU gemessen.

| Angabe | Wert |
|---|---|
| Lauf | `b7f77af8-6eea-42a9-b269-ea36de7e8d7e` |
| Prüfsatz | `pflanzen-de-2026` in Version 20261201 |
| Konfiguration | `cpu@1`, Alle Analysen auf der CPU-Warteschlange für Messungen ohne GPU. |
| Startwert | 20261201 |
| Modelle | bioclip-2@2957b322090f9cb17ae72c71981c7218a28d81e0 |
| Geräte | cpu Intel(R) Xeon(R) Processor @ 2.30GHz (2 Threads, 16 GB) |
| Codeversion | 0.1.0 |
| Ergebnisse | 2790, davon fehlgeschlagene Aufträge 0 |
| Abgeschlossen | 03.12.2026 21:59 UTC |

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
| ECE vor der Kalibrierung | 0,075 | |
| ECE nach der Kalibrierung | 0,026 | 0,021 bis 0,039 |
| Brier-Score nach der Kalibrierung | 0,125 | |

![Zuverlässigkeit](zuverlaessigkeit.svg)

### Vorhersagemengen

| Niveau | Abdeckung | 95-%-Intervall | mittlere Größe |
|---|---|---|---|
| 80 % | 0,991 | 0,985 bis 0,995 | 4,48 |
| 90 % | 0,994 | 0,989 bis 0,997 | 6,25 |
| 95 % | 0,994 | 0,989 bis 0,997 | 8,00 |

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

Gewicht 1,00, gewählt auf 1116 Bildern des Kalibrierteils mit Fundort. Verglichen auf 1674 Bildern des Prüfteils mit Fundort.

| Variante | Top-1 | 95-%-Intervall | Top-5 | Abdeckung 90 % | Größe 90 % |
|---|---|---|---|---|---|
| ohne Vorwissen | 0,920 | 0,907 bis 0,933 | 0,989 | 0,994 | 6,25 |
| mit Vorwissen | 0,970 | 0,960 bis 0,977 | 0,995 | 0,995 | 3,84 |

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

| Gerät | Aufträge | Median ms | 90. Perzentil ms | Durchsatz je Stunde |
|---|---|---|---|---|
| cpu Intel(R) Xeon(R) Processor @ 2.30GHz (2 Threads, 16 GB) | 2790 | 1793,8 | 3935,8 | 1061 |

Kosten je 100 Fotos nicht bestimmt. Kosten nur für Läufe auf der GPU mit eingestelltem Preis.

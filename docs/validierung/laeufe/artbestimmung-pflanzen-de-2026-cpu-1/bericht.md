# Validierungslauf artbestimmung

Dieser Lauf ist mit echtem Modell auf CPU gemessen.

| Angabe | Wert |
|---|---|
| Lauf | `a0cba4fd-d823-481f-b1a4-c427c36607c5` |
| Prüfsatz | `pflanzen-de-2026` in Version 20261201 |
| Konfiguration | `cpu@1`, Alle Analysen auf der CPU-Warteschlange für Messungen ohne GPU. |
| Startwert | 20261201 |
| Modelle | bioclip-2@2957b322090f9cb17ae72c71981c7218a28d81e0 |
| Geräte | cpu Intel(R) Xeon(R) Processor @ 2.10GHz (4 Threads, 16 GB), cpu Intel(R) Xeon(R) Processor @ 2.30GHz (4 Threads, 16 GB) |
| Codeversion | 0.1.0 |
| Ergebnisse | 2790, davon fehlgeschlagene Aufträge 0 |
| Abgeschlossen | 02.12.2026 05:43 UTC |

## Artbestimmung

Kalibrierteil 1116 Bilder, Prüfteil 1674 Bilder. Bei 7 Bildern des Prüfteils war die richtige Art nicht unter den gelieferten Kandidaten. Die Temperatur 0,607 stammt aus dem Kalibrierteil.

| Kennzahl | Wert | 95-%-Intervall |
|---|---|---|
| Top-1 | 0,916 | 0,902 bis 0,929 |
| Top-5 | 0,988 | 0,983 bis 0,993 |
| Top-1 gemittelt je Art | 0,908 | |
| Top-5 gemittelt je Art | 0,984 | |
| Gattung des besten Kandidaten richtig | 0,974 | |
| Familie des besten Kandidaten richtig | 0,986 | |
| ECE vor der Kalibrierung | 0,087 | |
| ECE nach der Kalibrierung | 0,036 | 0,026 bis 0,048 |
| Brier-Score nach der Kalibrierung | 0,141 | |

![Zuverlässigkeit](zuverlaessigkeit.svg)

### Vorhersagemengen

| Niveau | Abdeckung | 95-%-Intervall | mittlere Größe |
|---|---|---|---|
| 80 % | 0,992 | 0,987 bis 0,996 | 4,47 |
| 90 % | 0,994 | 0,990 bis 0,998 | 6,25 |
| 95 % | 0,994 | 0,990 bis 0,998 | 8,01 |

![Mengen](mengen.svg)

### Genauigkeit gegen Abdeckung

| Anteil mit Antwort | Top-1 |
|---|---|
| 0,1 | 0,994 |
| 0,2 | 0,997 |
| 0,3 | 0,998 |
| 0,4 | 0,999 |
| 0,5 | 0,996 |
| 0,6 | 0,996 |
| 0,7 | 0,987 |
| 0,8 | 0,966 |
| 0,9 | 0,950 |
| 1,0 | 0,916 |

![Enthaltung](enthaltung.svg)

### Wirkung des Vorwissens

Gewicht 1,00, gewählt auf 1116 Bildern des Kalibrierteils mit Fundort. Verglichen auf 1674 Bildern des Prüfteils mit Fundort.

| Variante | Top-1 | 95-%-Intervall | Top-5 | Abdeckung 90 % | Größe 90 % |
|---|---|---|---|---|---|
| ohne Vorwissen | 0,916 | 0,902 bis 0,929 | 0,988 | 0,994 | 6,25 |
| mit Vorwissen | 0,969 | 0,960 bis 0,976 | 0,995 | 0,996 | 4,20 |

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
| cpu Intel(R) Xeon(R) Processor @ 2.10GHz (4 Threads, 16 GB) | 2789 | 548,8 | 817,5 | 4657 |
| cpu Intel(R) Xeon(R) Processor @ 2.30GHz (4 Threads, 16 GB) | 1 | 10441,5 | 10441,5 | 345 |

Kosten je 100 Fotos nicht bestimmt. Kosten nur für Läufe auf der GPU mit eingestelltem Preis.

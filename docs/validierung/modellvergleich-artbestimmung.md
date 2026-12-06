# Modellvergleich der Artbestimmung

Dieser Bericht vergleicht drei Modelle für die Artbestimmung auf demselben Prüfteil, mit derselben Kandidatenliste, derselben Kalibrierung und demselben Startwert. Alle Zahlen sind mit echtem Modell auf CPU gemessen. Auf der GPU ist keines der Modelle gemessen. Die Empfehlung je Einsatz steht in `docs/modellwahl.md`.

| Angabe | Wert |
|---|---|
| Prüfsatz | Satz 1 `pflanzen-de-2026` in Version 20261201, Kalibrierteil 1116 Bilder, Prüfteil 1674 Bilder, 150 Arten |
| Kandidatenliste | `gefaesspflanzen-de` mit 3942 Namen, jeder Name einmal |
| Kalibrierung | Temperatur und Schwellen der Vorhersagemengen aus dem Kalibrierteil, Gewicht des Vorwissens auf dem Kalibrierteil gewählt |
| Vorwissen | Fundmeldungen im Umkreis des Fundorts aus den Jahren vor der Beobachtung (E-277) |
| Startwert | 20261201 |
| Rechner der Läufe | Intel Xeon mit 2,10 und 2,30 GHz, 16 GB, keine GPU, 2 Threads je Worker im Lauf mit BioCLIP 2.5, 4 in den Läufen `cpu-3` und `siglip-cpu-3` |

## Die drei Modelle

| Modell | Bildteil | Gewichte | Lizenz | Rolle in Feldblick |
|---|---|---|---|---|
| BioCLIP 2 (`imageomics/bioclip-2`) | ViT-L/14 | 1,7 GB | MIT | Standard |
| BioCLIP 2.5 (`imageomics/bioclip-2.5-vith14`) | ViT-H/14 | 3,9 GB | MIT | wählbar über `ANALYSE_BEVORZUGT` |
| SigLIP 2 Base (`google/siglip2-base-patch16-224`) | ViT-B/16 | 1,5 GB | Apache-2.0 | allgemeine Vergleichsgröße, kein Modell für Arten |

## Qualität

| Kennzahl | BioCLIP 2 | BioCLIP 2.5 | SigLIP 2 Base |
|---|---|---|---|
| Top-1 ohne Vorwissen | 0,920 (0,907 bis 0,933) | **0,960** (0,950 bis 0,968) | 0,159 (0,142 bis 0,177) |
| Top-5 ohne Vorwissen | 0,989 | **0,992** | 0,355 |
| Top-1 gemittelt je Art | 0,913 | **0,953** | 0,152 |
| Gattung des besten Kandidaten | 0,974 | **0,985** | 0,372 |
| Familie des besten Kandidaten | 0,986 | **0,990** | 0,538 |
| Top-1 mit Vorwissen | 0,968 (0,959 bis 0,976) | **0,976** (0,967 bis 0,982) | 0,427 (0,404 bis 0,451) |
| Gewicht des Vorwissens | 1,00 | 0,75 | 1,00 |
| ECE vor der Kalibrierung | 0,075 (0,064 bis 0,087) | **0,021** (0,016 bis 0,032) | 0,041 (0,032 bis 0,059) |
| ECE nach der Kalibrierung | 0,026 (0,021 bis 0,039) | **0,013** (0,010 bis 0,024) | 0,071 (0,060 bis 0,090) |
| Brier-Score nach der Kalibrierung | 0,125 | **0,063** | 0,945 |
| Abdeckung der 90-%-Menge nach LAC | 0,920 (0,907 bis 0,933) | 0,960 (0,950 bis 0,968) | 0,596 (0,572 bis 0,619) |
| mittlere Größe der 90-%-Menge ohne und mit Vorwissen | 1,00 und 1,00 | 1,00 und 1,00 | 20 und 20 |
| richtige Art nicht unter den gelieferten Kandidaten | 7 | 5 | 677 |

In Klammern steht das 95-%-Intervall. Die Berichte der drei Läufe liegen unter [BioCLIP 2](laeufe/artbestimmung-pflanzen-de-2026-cpu-3/bericht.md), [BioCLIP 2.5](laeufe/artbestimmung-pflanzen-de-2026-bioclip25-cpu-1/bericht.md) und [SigLIP 2](laeufe/artbestimmung-pflanzen-de-2026-siglip-cpu-3/bericht.md).

**BioCLIP 2.5 gegen BioCLIP 2.** Ohne Vorwissen liegt BioCLIP 2.5 um 4,0 Prozentpunkte vorn, die Intervalle überschneiden sich nicht. Auf denselben 1674 Bildern lag nur BioCLIP 2 bei 86 Bildern falsch, nur BioCLIP 2.5 bei 20, beide bei 47. Der exakte gepaarte Test nach McNemar ergibt p < 0,001. Die neuere Fassung ist zudem schon vor der Kalibrierung gut kalibriert (ECE 0,021 statt 0,075) und ihre Mengen sind bei gleicher Abdeckung etwas kleiner. Mit Vorwissen aus Fundmeldungen am Fundort schrumpft der Abstand auf 0,7 Prozentpunkte und liegt innerhalb der Intervalle. Das Vorwissen gleicht einen Teil der Schwächen von BioCLIP 2 aus, vor allem bei Arten derselben Gattung mit verschiedener Verbreitung. Die verbleibenden Fehler von BioCLIP 2.5 sind fast alle Verwechslungen innerhalb einer Gattung, etwa *Galium album* gegen *Galium mollugo* (5 Fotos), *Quercus robur* gegen *Quercus petraea* und *Betula pendula* gegen *Betula pubescens* (je 2).

**SigLIP 2 als Vergleichsgröße.** Das allgemeine Modell kennt die meisten wissenschaftlichen Namen nicht und trifft ohne Vorwissen nur bei 15,9 Prozent der Fotos die Art. Das zeigt, wie viel das Training auf dem Lebensbaum ausmacht. Die Vorhersagemengen von SigLIP 2 decken nur 59,6 Prozent ab, weil der Worker je Foto nur die 20 besten Kandidaten liefert und die richtige Art bei 677 Bildern nicht darunter war. Die Mengen können die zugesagte Abdeckung dann nicht erreichen und umfassen alle 20 Kandidaten. Für Arten ist SigLIP 2 ungeeignet, es bleibt das Modell der Bildzuordnung.

## Zeitliche Trennung von den Trainingsdaten

Die Fotos von Satz 1 wurden 2026 beobachtet. Für BioCLIP 2 liegt das sicher nach dem Training (`docs/validierung/pruefsaetze/pflanzen-de-2026.md`). Für BioCLIP 2.5 nennt die Modellkarte die Trainingsdaten (eine erweiterte Fassung von TreeOfLife-200M mit Daten aus GBIF, BIOSCAN-5M, EOL und FathomNet), aber keinen Stichtag. Die gesperrte Gewichtsdatei mit der Prüfsumme `ac2e37c2…` liegt laut Versionsgeschichte des Modells seit dem 10.02.2026 unverändert vor, spätere Änderungen betreffen nur die Modellkarte. Das Training kann daher keine Beobachtung nach dem 10.02.2026 enthalten.

Der Abgleich über die Kennungen der Beobachtungen und Fotos mit dem Katalog von TreeOfLife-200M fand für keines der beiden Modelle ein Foto des Prüfsatzes in den Trainingsdaten. Der Katalog beruht auf einem Abzug von GBIF vom 01.05.2024. Verfahren und Grenzen stehen in [datenueberschneidung.md](datenueberschneidung.md).

1620 der 1674 Bilder des Prüfteils wurden am 10.02.2026 oder später beobachtet. Auf diesen Bildern ergibt sich Top-1 0,959 für BioCLIP 2.5 und 0,919 für BioCLIP 2, also derselbe Abstand wie auf dem ganzen Prüfteil. Für die übrigen 54 Bilder aus den ersten sechs Wochen des Jahres lässt sich nicht ausschließen, dass sie im Training vorkamen. Beide Modelle erreichen darauf 0,981. Der Vorsprung von BioCLIP 2.5 beruht damit nicht auf Fotos, die das Modell schon kannte. Unberührt davon bleibt die Grenze aus dem Datenblatt. Dieselben Personen und Pflanzen können früher schon fotografiert worden sein, und Stil und Motivwahl gleichen den Trainingsdaten.

## Speicher und Laufzeit

Die Zeiten stammen aus einer eigenen Messung auf ruhigem Rechner mit 4 Threads, 30 Bildern und der ganzen Kandidatenliste ([Bericht](laeufe/artbestimmung-speicher-cpu-2/bericht.md), E-275). Die Zeiten in den Berichten der Läufe entstanden unter wechselnder Last und eignen sich nicht für den Vergleich.

| Kennzahl | BioCLIP 2 | BioCLIP 2.5 | SigLIP 2 Base |
|---|---|---|---|
| Median je Bild | 420 ms | 1174 ms | 112 ms |
| 90. Perzentil je Bild | 468 ms | 1368 ms | 138 ms |
| Fotos je Stunde, aus dem Median gerechnet | rund 8.600 | rund 3.100 | rund 32.000 |
| Textmerkmale der ganzen Liste mit einem Text je Name | 158 s | 573 s | 141 s |
| Laden | 8,5 s | 12,3 s | 7,5 s |
| höchster Arbeitsspeicher des Prozesses | 3,7 GB | 7,9 GB | 2,1 GB |

BioCLIP 2.5 rechnet auf der CPU knapp dreimal so lange je Bild wie BioCLIP 2 und belegt gut doppelt so viel Arbeitsspeicher. Die Messung rechnete einen Text je Name, der Worker rechnet im Betrieb zwei Texte je Taxon. Bei BioCLIP 2 brauchte der erste Auftrag auf diesem Weg 295,5 s statt 158 s (`docs/validierung/probelauf-modelle.md`). Für BioCLIP 2.5 ist beim ersten Auftrag mit einer neuen Kandidatenliste deshalb mit rund 18 Minuten zu rechnen, geschätzt und nicht gemessen. Auf einem Rechner mit 16 GB, auf dem auch Datenbank, Anwendung und Sprachmodell laufen, bleibt dafür wenig Luft. Fotos je Stunde sind aus dem Median eines einzelnen Workers gerechnet, ohne Laden der Bilder und ohne Warteschlange.

## Grenzen

- **Eine Liste, eine Artengruppe.** Verglichen ist nur die Liste der Gefäßpflanzen Deutschlands auf Fotos von iNaturalist, meist Nahaufnahmen einer einzelnen Pflanze. Für Draufsichten aus Erhebungen und für die Listen der Bestäuber, Großpilze und Moose ist keines der Modelle gemessen.
- **Ein Startwert.** Für BioCLIP 2 und SigLIP 2 liegen je drei Läufe vor, für BioCLIP 2.5 einer. Alle nutzen denselben Startwert und damit dieselbe Aufteilung in Kalibrier- und Prüfteil. Die Intervalle beschreiben die Streuung über die Bilder. Eine Wiederholung mit anderem Startwert ist nicht gerechnet. Die Läufe `cpu-2` und `siglip-cpu-2` ergaben dieselben Werte ohne Vorwissen, zählten im Vorwissen aber noch das Jahr der Beobachtung selbst und lagen mit Vorwissen um 0,1 und 0,8 Prozentpunkte höher.
- **Gitter des Gewichts.** Das Gewicht des Vorwissens wird aus 0, 0,25, 0,5, 0,75 und 1,0 gewählt. Nachgerechnet bis 3,0 bleibt das beste Gewicht für beide BioCLIP-Modelle im Gitter. Für SigLIP 2 läge es bei 1,25, mit Top-1 0,433 statt 0,427 innerhalb des Intervalls (E-282). Die Nachrechnung ist nicht als Lauf abgelegt.
- **Keine GPU.** Zeiten auf der GPU, auch mit halber Genauigkeit, liefert erst das Messpaket in `deploy/messpaket/README.md`.

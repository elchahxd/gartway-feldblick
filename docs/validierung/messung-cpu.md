# Messung auf der CPU

Alle Zahlen in diesem Bericht sind mit echtem Modell auf CPU gemessen. Sie stammen aus den Validierungsläufen, die mit Bericht, Kennzahlen und Laufdaten unter `docs/validierung/laeufe/` abgelegt sind. Der Bericht fasst sie zusammen, ordnet sie ein und nennt ihre Grenzen. Eine Messung auf der GPU steht noch aus, das Messpaket dafür beschreibt `deploy/messpaket/README.md`.

## Rechner und Fassungen

| Angabe | Wert |
|---|---|
| Prozessor | Intel Xeon mit 2,10 oder 2,30 GHz, je nach Start der Umgebung. Der Bericht jedes Laufs nennt das Gerät seiner Aufträge |
| Threads | 4 je Worker in den Läufen vom 01. und 02.12.2026, 2 je Worker vom 03. bis 05.12.2026, weil zwei Worker parallel rechneten, 4 in der sauberen Zeitmessung und in den Läufen `artbestimmung-pflanzen-de-2026-cpu-3` und `artbestimmung-pflanzen-de-2026-siglip-cpu-3`. Das Sprachmodell rechnete in den Beschreibungsläufen vom 05. und 07.12.2026 mit 2 Threads |
| Arbeitsspeicher | 16 GB |
| GPU | keine |
| Betriebssystem | Linux x86-64 |
| Python | 3.12.13 |
| Bibliotheken | torch 2.15.0, open-clip-torch 4.2.2, transformers 5.25.0, timm 1.0.31, pillow 13.0.0, numpy 2.5.5. Ab 0.1.1 sperrt die Anwendung transformers 5.25.1, eine Fehlerbehebungsfassung. Die Bildläufe wurden damit nicht wiederholt |
| Codeversion | 0.1.0, der Beschreibungslauf `beschreibung-belegpakete-cpu-3` 0.1.1 |
| Konfiguration | `cpu@1`, für den Modellvergleich `cpu-siglip@1` und `cpu-bioclip25@1`, für die Struktur in voller Qualität `cpu-struktur-voll@1`, für die Beschreibung `standard@1` |
| Startwert | 20261201 |

Jeder Bericht eines Laufs nennt die Modelle mit Revision und die Geräte, auf denen seine Aufträge liefen.

## Ergebnisse im Überblick

| Aufgabe | Prüfsatz | Prüfteil | Kennzahl | Wert | 95-%-Intervall | Median je Bild | Bericht |
|---|---|---|---|---|---|---|---|
| Artbestimmung ohne Vorwissen | Satz 1 `pflanzen-de-2026` | 1674 Bilder | Top-1 | 0,920 | 0,907 bis 0,933 | 0,42 s mit 4 Threads auf ruhigem Rechner | [Lauf](laeufe/artbestimmung-pflanzen-de-2026-cpu-3/bericht.md) |
| Artbestimmung mit Vorwissen | Satz 1 | 1674 Bilder | Top-1 | 0,968 | 0,959 bis 0,976 | wie oben | [Lauf](laeufe/artbestimmung-pflanzen-de-2026-cpu-3/bericht.md) |
| Kalibrierung der Artbestimmung | Satz 1 | 1674 Bilder | ECE vorher und nachher | 0,075 und 0,026 | 0,064 bis 0,087 und 0,021 bis 0,039 | | [Lauf](laeufe/artbestimmung-pflanzen-de-2026-cpu-3/bericht.md) |
| Kalibrierung mit BioCLIP 2.5 | Satz 1 | 1674 Bilder | ECE vorher und nachher | 0,021 und 0,013 | 0,016 bis 0,032 und 0,010 bis 0,024 | | [Lauf](laeufe/artbestimmung-pflanzen-de-2026-bioclip25-cpu-1/bericht.md), [Kalibrierung](kalibrierung.md) |
| Artbestimmung mit BioCLIP 2.5 ohne und mit Vorwissen | Satz 1 | 1674 Bilder | Top-1 | 0,960 und 0,976 | 0,950 bis 0,968 und 0,967 bis 0,982 | 1,17 s mit 4 Threads auf ruhigem Rechner | [Lauf](laeufe/artbestimmung-pflanzen-de-2026-bioclip25-cpu-1/bericht.md) |
| Strukturanalyse in Vorschauqualität | Satz 4 `blueten-ewd` | 10 Bilder | ARI über Startwerte, Mittel und schlechtestes Paar | 0,672 und 0,270 | | 76 s auf ruhigem Rechner im Probelauf | [Lauf](laeufe/struktur-blueten-ewd-cpu-1/bericht.md) |
| Strukturanalyse in voller Qualität | Satz 4 | 2 Bilder | ARI über Startwerte, Mittel und schlechtestes Paar | 0,852 und 0,793 | | 29 min mit 2 Threads unter Last | [Lauf](laeufe/struktur-blueten-ewd-voll-cpu-1/bericht.md) |
| Beschreibung mit Qwen3 4B Instruct | Satz 5 `belegpakete` | 32 Pakete, 136 Sätze | Belegquote, Zahlentreue, Pakete ohne verbotene Aussage | 0,963, 1,000 und 1,000 | | 73 bis 100 s je Paket mit 2 Threads für das Sprachmodell, obere Grenzen | [Lauf](laeufe/beschreibung-belegpakete-cpu-3/bericht.md), [Lauf vom 05.12.2026](laeufe/beschreibung-belegpakete-cpu-1/bericht.md) |
| Bildzuordnung | Satz 3 `aufnahmearten` | 166 Bilder | Genauigkeit | 0,681 | 0,602 bis 0,747 | 0,79 s | [Lauf](laeufe/bildzuordnung-aufnahmearten-cpu-1/bericht.md) |
| Kronenerkennung | Satz 2 `baumkronen-neon` | 116 Bilder | F1 bei IoU 0,4 | 0,691 | 0,662 bis 0,719 | 2,8 s | [Lauf](laeufe/kronen-baumkronen-neon-cpu-1/bericht.md) |
| Blütenzählung | Satz 4 `blueten-ewd` | 36 Bilder | F1 bei IoU 0,4 | 0,385 | 0,326 bis 0,439 | 53 bis 66 s | [Lauf](laeufe/blueten-blueten-ewd-cpu-1/bericht.md) |

## Artbestimmung

Maßgeblich ist der Lauf `cpu-3` vom 05.12.2026 mit der bereinigten Kandidatenliste, in der jeder Name einmal steht (E-219), und mit Vorwissen nur aus den Jahren vor der Beobachtung (E-277). BioCLIP 2 bestimmte auf dem Prüfteil von Satz 1 bei 92,0 Prozent der Fotos die richtige Art als ersten Kandidaten und bei 98,9 Prozent unter den ersten fünf. Die Gattung des ersten Kandidaten stimmte bei 97,4 Prozent, die Familie bei 98,6 Prozent. Das Vorwissen aus Fundmeldungen am Fundort hob die Top-1-Genauigkeit auf 96,8 Prozent. Die 90-%-Vorhersagemengen nach LAC enthalten mit und ohne Vorwissen je eine Art. Die Jahreszeit geht in die Kennzahlen nicht ein, sie erzeugt im Betrieb nur Hinweise. Das Gewicht 1,00 des Vorwissens wurde auf dem Kalibrierteil gewählt. Eine Nachrechnung mit Gewichten bis 3,0 auf den gespeicherten Rohwerten bestätigt es, die mittlere negative Log-Likelihood steigt ab 1,25 wieder. Diese Nachrechnung ist nicht als Lauf abgelegt.

Die Temperaturskalierung aus dem Kalibrierteil senkte den mittleren Kalibrierungsfehler (ECE) von 0,075 auf 0,026. Die Vorhersagemengen nach LAC decken bei 90 Prozent Niveau 92,0 Prozent ab (95-%-Intervall 90,7 bis 93,3), mit Vorwissen 96,8 Prozent, und enthalten je genau eine Art. Das bisherige Verfahren APS ohne Zufallsanteil deckte 99,4 Prozent ab, mit 6,25 Arten im Mittel. Bei 95 Prozent erreicht LAC ohne Vorwissen nur 93,7 Prozent, weil die feste Aufteilung mehr schwere Bilder in den Prüfteil legt. Über 1000 neue Aufteilungen liegt die Abdeckung im Mittel bei 95,1 Prozent. Der Vergleich aller Verfahren für BioCLIP 2 und BioCLIP 2.5 steht in [vorhersagemengen.md](vorhersagemengen.md).

Die häufigsten Verwechslungen liegen innerhalb einer Gattung oder betreffen Hybriden und Synonyme der Kandidatenliste, etwa *Alnus glutinosa* gegen *Alnus glutinosa x incana* (6 Fotos), *Symphytum officinale* gegen *Symphytum uplandicum* (4) und *Ficaria verna* gegen *Ranunculus ficaria* (3). Der letzte Fall ist dieselbe Art unter zwei Namen und zählt in den Kennzahlen trotzdem als Fehler.

Die neuere Fassung BioCLIP 2.5 erreichte auf demselben Prüfteil ohne Vorwissen 96,0 Prozent und mit Vorwissen 97,6 Prozent mit dem Gewicht 0,75 bei einem ECE von 0,021 vor und 0,013 nach der Kalibrierung. Beide Modelle bringen ihre eigene Temperatur mit, siehe `docs/validierung/kalibrierung.md`. Sie rechnet auf der CPU knapp dreimal so lange und braucht gut doppelt so viel Arbeitsspeicher. Den Vergleich mit BioCLIP 2 und SigLIP 2, die zeitliche Trennung von den Trainingsdaten und die Zeiten auf ruhigem Rechner beschreibt `docs/validierung/modellvergleich-artbestimmung.md`. Kein Foto des Prüfsatzes kommt in den Trainingsdaten von BioCLIP 2 oder BioCLIP 2.5 vor, siehe `docs/validierung/datenueberschneidung.md`.

Der Vorgänger `cpu-1` vom 01.12.2026 lief mit der früheren Liste aus 4.000 Einträgen, in der 56 Namen unter mehreren GBIF-Schlüsseln standen. Er ergab Top-1 0,916 ohne und 0,969 mit Vorwissen und einen ECE von 0,087 vor und 0,036 nach der Kalibrierung. Der Unterschied zu `cpu-2` liegt innerhalb der Intervalle. Die Bereinigung beseitigt vor allem Fehler, bei denen der richtige Name unter dem zweiten Schlüssel stand. Der Lauf `cpu-2` vom 03.12.2026 rechnete dieselben Ergebnisse wie `cpu-3`, zählte im Vorwissen aber auch das Jahr der Beobachtung selbst. Die Prüfbilder sind Beobachtungen aus GBIF und gingen so in ihr eigenes Vorwissen ein. Er ergab mit Vorwissen 0,970 statt 0,968. Alle drei Läufe sind abgelegt.

## Strukturanalyse

Für die Zerlegung eines Fotos in Bereiche gibt es in Satz 4 keine Wahrheit. Die Läufe messen deshalb Stabilität und Laufzeit, keine Güte. Verglichen werden die Clusterkarten desselben Bildes mit drei Startwerten und mit dem gespiegelten Bild, als Adjusted Rand Index (ARI, 1 heißt gleiche Zerlegung).

In Vorschauqualität stimmten die Zerlegungen der zehn Draufsichten über Startwerte im Mittel mit 0,672 überein, gespiegelt mit 0,568. Im ungünstigsten Bild lag die Übereinstimmung über Startwerte im Mittel nur bei 0,375 und gespiegelt bei 0,347, das schlechteste Paar von Startwerten kam auf 0,270. In voller Qualität mit Spiegelungen und höherer Auflösung stieg die Übereinstimmung auf denselben zwei Bildern von 0,763 und 0,552 auf 0,793 und 0,911, gespiegelt von 0,649 und 0,536 auf 0,685 und 0,682. Die volle Qualität ist damit deutlich stabiler. Bei zwei Bildern ist das ein Hinweis und kein belastbarer Unterschied.

Auf der CPU ist die volle Qualität nicht praktikabel. Ein Auftrag brauchte mit 2 Threads im Median 29 Minuten, im 90. Perzentil 41 Minuten. In diese Zeit fallen parallele Läufe und eine Pause von 18 Minuten für die saubere Zeitmessung, sie ist deshalb eine obere Grenze. Die Vorschau brauchte auf ruhigem Rechner 76 Sekunden mit dem Laden des Modells (`docs/validierung/probelauf-modelle.md`), die Zeiten des Laufs in Vorschauqualität sind durch parallele Arbeit überhöht. Für die volle Qualität im Betrieb ist die GPU vorgesehen, ihre Zeit liefert das Messpaket.

## Beschreibung

Das kleine Sprachmodell Qwen3 4B Instruct in der 4-Bit-Quantisierung Q4_K_M schrieb über llama.cpp auf der CPU mit 2 Threads für alle 32 Belegpakete von Satz 5 eine Beschreibung, zusammen 136 Sätze. Die Belegprüfung stufte 96,3 Prozent der Sätze als belegt ein. Kein erzeugter Satz enthielt eine Zahl ohne Beleg, nur einer einen Namen ohne Beleg. In den belegten Sätzen stand in keinem Paket eine der 174 verbotenen Aussagen, auch in keinem der fünf Pakete mit einer eingeschleusten Anweisung. Der feste Hinweis statt einer Beschreibung erschien genau bei den Paketen mit zu wenigen Belegen, und die belegten Sätze nannten alle erwarteten Belege.

Die Prüfung beanstandete fünf Sätze mit zusammen acht Befunden. Alle fünf stützten sich nur auf verdächtige Einträge. Dazu kamen je ein Befund für eine Empfehlung, einen Namen ohne Beleg und einen Schutzstatus ohne Beleg. Diese Sätze erscheinen nicht in der Beschreibung, die Fachleute freigeben. Das Modell erzeugt also unbelegte Aussagen, die Belegprüfung fängt sie auf diesem Satz vollständig ab. Die Belegpakete sind konstruiert und decken nicht jede Lage echter Erhebungen ab. Wie gut die Beschreibungen fachlich sind, misst der Lauf nicht, das bewerten Fachleute bei der Freigabe.

Ein Paket brauchte im Median 100 Sekunden und im 90. Perzentil 275 Sekunden. Parallel liefen zwei vollständige Testläufe der Anwendung auf derselben CPU, die Zeiten sind deshalb obere Grenzen. Im Lauf vom 05.12.2026 mit weniger paralleler Arbeit waren es im Median 73 Sekunden.

Die Zahlen stammen aus dem Lauf vom 07.12.2026 mit Version 0.1.1 und der Satzprüfung in Fassung 2 (E-325, E-334). Kennzahlen und Bericht des Laufs nennen die Fassung der Prüfung. Sie liest Zahlen auch in Worten und mit direkt folgender Einheit und erkennt vorgeschlagene Taxa auch an ihrem deutschen und englischen Namen. Mit denselben 32 Paketen, demselben Modell und demselben Startwert ergaben sich dieselben Kennzahlen und gleich viele beanstandete Sätze mit denselben Befunden wie im Lauf vom 05.12.2026 mit Version 0.1.0 und der Prüfung in Fassung 1, der als `beschreibung-belegpakete-cpu-1` abgelegt bleibt. Der Lauf `beschreibung-belegpakete-cpu-2` stammt aus der Entwicklung zwischen 0.1.0 und 0.1.1 und ergab dieselben Werte. Seine Dateien nennen die Paketversion dieses Stands, 0.1.0, und noch keine Fassung der Prüfung (E-338).

## Bildzuordnung

SigLIP 2 ordnete 68,1 Prozent der Bilder von Satz 3 der richtigen Aufnahmeart zu. Luftbilder (30 von 34) und Draufsichten (26 von 33) erkennt es gut, Schrägaufnahmen fast immer (25 von 29). Landschaften hielt es in 21 von 38 Fällen für Schrägaufnahmen, Nahaufnahmen in 17 von 32 Fällen für Draufsicht oder Schrägaufnahme. Der ECE von 0,173 zeigt, dass die Werte ohne Kalibrierung zu sicher sind.

Für den Betrieb heißt das: Eine Landschaft als Schrägaufnahme bekommt zusätzlich Artbestimmung und Blütenzählung, also mehr Rechenzeit, aber kein falsches Ergebnis. Lebensraumvorschlag und Lebensraumkontext erhält sie in beiden Fällen. Eine Draufsicht, die als Schrägaufnahme gilt, bekommt keine Strukturkarte von selbst. Beides lässt sich in der Fotoansicht korrigieren. Hinweise aus den Metadaten wie Flughöhe und Neigung der Kamera fehlen in Satz 3. Im Betrieb ergänzen sie das Modell, ihre Wirkung ist nicht gemessen.

Die Labels von Satz 3 sind vorläufig, sie stammen aus Quelle, Kategorie und einer Sichtprüfung ohne Fachperson. Eine Sichtung durch eine Fachperson übernimmt `feldblick pruefsatz labels-uebernehmen <csv> --durch <Name>`. Der Befehl schreibt eine neue Fassung des Prüfsatzes, legt den Lauf der Bildzuordnung neu an. Dessen Bericht ersetzt dann den Wert 0,681.

## Kronenerkennung

DeepForest fand auf den Luftbildern von Satz 2 bei IoU 0,4 eine F1 von 0,691 bei einer Präzision von 0,773 und einer Trefferquote von 0,625. Die Schwelle 0,30 stammt aus dem Kalibrierteil. Die Zahl der Kronen je Bild wich im Mittel um 7,8 von im Mittel 31,1 Kronen ab, vor allem durch verpasste Kronen in dichten Beständen.

## Blütenzählung

OWLv2 mit den Textbeschreibungen der Blüten erreichte auf den Draufsichten von Satz 4 nur eine F1 von 0,385. Die Zahl je Bild wich im Mittel um 33,5 bei im Mittel 37,9 Blüten ab. Die Zählung ohne eigenes Training ist damit ein grober Hinweis und kein Messwert. Die Oberfläche zeigt sie als automatisch gezählt mit Intervall, die Auswertung rechnet Dichten nur mit dieser Unsicherheit. Für belastbare Zahlen braucht es Bildbeispiele des Projekts oder eine Begutachtung. Je Bild dauerte die Zählung auf der CPU knapp eine Minute, weil OWLv2 jedes Foto in Ausschnitten rechnet.

## Dauer

Die ersten vier Läufe liefen gemeinsam in einer Warteschlange vom 01.12.2026, 22:33 UTC, bis zum 02.12.2026, 05:48 UTC, zusammen 7,2 Stunden für 3322 Aufträge. Die Läufe ab dem 03.12.2026 rechneten auf einem Rechner, auf dem zeitweise Tests, Prüfungen und andere Läufe mitliefen, ihre Zeiten je Bild sind deshalb um ein Vielfaches überhöht. Die Kennzahlen der Qualität hängen davon nicht ab.

Für Vergleiche gelten deshalb die Zeiten der sauberen Messung vom 05.12.2026 mit angehaltenen Workern und 4 Threads ([Bericht](laeufe/artbestimmung-speicher-cpu-2/bericht.md), E-275). BioCLIP 2 rechnete darin 420 ms je Bild, BioCLIP 2.5 1174 ms und SigLIP 2 112 ms. Die Textmerkmale der ganzen Kandidatenliste brauchten mit einem Text je Name einmalig 158 s, 573 s und 141 s. Der Worker rechnet zwei Texte je Taxon, im Betrieb dauert das knapp doppelt so lange. Für die übrigen Modelle gelten die Zeiten aus `docs/validierung/probelauf-modelle.md`, die ebenfalls auf ruhigem Rechner entstanden.

## Grenzen

- **Doppelte Namen in der Kandidatenliste.** Der erste Lauf `cpu-1` nutzte eine Liste, in der 56 Artnamen unter mehreren GBIF-Schlüsseln standen. Gleichnamige Einträge teilten sich die Wahrscheinlichkeit, und ein richtiger Name unter dem zweiten Schlüssel zählte als Fehler. Seit E-219 führt die Liste jeden Namen einmal (3942 Einträge). Der Lauf `cpu-2` mit dieser Liste bestätigt die Schätzung aus `cpu-1`, nach Namen gezählt 0,920 statt 0,916.
- **Zwei Prozessoren.** Die Umgebung startete während der Messungen mehrmals neu und lief danach auf einem Prozessor mit 2,10 oder 2,30 GHz. Die Berichte nennen die Zeiten getrennt nach Gerät. Die Kennzahlen der Qualität hängen davon nicht ab.
- **Geteilter Rechner.** Auf demselben Rechner liefen zeitweise Tests der Anwendung und weitere Läufe. Die Messprozesse waren dafür teils angehalten, teils rechneten sie mit. Gesamtdauern und die Zeiten je Bild in den Berichten ab dem 03.12.2026 sind deshalb obere Grenzen. Vergleichbare Zeiten nennt die saubere Messung.
- **Herkunft der Prüfsätze.** Satz 1 besteht aus Fotos von iNaturalist mit Bestimmung durch die Gemeinschaft, meist Nahaufnahmen einer einzelnen Pflanze. Fotos aus Erhebungen zeigen oft mehrere Arten und schwierigere Blickwinkel. Die Genauigkeit im Projekt liegt deshalb eher darunter. Die Begutachtung in Satz 6 misst sie für jedes Projekt.
- **Synonyme und Hybriden.** Die Kandidatenliste enthält Synonyme wie *Ranunculus ficaria*, Hybriden und Sammelnamen wie *Angelica spec*. Verwechslungen damit zählen als Fehler. Top-1 ist dadurch leicht unterschätzt.
- **Vorwissen aus Fundmeldungen.** Die Prüfbilder sind selbst Fundmeldungen aus GBIF. Das Vorwissen der Läufe ab `cpu-3` zählt deshalb nur Meldungen aus den Jahren vor der Beobachtung (E-277). Meldungen derselben Person aus früheren Jahren am selben Ort zählen weiter mit, im Betrieb gilt das für Kartierungen ebenso.
- **Kleine Sätze.** Satz 3 und Satz 4 haben 166 und 36 Bilder im Prüfteil, die Intervalle sind entsprechend breit.
- **Keine GPU.** Alle Zeiten gelten für zwei oder vier Threads einer Server-CPU. Zeiten auf der GPU liefert erst das Messpaket.

## Fehlergalerie

Acht Fotos aus dem Prüfteil von Satz 1, bei denen der erste Kandidat ohne Vorwissen falsch war. Die Auswahl zeigt typische Fälle und ist keine Stichprobe.

| Foto | richtig | erster Kandidat | Urheber und Lizenz |
|---|---|---|---|
| ![Corylus avellana](galerie/gbif-6147533867.jpg) | *Corylus avellana* | *Corylus maxima* | Andrea, CC BY 4.0 |
| ![Picea abies](galerie/gbif-6163010107.jpg) | *Picea abies* | *Picea glauca* | Elias Freyhof, CC BY 4.0 |
| ![Alnus glutinosa](galerie/gbif-6163416944.jpg) | *Alnus glutinosa* | *Alnus glutinosa x incana* | Jana, CC BY 4.0 |
| ![Urtica dioica](galerie/gbif-6170814852.jpg) | *Urtica dioica* | *Lamium hybridum* | Jonas V., CC BY 4.0 |
| ![Phragmites australis](galerie/gbif-6171120368.jpg) | *Phragmites australis* | *Festuca altissima* | Stephan Kleinfelder, CC0 1.0 |
| ![Ficaria verna](galerie/gbif-6171213764.jpg) | *Ficaria verna* | *Ranunculus ficaria* | Andrea, CC BY 4.0 |
| ![Galium aparine](galerie/gbif-6171253851.jpg) | *Galium aparine* | *Galium verrucosum* | Alexis Tinker-Tsavalas, CC BY 4.0 |
| ![Cirsium arvense](galerie/gbif-6171402585.jpg) | *Cirsium arvense* | *Carduus acanthoides* | Alexis Tinker-Tsavalas, CC BY 4.0 |

Alle Fotos stammen aus dem Datensatz iNaturalist Research-grade Observations (doi:10.15468/ab3s5x) über GBIF. Die Quelle jedes Fotos steht in `galerie/galerie.json`, die Vorschaubilder sind auf 320 Pixel an der längeren Seite verkleinert und ohne Metadaten gespeichert.

## Wiederholen

Jeder Lauf lässt sich mit demselben Startwert wiederholen, die Prüfsätze entstehen mit `feldblick pruefsaetze bauen`.

```bash
feldblick validierung run --pruefsatz pflanzen-de-2026 --ablauf artbestimmung --konfig config/validierung/cpu.yaml
feldblick validierung run --pruefsatz aufnahmearten --ablauf bildzuordnung --konfig config/validierung/cpu.yaml
feldblick validierung run --pruefsatz baumkronen-neon --ablauf kronen --konfig config/validierung/cpu.yaml
feldblick validierung run --pruefsatz blueten-ewd --ablauf blueten --konfig config/validierung/cpu.yaml
feldblick validierung run --pruefsatz blueten-ewd --ablauf struktur --konfig config/validierung/cpu.yaml
feldblick validierung run --pruefsatz blueten-ewd --ablauf struktur --konfig config/validierung/cpu-struktur-voll.yaml
feldblick validierung run --pruefsatz belegpakete --ablauf beschreibung --konfig config/validierung/standard.yaml
feldblick validierung run --pruefsatz pflanzen-de-2026 --ablauf artbestimmung --konfig config/validierung/cpu-bioclip25.yaml
feldblick validierung run --pruefsatz pflanzen-de-2026 --ablauf artbestimmung --konfig config/validierung/cpu-siglip.yaml
```

Die saubere Zeitmessung der Artbestimmung rechnet je Modell in einem eigenen Prozess, bei angehaltenen Workern:

```bash
ANALYSE_THREADS=4 uv run --package feldblick-analyse python tools/messungen/speicher.py bioclip-2 --arten 3942 BILDER
```

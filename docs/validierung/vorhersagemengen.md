# Vorhersagemengen der Artbestimmung

Stand 06.12.2026. Mit echtem Modell auf CPU gemessen, auf dem Prüfsatz `pflanzen-de-2026` mit 1116 Bildern im Kalibrierteil und 1674 im Prüfteil. Quellen sind die Läufe [cpu-3](laeufe/artbestimmung-pflanzen-de-2026-cpu-3/bericht.md) für BioCLIP 2 und [bioclip25-cpu-1](laeufe/artbestimmung-pflanzen-de-2026-bioclip25-cpu-1/bericht.md) für BioCLIP 2.5, beide mit der Auswertung vom 06.12.2026. Die Entscheidung steht in E-291.

## Befund

Bis zum 05.12.2026, vor der ersten Veröffentlichung, bildete Feldblick die Mengen nach APS ohne Zufallsanteil. Bei einem Niveau von 90 Prozent enthielten sie für BioCLIP 2 die richtige Art in 99,4 Prozent der Fälle, mit 6,25 Arten im Mittel ohne und 3,85 mit Vorwissen. Schon die beste Art allein liegt in 92,0 Prozent der Fälle richtig. Die Mengen waren also viel zu groß.

## Ursache

Geprüft wurden vier mögliche Ursachen.

| Prüfung | Ergebnis |
|---|---|
| APS ohne Zufallsanteil | Ursache. Der Wert eines Bildes ist die Summe der Wahrscheinlichkeiten bis einschließlich der richtigen Art. Bei einem sicheren Modell liegt er fast immer nahe 1, die Schwelle bei 90 Prozent lag bei 0,9999. Eine Art kommt dann in die Menge, solange die Summe davor unter 0,9999 bleibt, also bis weit in die Rangfolge. |
| Quantilformel ⌈(n + 1) · Niveau⌉ | richtig umgesetzt und mit Tests belegt. Für Niveaus wie 0,55 konnte ein Rundungsfehler der Gleitkommazahlen den Rang um eins erhöhen. Das ist behoben, ein Test prüft es. |
| Temperatur und Vorwissen | in Kalibrierung und Prüfung gleich, beide stammen aus dem Kalibrierteil. |
| Verteilung von Kalibrier- und Prüfteil | dieselbe je Art geschichtete Zufallsaufteilung mit 40 Prozent Kalibrierteil. Die Top-1-Genauigkeit liegt im Kalibrierteil bei 0,925 und im Prüfteil bei 0,921 (BioCLIP 2). |

Hinzu kommt eine Regel von Feldblick. Jede Menge enthält mindestens die beste Art. Ist die Top-1-Genauigkeit höher als das Niveau, liegt die Abdeckung deshalb mindestens bei der Top-1-Genauigkeit und über dem Band der Theorie.

## Vergleich der Verfahren bei 90 Prozent

Alle Verfahren nutzen denselben Kalibrierteil. RAPS stimmt seinen Aufschlag auf 325 Bildern des Kalibrierteils ab und bestimmt die Schwelle auf den übrigen 791. Selten heißt, dass die Art weniger Fundmeldungen in der Kandidatenliste hat als der Median der Arten im Prüfteil, das betrifft 784 der 1674 Bilder.

| Modell | Vorwissen | Verfahren | Abdeckung | 95-%-Intervall | mittlere Größe | Median | Einzelmengen | häufige Arten | seltene Arten |
|---|---|---|---|---|---|---|---|---|---|
| BioCLIP 2 | ohne | LAC | 0,920 | 0,907 bis 0,933 | 1,00 | 1 | 1,000 | 0,935 | 0,904 |
| | | APS ohne Zufallsanteil | 0,994 | 0,989 bis 0,997 | 6,25 | 4 | 0,222 | 0,993 | 0,995 |
| | | APS mit Zufallsanteil | 0,959 | 0,948 bis 0,967 | 1,28 | 1 | 0,832 | 0,970 | 0,946 |
| | | RAPS | 0,939 | 0,926 bis 0,949 | 1,07 | 1 | 0,931 | 0,949 | 0,926 |
| BioCLIP 2 | mit | LAC | 0,968 | 0,959 bis 0,976 | 1,00 | 1 | 1,000 | 0,978 | 0,958 |
| | | APS ohne Zufallsanteil | 0,995 | 0,991 bis 0,998 | 3,85 | 3 | 0,239 | 0,996 | 0,995 |
| | | APS mit Zufallsanteil | 0,981 | 0,973 bis 0,986 | 1,05 | 1 | 0,962 | 0,985 | 0,976 |
| | | RAPS | 0,976 | 0,967 bis 0,982 | 1,02 | 1 | 0,979 | 0,983 | 0,967 |
| BioCLIP 2.5 | ohne | LAC | 0,960 | 0,950 bis 0,968 | 1,00 | 1 | 1,000 | 0,975 | 0,943 |
| | | APS ohne Zufallsanteil | 0,996 | 0,991 bis 0,998 | 5,87 | 4 | 0,237 | 0,998 | 0,994 |
| | | APS mit Zufallsanteil | 0,979 | 0,970 bis 0,984 | 1,17 | 1 | 0,931 | 0,987 | 0,969 |
| | | RAPS | 0,965 | 0,955 bis 0,973 | 1,03 | 1 | 0,970 | 0,980 | 0,948 |
| BioCLIP 2.5 | mit | LAC | 0,976 | 0,967 bis 0,982 | 1,00 | 1 | 1,000 | 0,984 | 0,966 |
| | | APS ohne Zufallsanteil | 0,996 | 0,991 bis 0,998 | 3,91 | 3 | 0,252 | 0,998 | 0,994 |
| | | APS mit Zufallsanteil | 0,982 | 0,975 bis 0,987 | 1,04 | 1 | 0,975 | 0,991 | 0,972 |
| | | RAPS | 0,979 | 0,971 bis 0,985 | 1,01 | 1 | 0,990 | 0,988 | 0,969 |

Alle Verfahren halten bei 90 Prozent die Abdeckung, für häufige wie für seltene Arten. LAC hat in allen vier Fällen die kleinste mittlere Menge und wird Standard. Seltene Arten sind etwas schlechter abgedeckt als häufige, bei LAC um 2 bis 3 Prozentpunkte.

Bei 90 Prozent enthält jede Menge nach LAC genau eine Art. Die Schwelle verlangt für BioCLIP 2 eine Wahrscheinlichkeit von mindestens 0,571 und für BioCLIP 2.5 von mindestens 0,931. Zwei Arten können diese Grenze nicht zugleich erreichen, solange sie über 0,5 liegt. Bei 95 Prozent sinkt die Grenze für BioCLIP 2 auf 0,285, dann entstehen auch Mengen mit zwei oder drei Arten, im Mittel 1,06.

## Abdeckung und erwartetes Band

Die Theorie sichert bei austauschbaren Daten eine Abdeckung zwischen dem Niveau und Niveau plus 1 / (n + 1) zu, hier 0,900 bis 0,901. Das gilt für Mengen, die auch leer sein dürfen, und im Mittel über die Aufteilung in Kalibrier- und Prüfteil. Der Bericht jedes Laufs nennt deshalb zwei Werte.

| Modell | Niveau | Abdeckung in Feldblick | Abdeckung bei erlaubten leeren Mengen | Mittel über 1000 neue Aufteilungen | 5- bis 95-%-Bereich |
|---|---|---|---|---|---|
| BioCLIP 2 | 80 % | 0,920 | 0,793 | 0,801 | 0,779 bis 0,821 |
| BioCLIP 2 | 90 % | 0,920 | 0,894 | 0,902 | 0,884 bis 0,919 |
| BioCLIP 2 | 95 % | 0,937 | 0,937 | 0,951 | 0,937 bis 0,964 |
| BioCLIP 2.5 | 80 % | 0,960 | 0,791 | 0,801 | 0,779 bis 0,823 |
| BioCLIP 2.5 | 90 % | 0,960 | 0,887 | 0,901 | 0,884 bis 0,918 |
| BioCLIP 2.5 | 95 % | 0,960 | 0,927 | 0,951 | 0,938 bis 0,963 |

Die neuen Aufteilungen sind wie die echte je Art geschichtet, mit 40 Prozent Kalibrierteil und derselben Temperatur, ohne Vorwissen. Gerechnet sind sie mit `tools/messungen/neuaufteilungen.py` aus den Rohwerten der beiden Läufe in der Datenbank.

Erklärung der Abweichungen.

1. Bei 80 und 90 Prozent liegt die Abdeckung in Feldblick über dem Band. Das folgt aus der Mindestmenge, die Abdeckung entspricht dort der Top-1-Genauigkeit. Mit erlaubten leeren Mengen liegt sie im Mittel über die Aufteilungen bei 0,801 und 0,901 bis 0,902, also im Band oder um weniger als 0,001 darüber.
2. Die feste Aufteilung des Prüfsatzes legt zufällig mehr schwere Bilder in den Prüfteil. Eine Wahrscheinlichkeit der richtigen Art unter 0,5 haben bei BioCLIP 2.5 im Kalibrierteil 3,0 Prozent der Bilder, im Prüfteil 4,8 Prozent, bei BioCLIP 2 sind es 8,7 und 9,1 Prozent. Bei 95 Prozent liegt die Schwelle genau in diesem Bereich. Die Abdeckung mit erlaubten leeren Mengen fällt deshalb auf 0,937 und 0,927. Unter den neuen Aufteilungen sind 5 Prozent für BioCLIP 2 und 0,1 Prozent für BioCLIP 2.5 so ungünstig. Im Mittel über die Aufteilungen ist das Band erreicht.
3. Für BioCLIP 2 ohne Vorwissen bleibt die Abdeckung bei 95 Prozent damit unter dem Niveau. Die Anwendung nutzt standardmäßig 90 Prozent. Wer 95 Prozent einstellt, sollte mit einer Abdeckung um 0,94 rechnen, bis ein größerer Kalibrierteil die Schwelle stabiler macht.

## Umsetzung

- `feldblick.analysis.uncertainty` enthält die vier Verfahren mit Tests an kleinen Beispielen mit bekannter Lösung in `app/tests/test_vorhersagemengen.py`.
- Die Kalibrierung im Modellregister speichert das Verfahren. Fassungen ohne Angabe rechnen weiter mit APS ohne Zufallsanteil, bis eine neue Fassung sie ablöst. Die mitgelieferte Kalibrierung in `config/kalibrierung/artbestimmung.json` nutzt LAC.
- Die Auswertung eines Laufs vergleicht alle vier Verfahren und schreibt den Vergleich in den Bericht.

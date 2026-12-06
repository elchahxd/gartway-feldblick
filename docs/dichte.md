# Dichte und Hochrechnung

`GET /api/v1/surveys/{survey_id}/density` schätzt die mittlere Dichte einer Gruppe (Standard Blüten aus dem Objektsatz `blueten`) je Quadratmeter über die Probeflächen einer Erhebung. Jede Antwort enthält einen Abschnitt mit Annahmen.

## Dichte je Probefläche

Für jede Draufsicht einer Probefläche mit aktueller Zählung gilt dieselbe Fläche wie in der Zählung (`docs/zaehlung.md`). Ist ein Zählrahmen markiert, zählen die Markierungen im Rahmen und die Fläche des Rahmens. Sonst gilt die Fläche der Probefläche. Liegt eine korrigierte Zählung vor, ersetzt sie die automatische. Mehrere Draufsichten einer Probefläche werden gepoolt, die Dichte ist die Summe der Zählungen geteilt durch die Summe der Flächen.

## Schätzung je Erhebung

- **Mehrere Probeflächen.** Mittelwert der Dichten, Standardfehler s / √n und 95-Prozent-Intervall als Perzentilintervall eines Bootstraps über die Probeflächen. Zahl der Wiederholungen (`replicates`, 200 bis 20.000, Standard 2.000) und Startwert (`seed`, Standard 20261201) sind einstellbar und stehen in der Antwort. Gleiche Eingaben ergeben dasselbe Intervall. Unter fünf Probeflächen erscheint der Hinweis `wenige_probeflaechen`.
- **Eine Probefläche.** Exaktes Poisson-Intervall nach Garwood für die auf eine ganze Zahl gerundete Zählung, geteilt durch die Fläche. Es enthält nur die Zufälligkeit der Zählung, keine Unterschiede zwischen Stellen.

## Hochrechnung

Hochgerechnet wird nur, wenn die Erhebung einen zufälligen oder systematischen Stichprobenplan hat und die Gesamtfläche angegeben ist. Die Gesamtzahl ist mittlere Dichte mal Gesamtfläche, das Intervall ebenso. Bei gelegentlichen Fotos ohne Plan gibt es keine Hochrechnung, sondern den Hinweis `keine_hochrechnung_ohne_plan`. Fehlt nur die Gesamtfläche, lautet der Hinweis `gesamtflaeche_fehlt`.

## Korrektur um die Erkennungsleistung

Mit `correct_detection=true` wird die Dichte um die gemessene Präzision P und Trefferquote R korrigiert: Dichte · P / R. Die Leistung stammt aus dem Modellregister (Aufgabe `detection`, Konfiguration `leistung`, Schlüssel `objektsatz/gruppe` mit richtig Positiven, falsch Positiven und falsch Negativen), wie sie der Validierungslauf ablegt. In jeder Bootstrap-Wiederholung werden P und R aus Beta-Verteilungen mit diesen Zählungen gezogen, so geht die Unsicherheit der Leistung in das Intervall ein. Bei nur einer Probefläche wird der Faktor ohne diese Unsicherheit angewandt, mit Hinweis. Die Korrektur ist als Modellannahme gekennzeichnet. Ohne gespeicherte Leistung erscheint der Hinweis `keine_erkennungsleistung`.

## Annahmen

`feldblick.analysis.density.assumptions` erzeugt den Abschnitt für Schnittstelle, Oberfläche, Export und Beschreibung mit denselben Texten auf Deutsch und Englisch:

| Thema | Inhalt |
|---|---|
| `stichprobenplan` | zufällig, systematisches Raster oder ohne Plan und was daraus folgt |
| `erfassungsbereich` | Zählrahmen mit Kantenlänge oder Draufsicht gleich Probefläche |
| `raender` | Mitte im Rahmen, Objekte am Bildrand |
| `erkennung` | Wahrscheinlichkeiten als Trefferwahrscheinlichkeit, kalibriert oder nicht, oder die Korrektur als Modellannahme |
| `unsicherheit` | Bootstrap über n Probeflächen oder Poisson-Intervall |
| `hochrechnung` | nur mit Plan und Gesamtfläche |

## Grenzen

- Der Bootstrap nimmt unabhängige Probeflächen an. Bei räumlich gehäuften Vorkommen und wenigen Probeflächen ist das Intervall eher zu schmal.
- Beim systematischen Raster ist das Intervall aus dem Bootstrap eine Näherung. Eine Schätzung, die die Rasterlage nutzt, ist nicht umgesetzt.
- Verdeckte Objekte fehlen in jeder Zählung. Die Korrektur um die Trefferquote gleicht das nur aus, wenn der Prüfsatz ähnliche Verdeckung zeigt wie die eigenen Fotos.

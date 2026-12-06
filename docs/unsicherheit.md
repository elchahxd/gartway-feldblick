# Unsicherheit der Artbestimmung

Feldblick zeigt zu jedem Artvorschlag, wie sicher er ist. Diese Seite erklärt die drei Angaben, die dafür nebeneinander stehen. Die Oberfläche verlinkt sie unter `/hilfe/unsicherheit`.

## Wahrscheinlichkeit

Das Modell vergleicht das Foto mit Beschreibungen jeder Art der Kandidatenliste und liefert für die 20 ähnlichsten Arten einen Rohwert. Feldblick teilt diese Rohwerte durch eine Temperatur und bildet daraus Wahrscheinlichkeiten, die sich über die 20 Kandidaten zu eins summieren. Arten außerhalb dieser 20 erhalten keine Wahrscheinlichkeit.

Die Temperatur stammt aus der Kalibrierung. Sie wird auf dem Kalibrierteil eines Prüfsatzes so gewählt, dass die Wahrscheinlichkeiten im Mittel zu den beobachteten Trefferquoten passen (Temperature Scaling). Die Reihenfolge der Kandidaten ändert sich dadurch nicht. Jedes Modell hat seine eigene Temperatur, BioCLIP 2 auf der CPU eine andere als BioCLIP 2.5 auf der GPU. Die Kalibrierung beider Modelle liefert Feldblick mit (`docs/validierung/kalibrierung.md`). Solange für ein Modell keine Kalibrierung vorliegt, gilt die Temperatur 1, und der Vorschlag trägt den Hinweis „nicht kalibriert“.

## Vorhersagemenge

Die Vorhersagemenge ist die Liste der Arten, die nach der Kalibrierung zusammen mit dem eingestellten Niveau (Standard 90 Prozent) die richtige Art enthalten. Der Satz dazu lautet „Mit 90 Prozent Abdeckung liegt die Art in dieser Menge“. Ein zweiter Satz sagt, dass die Abdeckung ein Anteil über viele Fotos ist und für ein einzelnes Foto keine Gewissheit bedeutet.

Das Verfahren heißt Split Conformal Prediction mit dem Konformitätswert LAC (Least Ambiguous set-valued Classifier, Sadinle, Lei und Wasserman 2019). Für jedes Foto des Kalibrierteils wird eins minus die Wahrscheinlichkeit der richtigen Art bestimmt. Die Schwelle ist der ⌈(n + 1) · 0,9⌉-kleinste dieser Werte bei n Fotos. Ein neues Foto erhält alle Kandidaten, deren Wahrscheinlichkeit mindestens eins minus die Schwelle erreicht, und immer den besten. Bei 90 Prozent sind das für BioCLIP 2 alle Kandidaten ab 57 Prozent, für BioCLIP 2.5 ab 93 Prozent.

Bis zum 05.12.2026, vor der ersten Veröffentlichung, nutzte Feldblick Adaptive Prediction Sets ohne Zufallsanteil (APS, Romano, Sesia und Candès 2020). Die Mengen waren damit viel größer als nötig, bei 90 Prozent im Mittel 6,25 Arten bei einer Abdeckung von 99,4 Prozent. Der Vergleich von LAC, APS mit und ohne Zufallsanteil und RAPS steht in `docs/validierung/vorhersagemengen.md`, die Entscheidung in E-291. Kalibrierungen aus älteren Läufen rechnen weiter mit APS, bis eine neue Fassung sie ablöst. Weil Feldblick immer den besten Kandidaten zeigt, liegt die Abdeckung bei einem Modell, das öfter richtig liegt als das Niveau verlangt, über dem Niveau.

Die Zusage gilt im Mittel über viele Fotos, die dem Kalibrierteil ähneln, nicht für jedes einzelne Foto. Eine große Menge zeigt, dass das Foto für das Modell schwer ist. Liegt die richtige Art nicht unter den 20 Kandidaten, kann sie auch in keiner Menge liegen. Fotos aus anderen Regionen, Jahreszeiten oder Artengruppen als im Prüfsatz können die Abdeckung verringern.

Ohne Kalibrierung enthält die Menge die wahrscheinlichsten Kandidaten, bis ihre Modellwerte zusammen mindestens 90 Prozent erreichen, also immer mindestens den besten. Eine Abdeckung ist dann nicht zugesichert, und die Oberfläche sagt das. Die Administration übernimmt eine Kalibrierung im Bericht eines Validierungslaufs der Artbestimmung oder mit `feldblick validierung aktivieren`.

## Rangstufe

Ist die beste Art unsicher (unter der Schwelle `min_probability`, Standard 60 Prozent), die Summe der Wahrscheinlichkeiten innerhalb einer Gattung aber hoch (ab `rank_probability`, Standard 90 Prozent), weist Feldblick zusätzlich die Gattung als gesicherten Vorschlag aus. Gelingt das für keine Gattung, wird die Familie geprüft.

## Prüfliste

Ein Vorschlag kommt auf die Prüfliste der Fachleute, wenn mindestens einer dieser Gründe zutrifft:

| Grund | Bedeutung |
|---|---|
| `menge_gross` | Die Vorhersagemenge enthält mehr als `max_set_size` Arten (Standard 3). |
| `wahrscheinlichkeit_gering` | Die beste Art liegt unter `min_probability`. |
| `hinweis_vorwissen` | Standort oder Jahreszeit sprechen gegen den Vorschlag. |
| `schutzhinweis` | Eine Art der Menge ist als sensibel oder gefährdet markiert. |
| `stichprobe` | Zufällige, aber wiederholbare Stichprobe (Standard 5 Prozent) zur Kontrolle sicherer Vorschläge. |

Die Schwellen stehen in den Einstellungen der Instanz. Alle Vorschläge sind als automatisch gekennzeichnet, bis Fachleute sie bestätigen.

Mit LAC enthält die Menge bei 90 Prozent meist genau eine Art, `menge_gross` trifft dann fast nur noch bei höherem Niveau zu. Unsichere Bestimmungen kommen vor allem über `wahrscheinlichkeit_gering` auf die Prüfliste. Wer mehr Fälle prüfen will, hebt `min_probability` oder `random_sample_rate` an. Die Schwelle der Menge selbst liegt für BioCLIP 2 bei 0,571 und für BioCLIP 2.5 bei 0,931 (`docs/validierung/vorhersagemengen.md`). Für BioCLIP 2.5 ist eine `min_probability` nahe dieser Schwelle deshalb ein sinnvoller Ausgangspunkt.

## Andere Artengruppen

Kalibrierung und Prüfsatz liegen nur für die Gefäßpflanzen vor. Eine Kalibrierung gilt deshalb nur für die Artengruppe, an deren Prüfsatz sie bestimmt wurde. Bestimmungen gegen die Listen der Bestäuber, Großpilze und Moose (`docs/artengruppen.md`) rechnen mit der Temperatur 1, tragen den Hinweis „nicht kalibriert“ und bilden die Vorhersagemenge ohne Zusage der Abdeckung, auch wenn für die Gefäßpflanzen eine Kalibrierung aktiv ist. Die Ansicht nennt die Liste und sagt, dass die Gruppe nicht gemessen ist (`docs/validierung/artengruppen.md`). Das Vorwissen zählt für diese Listen die Fundmeldungen ihrer Wurzeltaxa und rechnet mit dem voreingestellten Gewicht.

## Vorwissen

Mit Fundort verrechnet die Anwendung die Bildwahrscheinlichkeit mit der Häufigkeit der Arten in GBIF-Beobachtungen um den Fundort, als gewichtete Summe der Logarithmen. Die Ansicht zeigt das Ergebnis mit und ohne Vorwissen. Solange Gewicht und Schwelle nicht am Kalibrierteil bestimmt sind, gilt die Menge mit Vorwissen als nicht kalibriert, auch wenn die Bildwahrscheinlichkeiten kalibriert sind. Das Vorwissen spiegelt, wo Menschen beobachten und melden. Seltene oder übersehene Arten erhalten dadurch weniger Gewicht. Ein Hinweis wie „Kein Nachweis im Umkreis von 50 km“ ist deshalb ein Anlass zur Prüfung und kein Ausschluss. Verdrängt das Vorwissen den ersten Kandidaten des Bildes, nennt die Ansicht beide Ergebnisse, und das Foto geht in die Begutachtung.


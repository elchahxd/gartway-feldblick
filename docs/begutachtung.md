# Begutachtung durch Fachleute

Fachleute prüfen automatische Ergebnisse, bestätigen oder korrigieren sie. Jede Begutachtung steht mit Vorher, Nachher, Kommentar, Person und Stand des Modells in `review` und im Audit. Abgeschlossene Begutachtungen wachsen in den Begutachtungs-Prüfsatz des Projekts.

## Prüfliste

`GET /api/v1/projects/{id}/review/species` listet offene Artbestimmungen, wichtigste zuerst. In der Liste steht eine Bestimmung, wenn sie vorgeschlagen ist und entweder Prüfgründe hat oder zur Zufallsstichprobe gehört.

| Grund | Herkunft |
|---|---|
| `menge_gross` | Vorhersagemenge größer als `review.max_set_size` |
| `wahrscheinlichkeit_gering` | höchste Wahrscheinlichkeit unter `review.min_probability` |
| `hinweis_vorwissen` | Hinweise aus Standort und Jahreszeit |
| `schutzhinweis` | ein Taxon der Menge ist sensibel oder laut IUCN gefährdet |
| `stichprobe` | Zufallsstichprobe sicherer Ergebnisse |

Die Priorität ist eins minus die höchste Wahrscheinlichkeit, zuzüglich 0,05 je weiterem Taxon der Menge, 0,5 bei einem Schutzhinweis und einem Aufschlag je Hinweis des Vorwissens, höchstens 2. Bestimmungen der Stichprobe erhalten mindestens 0,2, damit sie nicht hinter unsicheren Ergebnissen verschwinden.

Die Stichprobe zieht jede Bestimmung mit der Wahrscheinlichkeit `review.random_sample_rate` (Standard 5 Prozent). Gezogen wird über eine Prüfsumme der Auftragskennung, damit die Auswahl wiederholbar und unabhängig vom Ergebnis ist.

Mit `reason` filtert die Liste nach Gruppen von Gründen (`unsicher` für große Menge oder geringen Wert des ersten Kandidaten, `hinweis`, `schutzhinweis`, `stichprobe`), mit `taxon` nach dem wissenschaftlichen oder deutschen Namen des Vorschlags. Jeder Eintrag nennt Dateiname und Aufnahmeart des Fotos.

## Aktionen

| Ziel | Aktion | Route |
|---|---|---|
| Art | bestätigen, aus der Vorhersagemenge wählen, anderes Taxon, Rangstufe Gattung oder Familie, verwerfen | `POST /api/v1/species/{id}/review` |
| Art | anderes Taxon suchen, lokal und mit GBIF-Namensabgleich | `GET /api/v1/taxa?q=…&gbif=true` |
| Markierung | ergänzen, verschieben, bestätigen, verwerfen, zurücksetzen | `POST /api/v1/photos/{id}/detections`, `PATCH /api/v1/detections/{id}` |
| Cluster | benennen, Benennung entfernen | `PUT /api/v1/structure/{id}/clusters/{index}` |
| Aufnahmeart | korrigieren | `PUT /api/v1/photos/{id}/capture-kind` |

Jede Aktion nimmt einen Kommentar an. Bestätigt eine Begutachtung ein Taxon, für das es noch keine Biodiversitätsinformationen gibt, stößt sie die Aufgabe `taxon_info` an. Der Verlauf eines Fotos steht unter `GET /api/v1/photos/{id}/reviews`. Begutachtungen sind auch in abgeschlossenen Erhebungen möglich.

## Vier-Augen-Prüfung

Mit `review.four_eyes` wirkt eine Artbegutachtung erst, wenn eine zweite Person zustimmt (`POST /api/v1/reviews/{id}/second`). Bis dahin bleibt die Bestimmung vorgeschlagen, steht nicht mehr in der Prüfliste, sondern unter den offenen Zweitprüfungen, und nimmt keine weitere Begutachtung an. Dieselbe Person kann nicht zweitprüfen (`vier_augen`). Lehnt die zweite Person ab, bleibt die Bestimmung unverändert und kehrt in die Prüfliste zurück. Beides steht mit Kommentar in der Begutachtung. In den Begutachtungs-Prüfsatz kommt nur eine bestätigte Entscheidung, eine abgelehnte nicht.

Die Regel gilt für Artbestimmungen, weil sie in Export, Beschreibung und Kennzahlen als bestätigt erscheinen. Markierungen, Cluster und Aufnahmeart wirken sofort (E-100).

## Oberfläche

Die Prüfliste unter `/begutachtung` zeigt die offenen Fälle eines Projekts mit Vorschau, Vorschlag, Wahrscheinlichkeit, Größe der Menge, Gründen und Priorität. Darüber stehen die Filter nach Projekt, Grund und Taxon, die Zahl offener Fälle, die Zahl der in dieser Sitzung begutachteten Fälle, die Kennzahl der Stichprobe und der Stand der Vier-Augen-Prüfung. Offene Zweitprüfungen stehen über der Liste. Eigene Entscheidungen tragen dort den Hinweis, dass eine zweite Person zustimmen muss.

Die Arbeitsansicht zeigt links das Foto mit allen Markierungen, auch denen unter der Anzeigeschwelle, und rechts vier Reiter.

| Reiter | Inhalt |
| --- | --- |
| Art | Kandidaten als Auswahl mit Wahrscheinlichkeit und Menge, Vorschlag auf höherem Rang, Suche nach einem anderen Taxon (lokal, auf Wunsch bei GBIF), Kommentar, Bestätigen oder Übernehmen und Verwerfen, darunter der Verlauf der Begutachtung des Fotos |
| Markierungen | Markierungen mit Status, Kommentar, Bestätigen, Verwerfen und Rahmen neu ziehen, dazu Markierung ergänzen mit Klasse |
| Cluster | Benennung jedes Clusters mit einer Deckungsklasse |
| Aufnahmeart | Korrektur der Aufnahmeart mit Hinweis auf den neuen Analyseweg |

Nach einer Entscheidung zur Art öffnet sich der nächste Fall mit denselben Filtern. Neue und verschobene Rahmen entstehen mit dem Auswahlwerkzeug des Bildbetrachters, mit der Maus aufgezogen oder als sichtbarer Ausschnitt übernommen.

| Taste | Wirkung |
| --- | --- |
| 1 bis 9 | Kandidat wählen |
| A | Bestätigen, Übernehmen oder bei der Zweitprüfung Zustimmen |
| X | Verwerfen oder bei der Zweitprüfung Ablehnen |
| / | anderes Taxon suchen |
| K | Kommentar schreiben |
| N und P | nächster und voriger Fall |
| ? | Tastenkürzel zeigen |

Die Tasten gelten nicht in Eingabefeldern und nicht im Bildbetrachter, der eigene Tasten hat (`docs/fotoansicht.md`). Die Ansicht ist ab 390 Pixel Breite bedienbar. `web/e2e/begutachtung.spec.ts` begutachtet fünf Fälle nur mit der Tastatur, darunter eine Korrektur und eine verworfene Markierung, und prüft eine Entscheidung mit Vier-Augen-Prüfung durch zwei Konten.

## Begutachtungs-Prüfsatz

Jede abgeschlossene Begutachtung wird ein Eintrag im Prüfsatz `begutachtung-{projekt}` (Art `REVIEW`, Version `laufend`). Der Eintrag trägt Foto mit Prüfsumme, Lizenz und Urheber, Ziel, Aktion, Vorher, Nachher und den Stand des Modells zum Zeitpunkt der Begutachtung (Modell, Revision, Codeversion, Auftrag, Vorschlag mit Wahrscheinlichkeit, Vorhersagemenge, die fünf ersten Kandidaten). Einträge der Zufallsstichprobe bilden den Prüfteil, alle anderen den Kalibrierteil, weil sie nach Unsicherheit ausgewählt sind.

## Kennzahl im Betrieb

`GET /api/v1/projects/{id}/review/metrics` liefert den Anteil unverändert bestätigter Vorschläge in der Zufallsstichprobe mit 95-Prozent-Intervall nach Wilson. Gezählt wird je Bestimmung die erste abgeschlossene Begutachtung, eine abgelehnte Zweitprüfung zählt nicht. Bestätigt heißt, das Taxon nach der Begutachtung ist der Vorschlag des Modells. Die Kennzahl schätzt die Genauigkeit des ersten Vorschlags im laufenden Betrieb, über alle Bestimmungen, nicht nur über die unsicheren.

# Begutachtungshandbuch

Dieses Handbuch beschreibt die Begutachtung in Feldblick. Fachleute prüfen dort automatische Ergebnisse, bestätigen sie oder korrigieren sie. Jede Entscheidung steht mit Vorher, Nachher, Kommentar, Person und Stand des Modells im Verlauf des Fotos und im Protokoll. Abgeschlossene Begutachtungen gehen in den Begutachtungs-Prüfsatz des Projekts ein und damit in die Qualitätsmessung. Die Begutachtung braucht die Rolle Begutachtung und die Mitgliedschaft im Projekt. Wie Ergebnisse entstehen und zu lesen sind, beschreibt das [Anwenderhandbuch](anwenderhandbuch.md), die fachlichen Regeln stehen in [Begutachtung](begutachtung.md).

Die Bilder stammen aus einer Demonstration mit Fotos aus offenen Quellen. Die Ergebnisse darin hat der Analyse-Simulator erzeugt.

## Prüfliste

**Begutachtung** in der Navigation öffnet die Prüfliste. Sie zeigt die offenen Artbestimmungen eines Projekts, die wichtigsten zuerst.

![Prüfliste mit Filtern, Stand der Begutachtung und drei offenen Fällen](bilder/handbuch/pruefliste.png)

Eine Bestimmung kommt aus einem dieser Gründe in die Liste.

| Abzeichen | Bedeutung |
|---|---|
| unsicher, Menge über der Grenze | Die Vorhersagemenge enthält mehr Arten als die eingestellte Grenze, Standard 3. |
| unsicher, geringer Wert | Die erste Art liegt unter der Mindestwahrscheinlichkeit, Standard 60 Prozent. |
| Hinweis aus dem Vorwissen | Standort oder Jahreszeit sprechen gegen den Vorschlag. |
| Schutzhinweis | Eine Art der Menge ist als sensibel oder gefährdet markiert. |
| Zufallsstichprobe | Die Bestimmung ist sicher und wurde zufällig zur Kontrolle gezogen. |

Über der Liste stehen die Filter **Projekt**, **Grund** mit **Alle**, **Unsicher**, **Hinweis**, **Schutzhinweis** und **Stichprobe** sowie **Taxon** für den wissenschaftlichen oder deutschen Namen des Vorschlags. Die Kennzahlen nennen **Offene Fälle**, **In dieser Sitzung begutachtet**, **Bestätigt in der Stichprobe** und den Stand der **Vier-Augen-Prüfung**. Die Spalten mit Pfeilen in der Kopfzeile lassen sich sortieren. **Wann gilt eine Bestimmung als unsicher?** klappt eine kurze Erklärung auf.

**Begutachtung beginnen** öffnet den ersten Fall, ein Klick auf den Dateinamen einen bestimmten. Die Filter gelten weiter, auch beim Blättern zum nächsten Fall.

## Arbeitsansicht

Links steht das Foto mit allen Markierungen, auch denen unter der Anzeigeschwelle. Rechts stehen die Reiter **Art**, **Markierungen**, **Cluster** und **Aufnahmeart**. Der Kopf nennt die Gründe des Falls, die Aufnahmeart und den Verweis **Foto mit allen Ergebnissen** zur Fotoansicht. Rechts oben stehen **Zur Prüfliste**, **Voriger**, die Position wie **Fall 1 von 3** und **Nächster**.

## Tastenkürzel

Das Tastatursymbol rechts oben oder die Taste **?** blendet die Übersicht der Tastenkürzel ein und aus.

| Taste | Wirkung |
|---|---|
| 1 bis 9 | Kandidat wählen |
| A | Bestätigen, übernehmen oder zustimmen |
| X | Verwerfen oder ablehnen |
| / | Anderes Taxon suchen |
| K | Kommentar schreiben |
| N und P | Nächster und voriger Fall |
| ? | Tastenkürzel zeigen |

Die Tasten wirken nicht in Eingabefeldern und nicht, solange der Fokus im Bildbetrachter liegt. Der Bildbetrachter hat eigene Tasten, sein Tastatursymbol zeigt sie. Ziffern, A, X und / gelten im Reiter **Art**. Bei einer Zweitprüfung gelten A und X in jedem Reiter.

![Arbeitsansicht mit eingeblendeten Tastenkürzeln, gewähltem erstem Kandidaten und den Schaltflächen Bestätigen und Verwerfen](bilder/handbuch/fall-art.png)

## Art bestätigen oder korrigieren

Der Reiter **Art** zeigt unter **Entscheidung** die Kandidaten mit Wahrscheinlichkeit. Eine Linie am linken Rand kennzeichnet die Arten der Vorhersagemenge, **Ende der Vorhersagemenge** schließt sie ab. Ein unsicherer Fall beginnt ohne Auswahl, damit niemand den ersten Kandidaten ungeprüft übernimmt.

1. Wählen Sie eine Art mit Ziffer oder Klick. Gibt es einen Vorschlag auf höherem Rang, steht die Gattung oder Familie als eigene Zeile zur Wahl.
2. Fehlt die richtige Art, suchen Sie sie unter **Anderes Taxon suchen**. Die Suche läuft in den bekannten Taxa, **Bei GBIF suchen** erweitert sie auf das Namensverzeichnis von GBIF.
3. Begründen Sie die Entscheidung bei Bedarf unter **Kommentar**.
4. **Bestätigen** übernimmt den ersten Kandidaten, bei jeder anderen Wahl heißt die Schaltfläche **Übernehmen**. **Verwerfen** lehnt die Bestimmung ab, etwa wenn das Foto keine bestimmbare Pflanze zeigt.

Danach öffnet sich der nächste Fall mit denselben Filtern, nach dem letzten Fall wieder die Prüfliste. Unter der Entscheidung steht der **Verlauf der Begutachtung** des Fotos.

## Markierungen prüfen

Der Reiter **Markierungen** listet die Erkennungen der Zählung mit Klasse, Wahrscheinlichkeit und Stand, etwa **vorgeschlagen** oder **bestätigt**. Eine gewählte Markierung ist im Foto hervorgehoben.

![Reiter Markierungen mit gewählter Markierung und den Schaltflächen Bestätigen, Verwerfen und Rahmen neu ziehen](bilder/handbuch/fall-markierungen.png)

- **Bestätigen** oder **Verwerfen** ändert den Stand der gewählten Markierung. Verworfene Markierungen verschwinden aus der Liste, ihre Zahl steht neben der Überschrift.
- **Rahmen neu ziehen** korrigiert die Lage. Ziehen Sie den Rahmen im Foto mit der Maus auf oder wählen Sie **Sichtbaren Ausschnitt übernehmen** in der Leiste unter dem Foto, dann **Rahmen übernehmen**.
- Eine übersehene Blüte ergänzen Sie mit **Klasse für neue Markierung** und **Markierung ergänzen**. Danach ziehen Sie den Rahmen um das Objekt und legen ihn mit **Markierung anlegen** an. **Abbrechen** beendet die Auswahl ohne Änderung. **Markierung ergänzen** steht auch in der Leiste des Bildbetrachters.
- Der **Kommentar** gilt für die nächste Änderung an einer Markierung.

Die korrigierte Zählung steht in der Fotoansicht neben der automatischen. Bestätigte, verschobene und ergänzte Markierungen zählen sicher, verworfene nicht.

## Cluster benennen

Der Reiter **Cluster** nennt jeden Cluster der Strukturanalyse mit Farbe und Flächenanteil. Wählen Sie unter **Benennung für Cluster** eine Deckungsklasse und speichern Sie mit **Benennen**. Zur Wahl stehen Gräser, Kräuter in Blüte, Kräuter ohne Blüte, Gehölz, Moos, Streu, Offener Boden, Schatten und Sonstiges. **ohne Benennung** entfernt eine Benennung wieder.

![Reiter Cluster mit drei benannten Clustern und ihren Flächenanteilen](bilder/handbuch/fall-cluster.png)

Eine Benennung gilt für den Cluster in diesem Foto und in allen Fotos, die seine Projektion teilen. Vergleichen Sie vor dem Benennen die Clusterkarte mit dem Foto, in der Fotoansicht mit **Vergleich** im Reiter **Struktur**. Die Farben zeigen Bildmerkmale und keine Arten. Benennungen fließen in die Zusammensetzung der Vegetation in der Auswertung ein.

## Aufnahmeart korrigieren

Hat die Zuordnung die Aufnahmeart falsch erkannt, wählen Sie im Reiter **Aufnahmeart** die richtige und speichern mit **Aufnahmeart festlegen**. Eine neue Aufnahmeart bricht offene Analysen ab und legt die Analysen des neuen Analysewegs an.

## Stichprobe

Aus den sicheren Bestimmungen zieht Feldblick zufällig einen Anteil zur Kontrolle, Standard 5 Prozent. Die Auswahl hängt nicht vom Ergebnis ab und ist wiederholbar. Diese Fälle tragen das Abzeichen **Zufallsstichprobe**, der Filter **Stichprobe** zeigt nur sie.

Fälle ohne Unsicherheit, etwa aus der Stichprobe, beginnen mit dem ersten Kandidaten als Auswahl. Prüfen Sie das Foto trotzdem so gründlich wie einen unsicheren Fall, bevor Sie bestätigen. Nur so misst die Stichprobe die Genauigkeit im Betrieb. Die Kennzahl **Bestätigt in der Stichprobe** nennt den Anteil unverändert bestätigter Vorschläge mit der Zahl der Fälle und einem Intervall zu 95 Prozent.

## Vier-Augen-Prüfung

Mit Vier-Augen-Prüfung wirkt eine Entscheidung zur Art erst, wenn eine zweite Person zustimmt. Markierungen, Cluster und Aufnahmeart wirken sofort.

1. Die Administration schaltet die Prüfung unter **Betrieb**, Bereich **Modelle**, im Abschnitt **Schwellen der Begutachtung** mit **Vier-Augen-Prüfung** und **Speichern** ein. Dort stehen auch **Anteil der Stichprobe**, **Größte Menge ohne Prüfung** und **Mindestwahrscheinlichkeit**. Die Schwellen gelten für neue Artbestimmungen.
2. In der Arbeitsansicht steht dann der Hinweis, dass die Entscheidung erst mit Zustimmung einer zweiten Person wirkt. Nach der Entscheidung verlässt der Fall die Prüfliste.
3. Über der Prüfliste erscheint **Zweitprüfung offen** mit der Zahl der Fälle. Eigene Entscheidungen tragen dort **wartet auf zweite Person**. Bei fremden Entscheidungen öffnet **Zweitprüfung öffnen** den Fall. Er zeigt im Reiter **Art** den Kasten **Erste Entscheidung** mit Aktion, Taxon und Kommentar.
4. Die zweite Person wählt **Zustimmen** (Taste A) oder **Ablehnen** (Taste X), auf Wunsch mit Kommentar. Nach Zustimmung gilt die Entscheidung. Nach Ablehnung bleibt die Bestimmung unverändert und kehrt in die Prüfliste zurück.

Dieselbe Person kann ihre eigene Entscheidung nicht zweitprüfen.

![Schwellen der Begutachtung mit Anteil der Stichprobe und dem Schalter Vier-Augen-Prüfung](bilder/handbuch/schwellen.png)

## Bildnachweis

Die Bilder in `docs/bilder/handbuch/` erzeugt `pnpm docs:screenshots -g "Bilder der Handbücher"` im Verzeichnis `web/` (siehe [Gestaltung](gestaltung.md)). Die Fotos darin stammen aus dem Eindhoven Wildflower Dataset (Schouten, G., Michielsen, B. S. H. T., Gravendeel, B. 2024, DataverseNL, doi:10.34894/U4VQJ6, CC BY 4.0). Sie sind verkleinert, Ort und Aufnahmezeit sind für das erfundene Beispiel am Blühstreifen gesetzt.

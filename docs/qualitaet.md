# Qualität und Reifegrad in der Oberfläche

Der Bereich Qualität unter `/qualitaet` zeigt, wie gut jeder Arbeitsablauf gemessen ist. Er liest nur, was Validierungsläufe abgelegt haben, und rechnet keine Kennzahl selbst. Alle Rollen ab Erfassung sehen ihn. Läufe startet nur die Administration.

## Reifegrad

Die Übersicht zeigt je Arbeitsablauf eine Leiter der TRL-Stufen 1 bis 6. Gefüllte Stufen sind erreicht. Umrandete Stufen tragen die Nachweise formal, die Einstufung bleibt aber darunter. Die Stufen 7 bis 9 sind in dieser Anwendung nicht vorgesehen und gestrichelt. Neben der Leiter steht, was für die nächste Stufe fehlt.

Die Einzelansicht nennt die Begründung, die Nachweise mit Verweis, das Fehlende, die Risiken und den Verlauf der Fassungen. Ein Nachweis der Art Lauf führt zum Lauf, wenn dieser in der Datenbank liegt, und zum abgelegten Bericht unter `docs/validierung/laeufe/`. Ein Nachweis der Art Dokument öffnet das Dokument in der Anwendung. Tests nennen Datei und Testname.

Die Einstufung selbst steht in `daten/validierung/reifegrad.yaml`, die Regeln in [reifegrad.md](validierung/reifegrad.md). `feldblick reifegrad laden` schreibt eine neue Fassung in die Datenbank.

## Läufe

Die Liste zeigt je Lauf den Arbeitsablauf, den Prüfsatz, die Art der Prüfung, den Stand und die Leitkennzahl mit 95-%-Intervall. Die Art der Prüfung unterscheidet zwischen Simulator, CPU, GPU und Sprachmodell. Ein Lauf gilt als Simulatorlauf, wenn er so gestartet wurde oder wenn ein Modell des Simulators seine Aufträge bearbeitet hat.

Der Dialog Lauf starten fragt Prüfsatz, Arbeitsablauf und Konfiguration aus `config/validierung/`. Der Haken Gegen den Simulator ist vorbelegt, wenn in den letzten fünf Minuten ein Worker ohne Modellangabe gemeldet war. Nach dem Protokoll arbeitet so nur der Simulator. Der Lauf geht danach den Weg jedes Auftrags über die Warteschlange. Die Einzelansicht zeigt den Fortschritt, solange er läuft.

Der Bericht eines Laufs enthält je Arbeitsablauf andere Teile.

| Arbeitsablauf | Teile |
|---|---|
| Artbestimmung | Kacheln mit Intervall, Zuverlässigkeit vor und nach der Kalibrierung mit 95-%-Intervall nach Wilson je Klasse, Abdeckung gegen Mengengröße, Genauigkeit gegen Abdeckung, häufigste Verwechslungen, Wirkung des Vorwissens, Ergebnis je Art, Fehlergalerie |
| Bildzuordnung | Kacheln, Verwechslungsmatrix, Trefferquote je Aufnahmeart, Fehlergalerie |
| Kronen und Blüten | Kacheln, Werte je IoU-Schwelle, Bilder mit der größten Abweichung der Zahl |
| Struktur | Stabilität über Startwerte und Spiegelung je Bild, Laufzeit je Megapixel |
| Beschreibung | Belegquote, Namens- und Zahlentreue, verbotene Aussagen je Fall, Befunde |

Jeder Bericht endet mit Laufzeit und Kosten je Gerät und der Herkunft mit Konfiguration, Startwert, Modellen, Geräten und Codeversion. Jedes Diagramm hat eine Tabellenansicht mit denselben Zahlen. Die Fehlergalerie zeigt die sichersten Fehler des Prüfteils mit Urheber, Lizenz und Quelle des Bildes.

Im Bericht eines erfolgreichen Laufs der Artbestimmung übernimmt die Administration den Lauf mit einer Begründung als Kalibrierung. Danach rechnet die Artbestimmung mit dessen Temperatur und konformer Schwelle, und die Vorhersagemengen tragen ihre Zusage. Der Bericht zeigt dann, welche Fassung aus diesem Lauf aktiv ist. Ein Lauf gegen den Simulator lässt sich nur im Entwicklungsbetrieb übernehmen (E-189).

## Vergleich zweier Läufe

Zwei in der Liste gewählte Läufe öffnen den Vergleich. Bei Läufen desselben Arbeitsablaufs steht je Kennzahl B gegenüber A. Ein Unterschied gilt erst als besser oder schlechter, wenn sich die 95-%-Intervalle nicht überlappen. Zeilen mit solchen Unterschieden sind hervorgehoben. Für die Artbestimmung liegen Zuverlässigkeit und Abdeckung beider Läufe in einem Diagramm übereinander. Herkunft und abweichende Einstellungen stehen darunter, abweichende Zeilen sind markiert.

## Prüfsätze

Die Liste zeigt jeden geladenen Prüfsatz mit Größe, Aufteilung in Kalibrierteil und Prüfteil, Lizenzen und passenden Arbeitsabläufen. Die Einzelansicht zeigt Kennzahlen des Satzes, eine feste Stichprobe von zwölf Bildern mit Lizenz und Urheber, das Datenblatt aus `docs/validierung/pruefsaetze/`, die Verteilung der Lizenzen und Quellen und die letzten Läufe auf dem Satz.

## Fehleranalyse

Der Bereich Fehleranalyse sammelt falsche Artbestimmungen aus zwei Quellen. Aus jedem abgeschlossenen Lauf der Artbestimmung kommen alle Fehler des Prüfteils mit kalibrierter Wahrscheinlichkeit, Mengengröße und der Angabe, ob die richtige Art in der Menge lag. Aus der Begutachtung kommen alle Artbestimmungen, deren Vorschlag Fachleute korrigiert oder verworfen haben, mit dem Stand des Modells zum Zeitpunkt der Begutachtung. Sichtbar sind nur Läufe auf allgemeinen Prüfsätzen und Begutachtungen aus eigenen Projekten.

Filter grenzen nach Quelle, Projekt, Teil des Namens der richtigen und der vorgeschlagenen Art, Bereich der Wahrscheinlichkeit, Aufnahmeart und Qualitätsbefund ein. Die häufigsten Verwechslungen stehen als Auswahl über den Fällen. `GET /api/v1/quality/errors.csv` liefert dieselben Fälle als CSV mit Urheber und Lizenz, etwa um schwierige Fälle für ein Training oder eine Schulung zusammenzustellen. Zellen, die mit einem Formelzeichen beginnen, erhalten ein Hochkomma.

## Beobachtung und Nachtest

Die Beobachtung zeigt je Projekt und Woche den Median und die Spanne vom 10. bis zum 90. Perzentil der Wahrscheinlichkeit der ersten Art, die mittlere Größe der Vorhersagemengen und den Anteil zur Prüfung, jeweils für ganze Fotos. Bezug sind die älteren Wochen mit mindestens 20 Fotos. Liegt in einer der letzten zwei Wochen der Median um mehr als 10 Prozentpunkte darunter oder sind die Mengen mehr als anderthalbmal so groß, erscheint eine Warnung (`GET /api/v1/quality/monitoring`).

Der App-Worker prüft einmal je Minute, ob sich die Modellkonfiguration geändert hat. Ihr Stand ist ein Fingerabdruck aus Modell, Revision und Fassung aller aktiven Einträge der Artbestimmung im Modellregister, je Modell einer, und den Schwellen der Prüfliste. Hat ein Projekt mindestens fünf begutachtete Bestimmungen der Zufallsstichprobe mit Taxon, entsteht beim ersten Mal ein Lauf als Bezug und nach jeder Änderung ein Nachtest auf dem Begutachtungs-Prüfsatz des Projekts, der seinen Vorgänger kennt. Der Nachtest rechnet ohne Vorwissen mit der Kandidatenliste, die das Projekt am häufigsten nutzt, und ohne GPU-Anbieter auf der CPU. Die Liste der Nachtests zeigt Top-1 und ECE gegenüber dem vorherigen Stand und öffnet den Vergleich beider Läufe (`GET /api/v1/quality/retests`). Der Nachtest misst das Modell, das die Worker gerade rechnen. Eine neue Kalibrierung allein ändert seine Kennzahlen nicht, weil jeder Lauf auf dem Kalibrierteil neu kalibriert.

## Beispielsätze im Entwicklungsbetrieb

Der Entwicklungsbetrieb lädt zwei kleine erzeugte Sätze, `beispiel-arten` mit zwölf Arten aus der Kandidatenliste und `beispiel-aufnahmearten` mit den fünf Aufnahmearten. Die Bilder sind Farbrauschen ohne Inhalt. Sie dienen nur dazu, Läufe gegen den Simulator vom Start bis zum Bericht zu zeigen.

## Schnittstelle

Alle Ansichten lesen `/api/v1/quality/`. Lesen verlangt das Schlüsselrecht `read`, das Starten eines Laufs und die Übernahme als Kalibrierung (`POST /api/v1/quality/runs/{id}/calibration`) das Recht `jobs` und die Rolle Administration. Dokumente liefert die Schnittstelle nur als Markdown oder SVG unter `docs/`. SVG-Dateien kommen mit eigener Inhaltsrichtlinie ohne Skripte.

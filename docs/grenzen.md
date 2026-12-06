# Grenzen

Feldblick liefert automatische Vorschläge. Dieses Dokument nennt, was die Ergebnisse nicht leisten. Es gilt für jede Installation, unabhängig von Modell und Konfiguration.

## Artbestimmung

Die Artbestimmung vergleicht ein Foto mit einer Kandidatenliste (Zero-Shot). Eine Art, die nicht auf der Liste steht, kann nicht vorgeschlagen werden. Das Modell wählt dann die ähnlichste Art der Liste und kann dabei sicher wirken. Die Liste ist deshalb Teil jeder Aussage und wird mit Version im Ergebnis gespeichert.

Keine automatische Bestimmung ersetzt Fachleute. Wahrscheinlichkeiten und Vorhersagemengen beschreiben die Unsicherheit im Mittel über viele Fotos, die dem Kalibrierteil ähneln. Für ein einzelnes Foto, eine seltene Art oder Fotos aus anderen Regionen, Jahreszeiten oder Kameras gilt diese Zusage nicht. Solange keine Kalibrierung übernommen ist, sind die Werte Modellwerte und keine verlässlichen Wahrscheinlichkeiten, die Oberfläche sagt das.

Die Vorhersagemengen sind auf dem Prüfsatz bei 90 Prozent Niveau gemessen. Bei 95 Prozent deckte die Menge für BioCLIP 2 ohne Vorwissen nur 93,7 Prozent ab, weil die Schwelle dort von wenigen schweren Fotos des Kalibrierteils abhängt (`docs/validierung/vorhersagemengen.md`). Seltene Arten sind um 2 bis 3 Prozentpunkte schlechter abgedeckt als häufige.

Das Vorwissen aus Fundmeldungen verschiebt Wahrscheinlichkeiten zugunsten von Arten, die in der Gegend gemeldet wurden. Die Jahreszeit erzeugt nur Hinweise und ändert keine Wahrscheinlichkeit. Das Vorwissen benachteiligt damit seltene, übersehene und neu eingewanderte Arten. Die Ansicht ohne Vorwissen bleibt deshalb jederzeit abrufbar.

## Strukturanalyse

Die Farben der Strukturkarte zeigen Bildmerkmale, keine Arten. Ein Cluster kann mehrere Arten umfassen, und eine Art kann über mehrere Cluster verteilt sein. Erst die Benennung durch Fachleute gibt einem Cluster eine fachliche Bedeutung. Der Vielfaltswert der Bildstruktur misst die Gleichmäßigkeit der Cluster und ist kein Maß für Artenvielfalt.

## Zählungen und Dichten

Zählungen sind Mindestzahlen. Verdeckte, überlappende, sehr kleine und unscharfe Objekte fehlen, Blüten im Hintergrund können doppelt erscheinen. Dichten und Hochrechnungen beruhen auf den Annahmen, die bei jeder Zahl aufklappbar stehen, etwa dass eine Draufsicht genau die Probefläche zeigt. Eine Hochrechnung gilt nur mit einem Stichprobenplan, und ihr Intervall erfasst nur die Streuung zwischen den Probeflächen, nicht systematische Fehler der Erkennung.

## Landbedeckung, Schutzgebiete und Fundmeldungen

Landbedeckung stammt aus einem Satellitenprodukt mit eigener Auflösung, eigenem Stand und eigenen Fehlern. Kleine Strukturen wie Säume, Hecken oder Blühstreifen fehlen darin oft. Schutzgebiete werden nur „laut“ der importierten Quelle genannt, Grenzen können veraltet oder ungenau sein. Fundmeldungen sind ungleich verteilt: Siedlungsnähe, Wege und auffällige Arten sind überrepräsentiert, fehlende Meldungen bedeuten nicht, dass eine Art fehlt.

## Beschreibungen

Beschreibungen sind Entwürfe eines Sprachmodells. Jeder Satz muss sich auf Belege stützen, die Prüfung markiert oder entfernt Sätze ohne Beleg. Sie erkennt aber keine falsche Gewichtung, keine schiefe Zusammenfassung und keine fachlich unpassende Deutung richtiger Belege. Vor der Freigabe liest eine Fachperson jeden Satz.

## Validierung

Kennzahlen gelten für den Prüfsatz, auf dem sie gemessen wurden. Ein Prüfsatz aus offenen Fotos anderer Herkunft sagt wenig über Fotos einer bestimmten Erhebung. Ergebnisse gegen den Simulator prüfen nur den Ablauf und sagen nichts über ein Modell. Welche Zahlen mit echtem Modell gemessen wurden, steht im jeweiligen Bericht.

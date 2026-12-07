# Projekte, Erhebungen und Probeflächen

## Projekte und Mitglieder

Die Administration legt Projekte an (`POST /api/v1/projects`), die anlegende Person wird Mitglied. Die Projektleitung nimmt vorhandene Konten über die E-Mail-Adresse auf und entfernt sie wieder (`/api/v1/projects/{id}/members`). Konten selbst legt die Administration an.

## Erhebungen

Eine Erhebung hat Name, Beschreibung, Zeitraum, Gebiet (Polygon oder Multipolygon in WGS84), Methode, Stichprobenplan, Größe der Probeflächen, Gesamtfläche, Beobachtende und freie Protokollfelder (bis zu 40 Felder mit Text, Zahl oder Wahrheitswert, etwa Wetter oder Temperatur). Ohne Angabe rechnet PostGIS die Gesamtfläche aus dem Gebiet auf dem Ellipsoid. Eine angegebene Gesamtfläche liegt über 0 und höchstens bei 10^12 m², Zahlen im Protokoll müssen endlich sein. Das Update auf 0.1.1 leert Gesamtflächen, die keine endliche Zahl sind.

Der Status geht nur vorwärts: geplant, laufend, abgeschlossen. Abgeschlossen ist endgültig. Eine abgeschlossene Erhebung ist schreibgeschützt. Erhebung, Probeflächen, Zuordnungen, Ort und Lizenz der Fotos und neue Uploads werden mit `erhebung_abgeschlossen` (409) abgelehnt. Die Begutachtung bleibt möglich, also Bestätigen, Korrigieren, Markierungen, Cluster und Aufnahmeart.

## Probeflächen

| Herkunft | Weg |
|---|---|
| von Hand | `POST /api/v1/surveys/{id}/plots` mit einem GeoJSON-Feature, etwa von der Karte |
| Import | dieselbe Route mit einer FeatureCollection, bis zu 2000 Flächen |
| Raster | `POST /api/v1/surveys/{id}/plots/generate` mit `design: systematisch` |
| Zufall | dieselbe Route mit `design: zufaellig` |

Jede Fläche hat eine Kennung, die in der Erhebung eindeutig ist (`code` aus den Eigenschaften oder `P1`, `P2`, …). Positionen mit Höhe oder weiteren Werten nimmt Feldblick an und behält nur Länge und Breite, Prüfung, Fläche und Speicherung nutzen diese Fassung. Das gilt für Flächen von Hand, für den Import und für das Gebiet der Erhebung. Geometrien prüft PostGIS auf Gültigkeit, Flächen von Hand und aus dem Import rechnet PostGIS auf dem Ellipsoid. Eine Probefläche mit Fotos lässt sich nicht entfernen und nicht durch einen neuen Plan ersetzen (`probeflaeche_mit_fotos`).

### Stichprobenpläne

Pläne werden in der UTM-Zone des Gebietsschwerpunkts gerechnet. Probeflächen sind Quadrate mit der angegebenen Fläche und liegen vollständig im Gebiet, auch bei Löchern und Einbuchtungen.

- **Raster.** Mittelpunkte im Abstand `spacing_m`. Der Ursprung ist mit dem Startwert gleichverteilt um bis zu einen Abstand verschoben (systematische Stichprobe mit zufälligem Start). Mit `rotation_deg` dreht das Raster samt Quadraten um den Schwerpunkt.
- **Zufall.** `count` Mittelpunkte, gleichverteilt im Gebiet, mit Mindestabstand `min_distance_m`. Mindestens gilt die Diagonale eines Quadrats, damit sich Flächen nicht überlappen. Nach 200 Versuchen je Fläche endet die Suche, der Plan hat dann weniger Flächen und den Hinweis `weniger_als_angefordert`.

Gleicher Startwert, gleiches Gebiet und gleiche Parameter ergeben denselben Plan. Der Plan steht in `survey.sampling_plan` (Art, EPSG, Fläche, Startwert, Anzahl, Abstand, Versatz, Drehung, Hinweise) und setzt Stichprobenplan, Flächengröße und, wenn noch leer, Gesamtfläche der Erhebung. Diese Angaben nutzt die Dichteschätzung für die Hochrechnung (`docs/dichte.md`).

Die Geometrie für die Pläne steht in `feldblick.surveys.geometry`, ohne GEOS (E-014, E-096).

## Zuordnung der Fotos

Ein Foto mit Ort in einer Erhebung gehört zu der Probefläche, in der sein Ort liegt. Liegt er in keiner, zählt die nächste Fläche innerhalb eines Puffers aus der Ortsgenauigkeit, höchstens 30 m.

| Ergebnis | Bedeutung |
|---|---|
| `zugeordnet` | eine Fläche, Ort darin oder im Puffer mit Abstand im Hinweis |
| `mehrdeutig` | mehrere Flächen im Puffer, die nächste ist gewählt, die anderen stehen im Hinweis |
| `ausserhalb` | keine Fläche im Puffer, das Foto ist keiner Fläche zugeordnet |
| `von_hand` | Zuordnung von Hand, der Ort widerspricht ihr nicht. Liegt er in mehreren Flächen, gilt jede von ihnen |
| `abweichung` | Zuordnung von Hand, der Ort liegt in einer anderen Fläche oder näher an ihr, der Hinweis nennt sie |
| `ohne_ort` | kein Ort, keine Erhebung |

Die Zuordnung läuft nach dem Upload und nach dem Setzen eines Ortes. `POST /api/v1/surveys/{id}/photos/assign` ordnet alle Fotos einer Erhebung neu zu und meldet Abweichungen. `PUT /api/v1/photos/{id}/plot` ordnet von Hand zu oder hebt eine Zuordnung von Hand auf. Eine Zuordnung von Hand bleibt bestehen, eine Abweichung steht als Hinweis beim Foto.

## Oberfläche

**Projekte.** Die Projektliste zeigt alle Projekte, in denen das Konto Mitglied ist. Die Administration legt Projekte an. Die Projektseite zeigt Kennzahlen (Erhebungen, Probeflächen, Fotos, Lizenz, Vorwissen) und in Reitern die Erhebungen und die Mitglieder. Die Projektleitung fügt Mitglieder über die E-Mail-Adresse eines bestehenden Kontos hinzu.

**Neue Erhebung.** Ein Assistent führt in drei Schritten durch Angaben (Name, Methode, Stichprobenplan, Zeitraum, Größe der Probefläche, Beobachtende), Gebiet und Probeflächen. Das Gebiet wird auf der Karte gezeichnet (Klicks setzen Eckpunkte, „Fläche schließen“ beendet die Fläche) oder als GeoJSON geladen. Raster und Zufallsplan entstehen mit einer Vorschau auf Karte und in einer Tabelle. „Neuer Startwert“ zieht einen neuen zufälligen Start. Ohne Plan entfällt der dritte Schritt.

**Erhebung.** Die Seite zeigt Kennzahlen und eine Zusammenfassung der Metadaten (Fotos mit Ort, Aufnahmezeitraum, Kameras). Zeitraum und Kameras rechnet der Server über alle Fotos der Erhebung (`captured_from`, `captured_to` und `cameras` in `GET /api/v1/surveys/{id}`). Der Upload nimmt Bilder und ZIP-Archive durch Ziehen und Ablegen oder über die Dateiauswahl an. Jede Datei geht einzeln an die Anwendung, Fortschritt und Ergebnis (angenommen, Dublette, abgelehnt mit Grund) erscheinen je Datei. Lizenz und Urheber gelten für den Stapel.

**Feldmodus.** Auf dem Telefon nimmt der Feldmodus unter `/feld/` Fotos mit der Kamera auf, übernimmt Ort und Genauigkeit aus der Ortung des Geräts, zeigt die erwartete Probefläche und lädt über eine Warteschlange im Gerät hoch, auch nach einer Zeit ohne Verbindung. Einzelheiten stehen in `docs/feldmodus.md`.

**Karte und Liste.** Die Karte zeigt Gebiet, Fotos (gebündelt, Farbe nach Status, dunkler Rand bei unsicherer Bestimmung), Probeflächen, georeferenzierte Kronen und als Kontext Landbedeckung und Schutzgebiete. Jede Ebene lässt sich schalten und in der Deckkraft einstellen, Legende und Quellenangabe folgen den sichtbaren Ebenen. Filter nach Status, Aufnahmeart und „nur unsichere Bestimmungen“ gelten für Karte und Liste. Die Liste ist gleichwertig: Sie zeigt dieselben Fotos mit Ort, Probefläche und Landbedeckung, die Probeflächen, die Zahl der Kronen und die Schutzgebiete im Ausschnitt. Fotos ohne Ort werden auf der Karte per Klick gesetzt oder in der Liste als Koordinate eingegeben. Beides speichert den Ort mit der Herkunft `MAP`.

Die Karte lädt alle Angaben einer Erhebung mit `GET /api/v1/surveys/{id}/map` (E-123). Schutzgebiete kommen ab Zoomstufe 8 für den Ausschnitt aus `GET /api/v1/protected-areas`.

# Objekterkennung und Zählung

Feldblick zählt Blüten, Blütenstände und Insekten auf Blüten mit Modellen für Objekterkennung mit offenem Vokabular und Baumkronen in Luftbildern mit DeepForest. Jede Zählung erscheint mit Erwartungswert und Intervall. Fachleute können Markierungen bestätigen, verwerfen, verschieben und ergänzen. Die korrigierte Zählung steht neben der automatischen.

## Objektsätze

`config/objekte.yaml` beschreibt die Objektsätze. Ein Satz nennt Klassen mit deutschen und englischen Beschriftungen und den englischen Beschreibungen für das Modell, Gruppen für die Zählung und die Parameter der Kachelung. Das Schema liegt in `config/objekte.schema.json` und wird mit `make schemata` erzeugt. Eine ungültige Datei verhindert den Start wie bei den Analysewegen. Jede Erkennung in `config/analysewege.yaml` muss einen vorhandenen Satz nennen.

Der mitgelieferte Satz `blueten` unterscheidet gelbe, weiße, violette oder blaue und rote oder rosa Blüten, Blütenköpfe und Dolden (Gruppe Blüten) sowie Insekten auf Blüten (eigene Gruppe).

## Erkennung in Kacheln

Der Analyse-Worker lädt das Foto in Aufnahmerichtung mit höchstens `max_side` Pixeln (Standard 4096) und zerlegt es in Kacheln von `tile_size` Pixeln (Standard 1024) mit einem Viertel Überlappung. Jede Kachel geht mit allen Beschreibungen an das Modell. Rahmen ab `min_score` (Standard 0,05) werden in Pixel des Originalbildes umgerechnet und je Gruppe zusammengeführt. Ein Rahmen entfällt, wenn ein stärkerer derselben Gruppe ihn mit einer IoU über `nms_iou` überdeckt oder ihn zu mehr als 70 Prozent enthält. Die zweite Regel entfernt Teile von Objekten, die an einer Kachelgrenze abgeschnitten und in der Nachbarkachel vollständig erkannt wurden. Rahmen, die an einen inneren Kachelrand stoßen, kommen beim Zusammenführen nach allen anderen an die Reihe. So verdrängt ein abgeschnittener Rahmen mit gleichem Wert nicht den vollständigen. Weil die Gruppe zählt und nicht die Klasse, zählt eine gelbe Blüte, die auch als Blütenkopf erkannt wird, nur einmal.

Standard ist OWLv2 (`owlv2-base-ensemble`). Grounding DINO (`grounding-dino-tiny`) setzt dieselbe Schnittstelle um und lässt sich je Auftrag mit `model` anfordern, für den Vergleich im Validierungslauf.

## Zählen nach Beispielen

Für Objekte, die keine Beschreibung in Worten gut trifft, markieren Fachleute zwei bis fünf Beispiele im Bildbetrachter. Im Reiter Zählung startet „Beispiele markieren“ die Auswahl, jeder Rahmen wird mit „Als Beispiel übernehmen“ oder der Eingabetaste übernommen, und die Auswahl bleibt für das nächste Beispiel offen. Unter einem Namen gespeichert, sind die Beispiele eine Vorlage des Projekts. Eine Vorlage lässt sich auf das Foto oder auf alle Fotos der Erhebung anwenden.

Jede Anwendung ist ein Erkennungsauftrag mit OWLv2. Der Worker berechnet für jedes Beispiel die Bildeinbettung des vorhergesagten Rahmens, der das Beispiel am besten überdeckt, und sucht mit diesen Einbettungen als Bildabfrage in allen Kacheln des Zielfotos. Treffer werden wie bei der Abfrage mit Text zusammengeführt. Das Ergebnis ist eine gewöhnliche Zählung mit Intervall im Objektsatz `vorlage:<Kennung>`, die Gruppe trägt den Namen der Vorlage. Fachleute prüfen die Markierungen wie sonst auch.

Die Kalibrierung gilt nur für Abfragen mit Text. Zählungen nach Vorlagen sind deshalb Modellwerte und tragen den Hinweis, dass die Wahrscheinlichkeiten aus Beispielen der Vorlage stammen und nicht kalibriert sind. Anlegen, Anwenden und Entfernen verlangen das Recht zur Begutachtung, Lesen das Recht zur Erfassung. Eine entfernte Vorlage lässt die Zählungen bestehen, die mit ihr entstanden sind.

Die Bildabfrage ist gegen den Simulator und mit einem kleinen zufälligen OWLv2 auf der CPU geprüft, nicht mit den echten Gewichten.

## Zählung mit Unsicherheit

Jede Markierung i trägt eine Wahrscheinlichkeit p_i, dass sie ein echtes Objekt zeigt. Die Zahl echter Objekte folgt dann der Poisson-Binomial-Verteilung.

- **Erwartungswert** Σ p_i
- **Intervall** zentrales 90-Prozent-Intervall der Verteilung, bis 4.000 Markierungen exakt über die Faltung der Einzelverteilungen, darüber über die Normalnäherung mit Stetigkeitskorrektur
- **Anzeigeschwelle** (Standard 0,3) bestimmt nur, welche Markierungen die Oberfläche zeigt. Sie ändert die Zählung nicht. Die Zahl der Markierungen über der Schwelle steht als eigene Angabe daneben.

Ohne Kalibrierung im Modellregister gilt der Modellwert als Wahrscheinlichkeit. Die Zählung trägt dann den Hinweis „Die Wahrscheinlichkeiten der Markierungen sind Modellwerte und noch nicht kalibriert.“ Mit Kalibrierung (Platt-Skalierung mit Parametern aus dem Kalibrierteil des Validierungslaufs) wird jeder Modellwert vor der Zählung umgerechnet.

## Korrektur durch Fachleute

- `PATCH /api/v1/detections/{id}` bestätigt (`CONFIRMED`), verwirft (`REJECTED`) oder setzt zurück (`PROPOSED`). Ein neuer Rahmen setzt eine Modellmarkierung auf `CORRECTED`.
- `POST /api/v1/photos/{id}/detections` ergänzt eine Markierung, die das Modell übersehen hat.

Die Art im Rahmen einer Markierung lässt sich als Ausschnitt bestimmen. Insekten auf Blüten erhalten dabei die Kandidatenliste der Bestäuber, Blüten die der Gefäßpflanzen (`docs/artengruppen.md`).

Die korrigierte Zählung rechnet mit derselben Verteilung. Bestätigte, verschobene und ergänzte Markierungen zählen sicher, verworfene nicht, ungeprüfte mit ihrer Wahrscheinlichkeit. Jede Änderung steht im Protokoll.

## Dichte

Ist die Fläche bekannt, weist die Zählung eine Dichte je Quadratmeter mit Intervall aus. Die Annahmen stehen jeweils in der Antwort.

- **Rahmen im Bild.** `PUT /api/v1/photos/{id}/scale` legt die vier Ecken eines quadratischen Rahmens mit bekannter Kantenlänge fest. Gezählt werden Markierungen, deren Mitte im Rahmen liegt, die Fläche ist das Quadrat der Kantenlänge. Annahme ist ein flach liegender Rahmen.
- **Probefläche.** Gehört eine Draufsicht zu einer Probefläche mit Flächenangabe, gilt diese Fläche. Annahme ist, dass das Foto genau die Probefläche zeigt.

In beiden Fällen gilt zusätzlich, dass verdeckte und nicht erkannte Objekte fehlen. Die Dichte ist deshalb eine Untergrenze für sichtbare Objekte, keine Schätzung der Gesamtpopulation.

## Schnittstellen

| Route | Zweck |
|---|---|
| `GET /api/v1/photos/{id}/counts` | Zählungen je Gruppe mit automatischer und korrigierter Zahl, Dichte und Herkunft |
| `POST /api/v1/photos/{id}/counts` | Erkennung mit einem Objektsatz anfordern, wahlweise mit bestimmtem Modell |
| `GET /api/v1/photos/{id}/detections` | Markierungen der aktuellen Zählung und ergänzte Markierungen |
| `POST /api/v1/photos/{id}/detections` | Markierung ergänzen (Begutachtung) |
| `PATCH /api/v1/detections/{id}` | Markierung bestätigen, verwerfen oder verschieben (Begutachtung) |
| `PUT /api/v1/photos/{id}/scale` | Rahmen mit Kantenlänge setzen oder entfernen (Begutachtung) |
| `GET /api/v1/projects/{id}/templates` | Vorlagen nach Beispielen eines Projekts |
| `POST /api/v1/projects/{id}/templates` | Vorlage aus zwei bis fünf Beispielen anlegen (Begutachtung) |
| `POST /api/v1/templates/{id}/apply` | Vorlage auf Fotos oder eine Erhebung anwenden (Begutachtung) |
| `DELETE /api/v1/templates/{id}` | Vorlage entfernen (Begutachtung) |
| `GET /api/v1/photos/{id}/crowns` | Kronen mit Intervall, Kronen je Hektar, Histogramm der Kronenflächen und Annahmen |
| `POST /api/v1/photos/{id}/crowns` | Kronenerkennung anfordern |
| `GET /api/v1/photos/{id}/crowns.geojson` | Kronen als GeoJSON in WGS84 |
| `PUT /api/v1/photos/{id}/ground-resolution` | Bodenauflösung für Bilder ohne Georeferenz setzen oder entfernen (Begutachtung) |

## Baumkronen in Luftbildern

Baumkronen erkennt die Analyseart `crowns` mit dem RetinaNet von DeepForest (Weinstein und andere, MIT-Lizenz, Gewichte `weecology/deepforest-tree`). Das Modell wurde an RGB-Orthofotos mit etwa 10 cm Bodenauflösung trainiert.

1. **Bodenauflösung.** Sie kommt aus der Georeferenz eines GeoTIFF, als geometrisches Mittel der beiden Pixelkanten am Boden in der Bildmitte. Bei Bildern ohne Georeferenz geben Fachleute sie mit `PUT /api/v1/photos/{id}/ground-resolution` an. Ein Auftrag kann sie mit `ground_resolution_m` vorgeben.
2. **Arbeitsgröße.** Weicht die Bodenauflösung um mehr als den Faktor 1,3 von 10 cm ab, bringt der Worker das Bild vorab auf 10 cm. Ein Bild mit 20 cm je Pixel geht also doppelt so groß an das Modell. Die lange Seite bleibt höchstens 16.384 Pixel. Ohne Bodenauflösung rechnet der Worker in Originalgröße.
3. **Kacheln.** Kacheln von 400 Pixeln mit einem Viertel Überlappung, Rahmen ab dem Wert 0,1. Zusammengeführt wird wie oben, mit einer IoU von 0,15, weil sich Kronen in Draufsicht kaum überdecken.
4. **Rückrechnung.** Die Rahmen gehen in Pixeln des Originals an die Anwendung. Bei georeferenzierten Bildern rechnet die Anwendung jeden Rahmen über die affine Transformation des GeoTIFF in das Bezugssystem des Bildes und mit pyproj nach WGS84 um. Gespeichert werden Rahmen in Pixeln, Polygon im Bezugssystem des Bildes und Geometrie in WGS84.

**Flächen.** Die Bodenfläche eines Pixels kommt bei projizierten Bezugssystemen aus der Determinante der affinen Transformation und der Einheit des Bezugssystems. Weicht der Flächenmaßstab der Projektion in der Bildmitte um mehr als ein Prozent von 1 ab, etwa bei Web Mercator, wird er herausgerechnet. Bei geografischen Bezugssystemen wie EPSG:4326 ist die Bildfläche die Fläche des Bildumrisses auf dem Ellipsoid WGS84. Rechteckige und gedrehte Pixel zählen mit ihrer echten Fläche. Bei einer Angabe durch Fachleute ist die Pixelfläche das Quadrat der Angabe (E-313).

**Kronenfläche.** DeepForest liefert achsparallele Rahmen, keine Umrisse. Als Kronenfläche gilt die Ellipse im Rahmen, also π/4 · Breite · Höhe in Pixeln mal der Bodenfläche eines Pixels. Die Fläche des Rahmens selbst wäre für runde Kronen um etwa 27 Prozent zu groß.

**Ausgaben.** `GET /api/v1/photos/{id}/crowns` liefert:

- die Zahl der Kronen mit Erwartungswert und 90-Prozent-Intervall wie bei Blüten, automatisch und korrigiert
- Kronen je Hektar mit Intervall, bezogen auf die ganze Bildfläche
- die Verteilung der Kronenflächen als Histogramm mit festen Klassen (0, 5, 10, 20, 40, 80, 160, 320 Quadratmeter und mehr). Je Klasse stehen die erwartete Zahl (Summe der Wahrscheinlichkeiten, bestätigte und ergänzte Kronen zählen eins) und die Zahl über der Anzeigeschwelle.
- die Annahmen: Wahrscheinlichkeit als Trefferwahrscheinlichkeit, fehlende Kronen unter höheren Bäumen, Kronenfläche als Ellipse, ganze Bildfläche als erfasste Fläche

Ohne Bodenauflösung gibt es Zahl und Intervall, aber keine Flächen, keine Dichte und kein Histogramm. Eine nachträglich angegebene Bodenauflösung wirkt sofort auf Flächen und Dichte. Die Erkennung selbst rechnet erst nach einer neuen Anforderung (`POST /api/v1/photos/{id}/crowns`) mit der passenden Arbeitsgröße.

**Export.** `GET /api/v1/photos/{id}/crowns.geojson` liefert die Kronen als GeoJSON nach RFC 7946 in WGS84, ohne verworfene Kronen, mit Status, Herkunft, Wahrscheinlichkeit, Fläche, Rahmen in Pixeln und Modell. Ohne Georeferenz antwortet die Route mit `409 keine_georeferenz`. Fachleute korrigieren Kronen mit denselben Routen wie Blüten, mit `object_set` `kronen` und `label` `krone`. Polygon, Geometrie und Fläche folgen jeder Korrektur. Die Karte der Erhebung und `kronen.geojson` im Erhebungsexport zeigen dieselben Kronen wie das Foto, also die der aktuellen Analyse und die ergänzten, ohne verworfene (E-316).

## Grenzen

- Ohne Kalibrierung sind die Wahrscheinlichkeiten Modellwerte. Erwartungswert und Intervall hängen dann stark vom Modell ab.
- Dicht stehende Blüten verschmelzen zu einem Rahmen, sehr kleine Blüten unter etwa 10 Pixeln werden selten erkannt.
- Die Annahme unabhängiger Markierungen trifft bei dicht stehenden Blüten nicht ganz zu. Das Intervall ist dann eher zu schmal.
- Kronen, die sich überlappen oder unter höheren Bäumen liegen, fehlen. In dichten Beständen ist die Kronenzahl deshalb eine Untergrenze. Ränder ohne Bilddaten zählen zur Fläche und verringern die Dichte.
- Bei Bildern mit Neigung oder ohne Orthorektifizierung ist die Bodenauflösung nicht im ganzen Bild gleich. Flächen und Dichte gelten dann nur näherungsweise.
- Beim Hochladen liest Feldblick TIFF mit tifffile und schreibt es neu. Ein TIFF, das sich nicht lesen lässt, wird mit `datei_abgelehnt` abgelehnt. TIFFs mit mehr als 8 Bit je Kanal oder mit Gleitkommazahlen werden dabei zu RGB mit 8 Bit umgerechnet, gestreckt zwischen dem 1. und 99. Perzentil. Der Analyse-Worker liest die neu geschriebene Datei über Pillow, Vorschau und Analyse sehen dieselben Werte (E-332).
- Bei geografischen Rastern erhält jede Krone die mittlere Pixelfläche des Bildes. Über wenige Kilometer bleibt die Abweichung für einzelne Kronen unter einem Promille.
- Die Güte der Zählung auf echten Fotos ist nicht geprüft. Die Messung folgt mit den Prüfsätzen der Blütenzählung und der Kronen in der Validierung.

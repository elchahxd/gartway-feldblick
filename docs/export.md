# Export

Exporte entstehen je Erhebung oder Projekt als Auftrag der Warteschlange `APP`. Jeder Export ist ein ZIP-Archiv mit `manifest.json`, hat eine Prüfsumme nach SHA-256 und steht dreimal im Audit, bei Anforderung (`export.anfordern`), nach dem Bau mit Prüfsumme (`export`) und bei jedem Herunterladen (`export.herunterladen`).

## Routen

| Route | Zweck | Rolle |
|---|---|---|
| `POST /api/v1/surveys/{id}/exports` | Export einer Erhebung anfordern | Projektleitung, Recht `auftraege` |
| `POST /api/v1/projects/{id}/exports` | Export eines Projekts anfordern | Projektleitung, Recht `auftraege` |
| `GET /api/v1/projects/{id}/exports` | Exporte des Projekts | Projektleitung, Recht `lesen` |
| `GET /api/v1/exports/{id}` | Status, Prüfsumme, Zeilenzahlen, Hinweise, Ablauf | Projektleitung, Recht `lesen` |
| `GET /api/v1/exports/{id}/file` | Archiv herunterladen, Prüfsumme im Kopf `ETag` | Projektleitung, Recht `lesen` |

Der Rumpf der Anforderung enthält `format` (`csv`, `geojson` oder `dwca`) und die Optionen `confirmed_only`, `generalize`, `include_photos` und `language` (`de` oder `en`).

## Formate

**CSV.** `fotos.csv`, `bestimmungen.csv`, `zaehlungen.csv`, `dichten.csv` und `deckung.csv`, mit Komma getrennt, UTF-8, Kopfzeile, Anführungszeichen nach RFC 4180. Spaltennamen sind deutsch. Jede Zeile eines automatischen Ergebnisses trägt Modell, Revision, Codeversion und Startwert. Ein Text, der mit `=`, `+`, `-`, `@`, Tabulator oder Wagenrücklauf beginnt, steht mit einem Apostroph davor in der Zelle, damit Tabellenprogramme ihn als Text zeigen. Zahlen wie Koordinaten und Messwerte bleiben Zahlen, auch negative. Dieselbe Regel gilt für die CSV-Dateien des Protokolls und der schwierigen Fälle (E-317). Die Zeilenzahl in Manifest und Schnittstelle ist die Zahl der Datensätze, ein Umbruch in einer Zelle zählt nicht mit.

**Zeitangaben.** Zeitpunkte stehen in allen Formaten nach ISO 8601 in der Ortszeit der Instanz mit Versatz, etwa `2026-06-11T00:30:00+02:00`. Tage und Zeiträume im Darwin Core Archive gelten in derselben Ortszeit, eine Aufnahme kurz nach Mitternacht gehört zum neuen Tag (E-318).

**GeoJSON.** `probeflaechen.geojson`, `fotos.geojson`, `erkennungen.geojson` und `kronen.geojson` als FeatureCollection in WGS84. Erkennungen ohne Geometrie im Gelände stehen mit `geometry: null` und ihrem Bildrahmen in den Eigenschaften. Erkennungen und Kronen stammen aus der aktuellen Analyse jedes Fotos, dazu kommen ergänzte, verworfene fehlen. Erkennungen von Personen und Kennzeichen für die Leseansicht gehören nicht zum Export (E-316).

**Darwin Core Archive.** Ereignis-Kern mit drei Ebenen und drei Erweiterungen, dazu `meta.xml` und `eml.xml` (EML 2.1.1).

| Datei | Zeilentyp | Inhalt |
|---|---|---|
| `event.txt` | `dwc:Event` | Erhebung (`Survey`), Probefläche (`Sample`) und Foto (`Observation`) mit `parentEventID`, `samplingProtocol`, `sampleSizeValue` und `sampleSizeUnit`, `eventDate`, Ort, Unsicherheit, Umriss als WKT und Lizenz |
| `occurrence.txt` | `dwc:Occurrence` | Artbestimmungen und Deckung benannter Taxa |
| `multimedia.txt` | `gbif:Multimedia` | Fotos mit Lizenz und Urheber |
| `measurementorfact.txt` | `dwc:MeasurementOrFact` | Anzahl je Foto, Dichte je Probefläche, mittlere Dichte und Hochrechnung je Erhebung, Deckung je Klasse und Probefläche |

Kennungen sind `urn:uuid:` mit der Kennung aus der Datenbank. Zeilen ohne eigene Kennung (Deckung, Dichte) erhalten eine aus festen Teilen abgeleitete UUID, damit ein späterer Export dieselbe Kennung trägt.

### Fundmeldungen

| Feld | Unbestätigt | Bestätigt |
|---|---|---|
| `basisOfRecord` | `MachineObservation` | `HumanObservation` |
| `identificationVerificationStatus` | `unverified` | `verified` |
| `identifiedBy` | Modell und Revision | Kennung der Fachperson im Projekt, ohne Namen (E-103) |
| `dateIdentified` | Datum der Bestimmung | Datum der Begutachtung oder Zweitprüfung |
| `identificationRemarks` | Modell, Wahrscheinlichkeit, Größe und Niveau der Vorhersagemenge | Bestätigung und ursprünglicher Vorschlag des Modells |
| `occurrenceRemarks` | „Automatisch erzeugt, nicht von Fachleuten geprüft.“ | leer |

Verworfene Bestimmungen erscheinen nicht. Bei bestätigten Bestimmungen gilt das Taxon nach der Begutachtung, auch auf Gattung oder Familie.

Deckung benannter Cluster erscheint als Fundmeldung der Probefläche mit `organismQuantity` in Prozent und `organismQuantityType` `% cover`. Die Benennung stammt von Fachleuten, die Fläche aus der Strukturanalyse. `individualCount` bleibt leer, weil ein Foto die Zahl der Individuen einer Art nicht belegt. Zählungen von Blüten und Kronen stehen als Messwert, weil ihre Gruppen keine Taxa sind.

### Messwerte

Anzahl, Dichte und Hochrechnung tragen das 95-Prozent-Intervall in `measurementAccuracy`, das Verfahren in `measurementMethod` und bei Schätzungen je Erhebung die Annahmen aus `docs/dichte.md` in `measurementRemarks`. Einheiten sind `individuals`, `individuals per square metre`, `percent` und `square metre`.

## Optionen

- **Nur bestätigte Bestimmungen.** Unbestätigte Artbestimmungen entfallen. Deckung benannter Cluster bleibt, weil die Benennung von Fachleuten stammt.
- **Verallgemeinerte Koordinaten.** Alle Orte werden auf die Mitte einer Rasterzelle der Instanzeinstellung `sensitive_grid_degrees` (Standard 0,1 Grad) gesetzt. Die Unsicherheit wächst um die halbe Zellendiagonale. Umrisse von Gebiet, Probeflächen und Erkennungen entfallen. Kommt ein sensibles Taxon in den Fotos des Exports vor, gilt das immer, unabhängig von allen Optionen (Hinweis `verallgemeinert_wegen_sensibler_taxa`). Was als Vorkommen zählt, steht in `docs/datenschutz.md` unter Öffentliche Freigabe und sensible Taxa. Auch eine Art, die nur unbestätigt vorgeschlagen ist und mit „Nur bestätigte Bestimmungen“ entfällt, schützt die Orte.
- **Ohne Fotos.** Keine Bilddateien und keine Multimedia-Erweiterung. Prüfsumme, Lizenz und Urheber stehen weiter in `fotos.csv`.

## Fotos

Ins Archiv kommt die Anzeigefassung `gross.webp` mit höchstens 2560 Pixeln Kantenlänge, gedreht nach EXIF und ohne Metadaten (E-102). Originale bleiben im System, ihre Prüfsumme steht in `fotos.csv`. Fotos mit der Lizenz `intern` kommen nicht ins Archiv (Hinweis `fotos_intern_nicht_exportiert`). Die Datei heißt nach der Prüfsumme der abgelegten Datei. Haben zwei Fotos dieselbe abgelegte Datei, steht sie einmal im Archiv, und beide Zeilen verweisen auf sie.

## Prüfsumme und Aufbewahrung

Alle Einträge im Archiv tragen den Zeitpunkt der Anforderung. Ein wiederholter Bau desselben Auftrags mit unveränderten Daten ergibt dieselbe Prüfsumme. `manifest.json` nennt Optionen, Codeversion, Zeilenzahlen, Hinweise und die Prüfsumme jeder Datei. Archive liegen unter `DATA_DIR/exporte/` und werden nach `retention.exports_days` (Standard 30 Tage) vom App-Worker gelöscht, mit Eintrag `aufbewahrung.loeschen` im Audit. Während des Baus heißt das Archiv `<auftrag>.teil`. Bricht der Bau ab, wird diese Datei entfernt, ältere Reste räumt dieselbe Frist ab.

## Prüfung

`app/tests/test_export.py` baut ein Archiv aus einem Testbestand mit zwei Probeflächen, drei Fotos, bestätigter, vorgeschlagener und verworfener Bestimmung, Zählungen, Erkennungen und Deckung. Das Archiv wird mit python-dwca-reader (BSD-Lizenz) zurückgelesen, `meta.xml` mit xmlschema (MIT) gegen das Schema des Darwin Core Text Guide geprüft (`app/tests/daten/dwc/`) und mit Sollwerten verglichen. Eine Gegenprobe zeigt, dass das Schema fehlerhafte Beschreibungen ablehnt. `eml.xml` wird auf die Pflichtangaben geprüft, nicht gegen das EML-Schema.

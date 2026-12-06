# Geodaten und Lebensraumkontext

Zu jedem Foto mit Aufnahmeort und zu jeder Probefläche legt der App-Worker einen Lebensraumkontext an (Aufgabe `habitat_context`, Tabelle `habitat_context`). Er enthält die Landbedeckung am Ort und im Umkreis, die Schutzgebiete am Ort und das nächste Schutzgebiet mit Abstand sowie den Lebensraumvorschlag aus dem Foto. Jede Angabe aus einer fremden Quelle hat einen Beleg in `evidence` mit Quelle, Zitierweise, Lizenz, Abrufzeit und Prüfsumme.

`GET /api/v1/photos/{id}/context` und `GET /api/v1/plots/{id}/context` liefern den aktuellen Kontext, `POST` auf dieselben Adressen erhebt ihn neu, etwa nach einem Import der Schutzgebiete. Ein älterer Kontext bleibt mit `current = false` erhalten.

## Landbedeckung aus ESA WorldCover

Quelle ist ESA WorldCover 10 m 2021 v200 (Zanaga et al. 2022, CC BY 4.0, https://doi.org/10.5281/zenodo.7254221). Der Datensatz liegt als Cloud-optimierte GeoTIFFs in Kacheln von 3 mal 3 Grad vor, jede Datei mit internen Kacheln von 1024 Pixeln. Feldblick lädt nie eine ganze Datei. `feldblick.geo.worldcover` liest mit HTTP-Range-Anfragen zuerst den Kopf der Datei (256 KiB, bei Bedarf mehr) und daraus das Verzeichnis der internen Kacheln, danach nur die internen Kacheln, die den Umkreis um den Ort berühren. Beide liegen im Zwischenspeicher, die Bytes als Datei unter `DATA_DIR/zwischenspeicher/worldcover`, der Eintrag mit Adresse, Bereich, Prüfsumme und Ablauf in `external_cache`.

- **Klasse am Ort.** Wert des Pixels, in dem der Ort liegt, mit Namen auf Deutsch und Englisch.
- **Zusammensetzung im Umkreis.** Anteile der Klassen an der Fläche aller Pixel, deren Mitte höchstens 250 m vom Ort entfernt liegt. Für Probeflächen gilt der größere Wert aus 250 m und dem Abstand vom Mittelpunkt bis zum Rand.
- **Fläche in UTM.** Jeder Pixel wird mit seinen vier Ecken in die UTM-Zone des Ortes übertragen und seine Fläche mit der Gaußschen Trapezformel berechnet. Abstände zum Ort sind ebenfalls Abstände in UTM. Der Test vergleicht die Fläche eines Pixels mit der Fläche auf dem Ellipsoid nach pyproj (Abweichung unter einem Promille, das ist der Maßstabsfaktor der Zone) und die Summe im Umkreis mit π · 250².

An den Dienst geht keine Koordinate, nur die Bitte um einen Bytebereich einer Datei. Die Datei verrät die 3-Grad-Kachel, der Bytebereich die interne Kachel von rund 9,5 km Höhe und in Deutschland 6 km Breite. Das ist gröber als jede Rasterzelle, die die Anwendung sonst nutzt.

Die Adresse der Dateien ist einstellbar (`WORLDCOVER_URL` mit dem Platzhalter `{tile}`, etwa für einen eigenen Spiegel). Der Dienst heißt `worldcover` und lässt sich wie alle externen Dienste über `EXTERNAL_SERVICES` abschalten. Im Offline-Betrieb und bei abgeschaltetem Dienst gilt nur der Zwischenspeicher, auch abgelaufene Einträge. Fehlt dort ein Bereich, entsteht der Kontext trotzdem, mit dem Status `abgeschaltet`, `nicht_erreichbar` oder `nicht_lesbar` statt der Landbedeckung.

## Schutzgebiete des BfN

Die Schutzgebiete stammen aus dem WFS des Bundesamtes für Naturschutz (`BFN_WFS_URL`, Standard `https://geodienste.bfn.de/ogc/wfs/schutzgebiet`) unter der Datenlizenz Deutschland Namensnennung 2.0 (dl-de/by-2-0). Sie werden einmal importiert und liegen dann in der Tabelle `protected_area` mit räumlichem Index. Zur Laufzeit fragt Feldblick den Dienst nicht ab.

```bash
make geodaten
```

`make geodaten` ruft `feldblick geodaten schutzgebiete` auf. Der Befehl lädt je Kategorie eine Ebene mit `GetFeature` (WFS 2.0, GeoJSON, `EPSG:4326`), seitenweise mit `COUNT` und `STARTINDEX`, und schreibt jedes Gebiet als MultiPolygon. Ungültige Umrisse werden mit `ST_MakeValid` repariert. Ein erneuter Import aktualisiert vorhandene Gebiete über Quelle, Kategorie und Kennung. Das Manifest hält Quelle, Dienst, Lizenz, Zitierweise, Abrufzeit, Zahl der Objekte je Ebene und eine Prüfsumme der Antworten fest. Es liegt unter `DATA_DIR/geodaten/schutzgebiete/manifest.json`, `make geodaten` schreibt es in der Entwicklung nach `daten/geodaten/schutzgebiete/manifest.json`, `--manifest` wählt einen anderen Ort.

| Kategorie | Bedeutung | Ebene im WFS |
|---|---|---|
| `NSG` | Naturschutzgebiet | `bfn_sch_Schutzgebiet:Naturschutzgebiete` |
| `FFH` | FFH-Gebiet | `bfn_sch_Schutzgebiet:Fauna_Flora_Habitat_Gebiete` |
| `VSG` | Vogelschutzgebiet | `bfn_sch_Schutzgebiet:Vogelschutzgebiete` |
| `NLP` | Nationalpark | `bfn_sch_Schutzgebiet:Nationalparke` |
| `BR` | Biosphärenreservat | `bfn_sch_Schutzgebiet:Biosphaerenreservate` |
| `LSG` | Landschaftsschutzgebiet | `bfn_sch_Schutzgebiet:Landschaftsschutzgebiete` |

Die Ebenennamen folgen der öffentlichen Beschreibung des Dienstes. Aus der Entwicklungsumgebung heraus antwortete der Dienst mit „Zugriff verweigert“, deshalb ist der Import nur gegen eine nachgebaute Antwort geprüft (`app/tests/daten/bfn/`). Weichen die Namen ab, lassen sie sich beim Aufruf überschreiben, etwa `feldblick geodaten schutzgebiete --ebene NSG=arbeitsbereich:Ebene`. Liefert der Dienst Koordinaten in der Folge Breite, Länge, erkennt der Import das an den Wertebereichen für Deutschland und tauscht die Achsen.

Am Ort zählen alle Gebiete, die den Ort enthalten, bei Probeflächen alle, die die Fläche schneiden. Das nächste Gebiet ist das mit dem kleinsten Abstand in der UTM-Zone des Ortes unter den zehn nächsten Kandidaten des räumlichen Index. Der Test legt ein Gebiet in UTM genau 1000 m östlich des Ortes an und erwartet 1000,0 m. Jede Angabe trägt `"angabe": "laut BfN"`. Feldblick bewertet keinen Schutzstatus selbst.

`GET /api/v1/protected-areas?bbox=west,süd,ost,nord` liefert vereinfachte Umrisse für die Karte als GeoJSON (RFC 7946) mit Quellenangabe, höchstens 2 Grad Kantenlänge und 2.000 Gebiete je Abfrage.

## Lebensraumvorschlag aus dem Foto

Für Schrägaufnahmen und Landschaftsfotos stuft SigLIP 2 (Analyseart `habitat`, CPU) das Foto per Zero-Shot in sieben Lebensraumtypen ein: Grünland, Acker, Blühstreifen, Saum und Hecke, Wald, Feuchtgebiet und Siedlung. Die Beschreibungen je Typ stehen in Deutsch und Englisch im Abschnitt `habitat` von `config/analysewege.yaml` und gehen mit dem Auftrag an den Worker. Der Vorschlag ist eine Verteilung über alle Typen, gekennzeichnet als automatisch erstellt, mit Modell, Revision, Startwert, Codeversion und Beschreibungssatz.

Der Kontext einer Probefläche nimmt das Mittel der Vorschläge ihrer Fotos.

## Abgleich und Widerspruch

`config/analysewege.yaml` legt fest, welche Lebensraumtypen zu einer Klasse der Landbedeckung passen, etwa Grünland, Blühstreifen sowie Saum und Hecke zur Klasse Grünland. Gezählt werden die Klasse am Ort und jede Klasse mit mindestens `min_share` (Standard 20 Prozent) der Fläche im Umkreis.

| Status | Bedeutung |
|---|---|
| `uebereinstimmung` | Der wahrscheinlichste Typ passt zu einer gezählten Klasse. |
| `widerspruch` | Er passt zu keiner. Der Kontext enthält beide Angaben und einen Satz in `conflict`. |
| `nicht_beurteilt` | Die Wahrscheinlichkeit liegt unter `min_confidence` (Standard 0,4). |

Feldblick wählt bei einem Widerspruch keine der beiden Angaben aus. Ein Blühstreifen von 6 m Breite ist in Daten mit 10 m Auflösung oft Acker, ein Feldgehölz oft Grünland. Die Ansicht zeigt beide Angaben nebeneinander, die Entscheidung liegt bei den Fachleuten.

## Höhe und CLC5

Eine Höhe wird nicht erhoben, `elevation` steht im Kontext mit dem Status `nicht_erhoben`. Ein frei nutzbares Höhenmodell, das sich wie WorldCover über Bereichsabfragen lesen lässt, liegt nicht unter einer der zugelassenen Lizenzen vor. Copernicus DEM steht unter einer eigenen Lizenz, die Höhenmodelle des BKG und der Länder gibt es überwiegend als Downloads ganzer Kacheln. Der optionale Import von CLC5-2018 des BKG ist ebenfalls nicht umgesetzt. Beides steht mit Begründung in `docs/entscheidungen.md`.

## Prüfung

| Prüfung | Stand |
|---|---|
| Lesen über Bereichsabfragen, Zusammensetzung, Zwischenspeicher, Offline-Betrieb | gegen eine kleine GeoTIFF-Testdatei mit internen Kacheln geprüft (`app/tests/test_geodaten.py`) |
| Lesen der echten WorldCover-Dateien | mit dem echten Dienst geprüft, siehe unten |
| Schutzgebietsimport | gegen eine nachgebaute WFS-Antwort geprüft, nicht gegen den Dienst |
| Abstände und Flächen in UTM | mit bekanntem Ergebnis geprüft |
| Lebensraumvorschlag | gegen den Simulator geprüft, Güte auf echten Fotos nicht geprüft |

## Messung mit dem echten Dienst

`uv run --package feldblick python tools/messungen/landbedeckung.py` liest die Landbedeckung an zwei Orten der Kachel `N51E012` (36.000 × 36.000 Pixel, interne Kacheln von 1024 Pixeln, Deflate), zuerst vom Dienst und dann aus dem Zwischenspeicher. Gemessen am 01.12.2026 in der Entwicklungsumgebung (4 vCPU, ohne GPU), mit einer Wegwerf-Datenbank:

| Ort | Abruf | Anfragen | Bytes | Zeit | Klasse am Ort | Anteile im Umkreis von 250 m |
|---|---|---:|---:|---:|---|---|
| Ackerflur westlich von Halle (Saale), 51,5700 N 12,0100 E | vom Dienst | 2 | 291.221 | 1,33 s | Ackerland | Ackerland 95,2 %, Baumbestand 4,1 %, Grünland 0,7 % |
| | aus dem Zwischenspeicher | 0 | 0 | 0,01 s | Ackerland | gleich |
| Leipzig, Innenstadt, 51,3397 N 12,3731 E | vom Dienst | 1 | 76.018 | 0,69 s | Bebaute Fläche | Bebaute Fläche 90,7 %, Baumbestand 9,1 %, Grünland 0,1 % |
| | aus dem Zwischenspeicher | 0 | 0 | 0,01 s | Bebaute Fläche | gleich |

Beim ersten Ort kommen Kopf (256 KiB) und eine interne Kachel vom Dienst, beim zweiten Ort nur eine weitere interne Kachel, weil der Kopf schon im Zwischenspeicher liegt. Die Fläche im Umkreis beträgt 195.901 und 196.190 m², π · 250² sind 196.350 m². Die Abweichung entsteht, weil nur Pixel mit Mitte im Umkreis zählen.

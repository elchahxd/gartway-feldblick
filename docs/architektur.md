# Architektur

Dieses Dokument beschreibt die Bausteine von Feldblick und ihre Abläufe. Der Überblick zeigt Bausteine, Hauptabläufe, Belegmodell und externe Dienste als Diagramme. Die folgenden Abschnitte beschreiben jeden Baustein im Einzelnen, das Worker-Protokoll, die GPU-Steuerung und das Datenmodell stehen weiter unten mit eigenen Diagrammen.

## Überblick

### Bausteine

```mermaid
flowchart LR
    subgraph Browser
        UI[Oberfläche React und Vite]
    end
    subgraph Programme
        API[Programme mit API-Schlüssel]
    end
    subgraph Rechner des Betreibers
        APP[Anwendung FastAPI unter /api/v1]
        AW[App-Worker Warteschlange APP]
        DB[(PostgreSQL 16 mit PostGIS und pgvector)]
        FS[(Dateiablage DATA_DIR)]
        CPU[Analyse-Worker CPU]
        LLM[Sprachmodell llama.cpp]
    end
    subgraph GPU nach Bedarf
        GPU[Analyse-Worker GPU]
    end
    EXT[Externe Dienste GBIF, GloBI, EoL, WorldCover, BfN]
    UI -- Sitzung --> APP
    API -- Schlüssel --> APP
    APP --> DB
    APP --> FS
    AW --> DB
    AW --> LLM
    AW --> EXT
    AW -- startet und stoppt --> GPU
    CPU -- Worker-Protokoll --> APP
    GPU -- Worker-Protokoll --> APP
```

Die Anwendung ist die einzige Stelle mit Zugriff auf Datenbank und Dateiablage. Analyse-Worker brauchen nur ihre Adresse und ein Worker-Token und laufen auch in einem anderen Netz. Der App-Worker erledigt die Aufgaben ohne Bildmodell an der Datenbank, also Vorwissen, Kontext, Taxoninformationen, Beschreibung, Export, Löschjob und die Steuerung der GPU. Externe Dienste fragt nur er ab, mit verallgemeinerten Koordinaten und ohne Fotos.

### Vom Upload zum Ergebnis

```mermaid
sequenceDiagram
    actor P as Person
    participant A as Anwendung
    participant D as Datenbank
    participant AW as App-Worker
    participant C as Analyse-Worker CPU
    participant G as GPU-Instanz
    P->>A: Fotos hochladen, einzeln oder als ZIP
    A->>A: Größe, Typ, Pixel und Unschärfe prüfen, Metadaten bereinigen
    A->>D: Foto anlegen, Auftrag Bildzuordnung in CPU
    A-->>P: angenommen, Dublette oder abgelehnt je Datei
    C->>A: Auftrag holen, Bild laden
    C->>A: Verteilung der Aufnahmearten liefern
    A->>D: Ergebnis mit Herkunft, Analyseweg und Folgeaufträge in GPU anlegen
    AW->>D: GPU-Aufträge warten, Budget reicht
    AW->>G: Instanz starten
    A-->>P: Ereignis gpu_startet mit erwarteter Bereitschaft
    G->>A: Aufträge holen, Herzschlag alle 30 Sekunden
    G->>A: Artkandidaten, Zählung oder Strukturkarte liefern
    A->>D: Kalibrierung, Vorhersagemenge, Prüfgründe, Auftrag Vorwissen in APP
    AW->>D: Vorwissen aus GBIF verrechnen, Belege ablegen
    A-->>P: Ereignis fertig, Fotoansicht zeigt das Ergebnis
    G->>A: Leerlauf gemeldet
    AW->>G: Instanz stoppen, Kosten auf die Aufträge verteilen
```

Ohne GPU übernimmt der Analyse-Worker auf der CPU auch die Aufträge der Warteschlange GPU, der Ablauf bleibt sonst gleich. Fehlt das Budget, bleiben GPU-Aufträge mit einem Hinweis in der Warteschlange.

### Begutachtung

```mermaid
sequenceDiagram
    actor F as Fachperson
    actor Z as zweite Fachperson
    participant A as Anwendung
    participant D as Datenbank
    participant AW as App-Worker
    F->>A: Prüfliste eines Projekts
    A->>D: offene Bestimmungen mit Prüfgründen oder aus der Stichprobe
    A-->>F: Fälle nach Priorität
    F->>A: bestätigen, aus der Menge wählen, korrigieren oder verwerfen
    A->>D: Begutachtung mit Kommentar und Audit
    alt Vier-Augen-Prüfung eingeschaltet
        Z->>A: zustimmen oder ablehnen
        A->>D: Bestimmung wird bestätigt oder bleibt offen
    end
    A->>D: Begutachtungs-Prüfsatz und Bestätigungsquote der Stichprobe
    A->>AW: Taxoninformationen für ein neues Taxon anfordern
    F->>A: Markierungen nachbessern, Cluster benennen, Aufnahmeart korrigieren
    A->>D: wirkt sofort, Korrektur der Aufnahmeart legt den neuen Analyseweg an
```

Bestätigte Bestimmungen gelten in Auswertung, Export und Beschreibung als bestätigt. Die Stichprobe sicherer Ergebnisse misst die Genauigkeit im Betrieb, die Kennzahl steht im Reifegrad und in der Seite Qualität.

### Belegmodell

```mermaid
flowchart LR
    EXT[Antwort eines Dienstes] --> CACHE[(external_cache mit Abrufzeit und Prüfsumme)]
    CACHE --> EV[(evidence mit Zitierweise, Lizenz, Adresse und Prüfsumme)]
    ERG[Ergebnisse, Zählungen, Dichte, Kontext] --> PAKET
    EV --> PAKET[Belegpaket mit Marken B1, B2 und festen Sätzen]
    BER[Abschnitte hochgeladener Berichte] --> PAKET
    PAKET --> LLM[Sprachmodell]
    LLM --> SATZ[Sätze mit Belegmarken]
    SATZ --> PRUEF{Prüfung je Satz}
    PAKET --> PRUEF
    PRUEF -- belegt --> SUM[(summary als Version im Entwurf)]
    PRUEF -- nicht belegt --> MARK[entfernt oder markiert]
    SUM --> FREI[Freigabe durch die Projektleitung]
```

Jede Angabe aus einem externen Dienst wird ein Beleg mit Quelle, Abrufzeit, Zitierweise, Lizenz und Prüfsumme. Ergebnisse der Modelle tragen Modell, Revision, Parameter, Startwert und Codeversion. Das Sprachmodell sieht nur das Belegpaket, jeder Satz der Beschreibung muss sich mit Namen und Zahlen auf eine Marke zurückführen lassen. In der Oberfläche löst jede Marke zu Foto, Probefläche oder Beleg auf.

### Externe Dienste

```mermaid
flowchart LR
    AW[App-Worker] --> CL[Client mit Zeitgrenzen, Grenze je Host und Wiederholung]
    CL --> C[(Zwischenspeicher)]
    CL -- Mitte einer Rasterzelle --> GBIF[GBIF Arten, Zählungen, Fundmeldungen, Rote Liste]
    CL -- Taxonname --> GLOBI[GloBI Interaktionen]
    CL -- Taxonname --> EOL[Encyclopedia of Life Artseite]
    CL -- Bereichsabfrage --> WC[ESA WorldCover Landbedeckung]
    CLI[Befehlszeile] -- WFS beim Import --> BFN[BfN Schutzgebiete]
    BR[Browser] -- Kacheln --> BM[Grundkarte nach Wahl des Betreibers]
    BR -- Kacheln außerhalb ihres Gebiets, nur nach Freigabe --> BW[Zweite Grundkarte]
```

Freigegeben sind nur diese Hosts. Die Schutzgebiete importiert `feldblick geodaten schutzgebiete` einmalig in die Datenbank. Fotos verlassen den Rechner nie, Koordinaten nur als Mitte einer Rasterzelle. Im Offline-Betrieb und bei Ausfall antwortet der Zwischenspeicher, eine fehlende Angabe bleibt mit Grund leer. Lizenzen und Quellenangaben stehen in `docs/datenlizenzen.md`, die Verfahren je Dienst in `docs/dienste.md`.

## Bildaufnahme

Fotos kommen über `POST /api/v1/projects/{project_id}/photos` als einzelne Dateien oder ZIP-Archive. Jede Datei durchläuft dieselben Schritte, und jede erhält ein eigenes Ergebnis (`angenommen`, `dublette` oder `abgelehnt` mit Code).

1. Die Datei wird in Blöcken in einen Zwischenordner geschrieben. Überschreitet sie `UPLOAD_MAX_BYTES`, bricht der Schritt mit `datei_zu_gross` ab.
2. Ein ZIP wird Datei für Datei entpackt. Absolute Pfade, `..` und Laufwerksangaben brechen das Archiv ab (`archiv_abgelehnt`). Grenzen gelten für Zahl der Einträge, Größe je Eintrag und das Verhältnis von entpackter zu gepackter Größe. Verschachtelte Archive werden nicht entpackt.
3. Der Inhaltstyp wird an den ersten Bytes erkannt, nicht an Dateiname oder Kopfzeile. Erlaubt sind JPEG, PNG, WebP und TIFF.
4. Breite und Höhe werden vor dem Dekodieren gegen `UPLOAD_MAX_PIXELS` geprüft (`bild_zu_gross`).
5. Aus EXIF und XMP werden nur Aufnahmezeit, Ort, Höhe, Ausrichtung, Kameramodell, Brennweite sowie bei Drohnen Neigung der Kamera und Flughöhe gelesen. Ein Zeitversatz außerhalb der Zeitzonen der Erde gilt als fehlend, eine Aufnahmezeit außerhalb der Jahre 1800 bis 2999 ebenso. Die Datei wird ohne alle anderen Metadaten neu geschrieben und endet mit dem ersten Bild. Bei JPEG bleiben nur die Segmente zum Dekodieren, der Kopf von JFIF, das Farbprofil und die Farbangabe von Adobe, bei PNG und WebP nur die Abschnitte für Bild und Farbe. Vor dem Speichern wird das Ergebnis gegen diese Auswahl geprüft, sonst wird die Datei abgelehnt (E-310).
6. Ablage unter `DATA_DIR/originale/ab/cd/<sha256>`, Vorschaubilder in WebP (320, 1280 und 2560 px) und ab 4096 px Kantenlänge eine Deep-Zoom-Pyramide unter `DATA_DIR/abgeleitet/<sha256>/`. Pfade entstehen nur aus Prüfsummen und festen Namen. Die abgeleiteten Dateien gehören nicht in die Sicherung, `feldblick ableitungen erneuern` schreibt fehlende aus den Originalen neu (E-238).
7. Der Datensatz erhält Lizenz und Urheber aus dem Upload oder den Projekteinstellungen. Ein GeoTIFF liefert Bezugssystem, Bodenauflösung, Umriss und Mittelpunkt. Lassen sich Bezugssystem oder Transformation nicht auswerten, etwa bei einem unbekannten oder benutzerdefinierten Code, wird die Datei mit `georeferenz_ungueltig` abgelehnt (E-314). Ein TIFF wird mit verschachtelten Kanälen abgelegt, mit mehr als 8 Bit je Kanal oder mit Gleitkommazahlen als RGB mit 8 Bit. Vorschau und Analyse lesen diese Datei (E-315, E-332).

Laden zwei Anfragen dieselbe Datei gleichzeitig in dasselbe Projekt, nimmt genau eine sie an, die andere meldet `dublette` mit `duplicate_of`. Die übrigen Dateien beider Anfragen laufen weiter. Warten zwei Anfragen mit mehreren gleichen Dateien in verschiedener Reihenfolge aufeinander, meldet eine von ihnen die betroffene Datei als `gleichzeitig_hochgeladen` (E-311). `feldblick originale bereinigen` schreibt Originale früherer Versionen nach den aktuellen Regeln neu (E-312).

Fehlt der Ort, setzt `PATCH /api/v1/photos/{photo_id}` ihn mit Herkunft (`MAP` oder `DEVICE`) und Genauigkeit in Metern. Der Upload selbst nimmt mit `lat`, `lon` und `location_accuracy_m` einen Ort aus der Ortung des Geräts an, der für jede Datei ohne eigenen Ort mit der Herkunft `DEVICE` gilt (`docs/feldmodus.md`).

## Bildprüfung und Bildzuordnung

Die Regeldatei `config/analysewege.yaml` steuert Bildprüfung, Bildzuordnung und die folgenden Analysen. Ihr Schema steht in `config/analysewege.schema.json` (neu erzeugt mit `make schemata`). Anwendung und App-Worker prüfen die Datei beim Start und verweigern ihn bei einem Fehler mit Exit-Code 2 und einer Meldung je Fundstelle.

- **Bildprüfung.** Beim Upload misst die Anwendung auf einer Graustufenfassung mit höchstens 1024 Pixeln Kantenlänge die Varianz des Laplace-Operators (Unschärfe), den Anteil sehr heller und sehr dunkler Pixel (Über- und Unterbelichtung) und die kurze Bildseite (Auflösung). Befunde stehen mit Messwert und Schwelle in `photo.quality_findings`, zusammen mit `ort_fehlt`. Sie sind Hinweise und ändern weder Priorität noch Analysekette.
- **Bildzuordnung.** Der erste Auftrag jedes Fotos ist `capture_kind` auf der CPU mit Priorität 50. Er trägt die Beschreibungen je Klasse in Deutsch und Englisch, damit das Ergebnis sie nennt. Der Analyse-Worker berechnet mit SigLIP 2 eine Verteilung über Nahaufnahme, Draufsicht, Schrägaufnahme, Landschaft und Luftbild.
- **Hinweise aus Metadaten.** Die Anwendung verrechnet die Modellwerte mit Hinweisen aus GeoTIFF, Neigung der Drohnenkamera, Flughöhe und Brennweite. Jeder zutreffende Hinweis multipliziert die Wahrscheinlichkeiten der genannten Klassen mit einem Faktor. Gespeichert werden Modellwerte, angewandte Hinweise und die kombinierte Verteilung. Die Herkunft ist `MODEL` oder `METADATA`, wenn erst die Hinweise die Entscheidung geändert haben. Unter `min_confidence` erhält das Foto den Hinweis `zuordnung_unsicher`.
- **Analysewege.** Je Klasse legt die Regeldatei die folgenden Analysen fest. Jeder Auftrag der Kette trägt `params.pathway` und `params.generation`. Nach erfolgreichem Abschluss legt die Anwendung die Folgeanalysen (`then`) derselben Generation an, etwa die Vegetationszusammensetzung nach der Strukturanalyse einer Draufsicht.

| Aufnahmeart | Analysen |
|---|---|
| Nahaufnahme | Artbestimmung, Lebensraumkontext |
| Draufsicht | Strukturanalyse mit folgender Zusammensetzung, Blütenzählung, Lebensraumkontext |
| Schrägaufnahme | Blütenzählung, Artbestimmung, Lebensraumvorschlag aus dem Foto, Lebensraumkontext |
| Landschaft | Lebensraumvorschlag aus dem Foto, Lebensraumkontext |
| Luftbild | Kronenerkennung, Strukturanalyse, Lebensraumkontext |

Der Lebensraumkontext aus Landbedeckung und Schutzgebieten am Ort folgt jeder Aufnahmeart. Ein Test vergleicht die Tabelle mit der Regeldatei.

- **Korrektur.** Fachleute setzen die Aufnahmeart mit `PUT /api/v1/photos/{photo_id}/capture-kind`. Offene Aufträge der alten Kette werden abgebrochen, abgeschlossene bleiben als Verlauf. Die Analysen des neuen Wegs entstehen als nächste Generation. Ein später eintreffendes Modellergebnis ändert eine Korrektur nicht. Jede Korrektur steht mit altem und neuem Wert im Audit.

## Artbestimmung

- **Kandidatenliste.** `make kandidaten` baut die Liste „Gefäßpflanzen Deutschland“ aus der GBIF-API: die nach Zahl der Beobachtungen seit 2000 häufigsten Arten der Tracheophyta in Deutschland (Standard 4.000, `KANDIDATEN_GROESSE`), mit Klassifikation aus dem GBIF Backbone und deutschen und englischen Volksnamen. Gleichnamige Arten unter mehreren Schlüsseln werden zu einem Eintrag zusammengeführt (E-219). Liste und Manifest mit Abfrage, Abrufzeit, Prüfsumme und Quellen liegen in `daten/kandidaten/gefaesspflanzen-de/`. `feldblick kandidaten laden` übernimmt sie in `taxon` und `candidate_list` und legt die Fassung für den Worker unter `DATA_DIR/kandidaten/` ab. Der Worker erhält sie wie das Bild über eine signierte Adresse. Listen für Bestäuber, Großpilze und Moose entstehen mit `feldblick kandidaten bauen --gruppe`, welche Liste eine Bestimmung nutzt, regelt `species_lists` in `config/analysewege.yaml` (`docs/artengruppen.md`).
- **Bestimmung.** Der Analyse-Worker vergleicht das Bild oder einen Ausschnitt mit BioCLIP 2, auf dem Worker mit GPU und auf Workern mit `ANALYSE_BEVORZUGT=bioclip-2.5-vith14` mit BioCLIP 2.5 (`docs/modellwahl.md`), mit Texten aus der taxonomischen Kette jeder Art, mit und ohne englischen Volksnamen. Textmerkmale werden je Liste, Modell und Textfassung einmal berechnet und unter `ANALYSE_ZWISCHENSPEICHER` abgelegt. Ergebnis sind die Rohwerte der besten 20 Kandidaten.
- **Unsicherheit.** Die Anwendung bildet mit der Temperatur aus dem Modellregister Wahrscheinlichkeiten, die konforme Vorhersagemenge (LAC, ältere Fassungen APS) zum eingestellten Niveau, gegebenenfalls einen Vorschlag auf Ebene der Gattung oder Familie und die Gründe für die Prüfliste. Verfahren und Grenzen stehen in `docs/unsicherheit.md`. Die Kalibrierung gilt je Modell. Jede neue Kalibrierung ist eine neue Fassung im Modellregister mit Temperatur, Konformitätswerten des Kalibrierteils und Angaben zum Prüfsatz.
- **Schnittstelle.** `GET /api/v1/photos/{photo_id}/species` liefert die aktuellen Vorschläge je Bild und Ausschnitt mit Kandidaten, Menge, Satz zur Abdeckung, Rangstufe und Prüfgründen. `POST /api/v1/photos/{photo_id}/species` fordert eine Bestimmung für das ganze Bild, einen Ausschnitt in Pixeln oder den Rahmen einer Markierung an. `GET /api/v1/candidate-lists` nennt die geladenen Listen.

## Vorwissen aus Standort und Jahreszeit

- **Ablauf.** Hat ein Foto einen Fundort und ist das Vorwissen im Projekt eingeschaltet, legt die Übernahme der Artbestimmung den Auftrag `species_prior` in der Warteschlange `APP` an. Der App-Worker ruft die Zählungen ab, verrechnet sie und schreibt das Ergebnis in denselben Vorschlag. Das Ergebnis allein aus dem Bild bleibt in `candidates_without_prior` und `params.vorwissen.ohne_vorwissen` erhalten. Bis dahin trägt der Vorschlag den Zustand `ausstehend`.
- **Abfragen.** Alle Abfragen an GBIF nutzen nur die Mitte der Rasterzelle (`query_grid_degrees`, Standard 0,05 Grad) und Beobachtungen der letzten 25 Jahre (`prior_years`). Abgefragt werden die Nachweise je Art im Umkreis (`prior_radius_km`, Standard 10 km) und im Umkreis von 50 km, das Bundesland über die Rückwärtsgeokodierung von GBIF mit den Nachweisen dort und für den besten Vorschlag und die Menge (höchstens fünf Arten) die Monatsverteilung in Deutschland. Die Zahlen für Deutschland stammen aus der Kandidatenliste und brauchen kein Netz.
- **Zwischenspeicher.** `feldblick.external.cache` legt jede Antwort je Dienst und Abfrageadresse in `external_cache` ab, mit Abrufzeit, Prüfsumme und Ablauf nach `retention.external_cache_days`. Ist GBIF abgeschaltet oder die Instanz offline, kommen Antworten nur aus dem Speicher, auch abgelaufene. Fehlt eine Antwort, gilt die nächstgröbere Stufe, und der Vorschlag trägt den Hinweis `vorwissen_eingeschraenkt` mit den fehlenden Teilen.
- **Verrechnung.** Die Zählungen werden stufenweise geglättet (Deutschland, Bundesland, Umkreis) und über die Kandidaten normiert. Die Wahrscheinlichkeit mit Vorwissen ist proportional zu p_Bild · p_Vorwissen^w. Gewicht und Konformitätswerte mit Vorwissen bestimmt der Validierungslauf am Kalibrierteil. Bis dahin gilt w = 0,5, und die Menge mit Vorwissen trägt den Hinweis `vorwissen_nicht_kalibriert`.
- **Hinweise.** `kein_nachweis_50km` und `ausserhalb_beobachtungsmonate` (Anteil des Aufnahmemonats unter 2 Prozent bei mindestens 50 Beobachtungen) gelten je Art und nennen sie. `kein_nachweis_50km` entsteht nur, wenn die Art auch im engen Umkreis fehlt, weil der weite Umkreis den engen enthält. Meldet die Antwort für 50 km weniger als die für 10 km, gilt sie als widersprüchlich und fehlt (E-220). `vorwissen_verdraengt_bild` entsteht, wenn das Vorwissen den ersten Kandidaten des Bildes verdrängt (E-215). Betreffen Hinweise den besten Vorschlag, steigt die Prüfpriorität um 0,25 je Hinweis.
- **Belege.** Jede verwendete Antwort wird ein Beleg in `evidence` mit Adresse, Abrufzeit, Zitierweise nach GBIF und den Zählungen der Kandidaten. Die Kennungen stehen in `params.vorwissen.belege`.
- **Schalter.** `PATCH /api/v1/projects/{project_id}` mit `prior_enabled` schaltet das Vorwissen für ein Projekt (Projektleitung). Ein Auftrag rechnet danach die aktuellen Vorschläge des Projekts neu. Ausschnitte für Cluster bleiben ohne Vorwissen (`docs/zusammensetzung.md`).

## Strukturanalyse

- **Worker.** Die Analyseart `structure` ruft die Bibliothek vividRGB (MIT, Fassung 0.1.0) mit DINOv3 ViT-B/16 oder DINOv2 Base als Encoder auf. Verfahren, Parameter, eigene Anpassungen und Grenzen stehen in `docs/strukturanalyse.md`. Auf der CPU läuft sie in einer gekennzeichneten Vorschauqualität.
- **Übernahme.** `feldblick.analysis.structure` legt je Ergebnis `structure_result` mit Encoder, Revision, Parametern, Startwert, Gerät und Laufzeit sowie `structure_cluster` mit Farbe und Flächenanteil an. Der Kennwert der Vielfalt ist der Shannon-Index über die Flächenanteile. Karten ab 1024 Pixel erhalten eine Kachelpyramide, die Clusterkarte verlustfrei.
- **Gemeinsame Projektion.** Eine Projektion wird mit `POST /api/v1/structure/{result_id}/projection` zur Projektion der Erhebung (`structure_projection`). Neue Strukturanalysen der Erhebung tragen dann `projection_id` und erhalten die Datei als Eingabe `projektion`.

## Vegetationszusammensetzung

- **Aufgabe `composition`.** Nach der Strukturanalyse einer Draufsicht wählt der App-Worker repräsentative Ausschnitte je Cluster und legt Artbestimmungen dafür an. Die Übernahme der Artbestimmung aktualisiert die Vorschläge des Clusters.
- **Gemeinsame Cluster.** Die Projektion einer Erhebung trägt die Clusterzentren. Mit `shared_clusters` ordnet der Analyse-Worker Bildpunkte dem nächsten Zentrum zu, statt neu zu clustern.
- **Rechnung beim Abruf.** Zusammensetzung, Bray-Curtis, PCA und Indizes rechnet `feldblick.analysis.composition` bei jedem Abruf aus den aktuellen Benennungen. Verfahren in `docs/zusammensetzung.md`.

## Objekterkennung und Zählung

- **Worker.** Die Analyseart `detection` arbeitet mit OWLv2 oder Grounding DINO in überlappenden Kacheln und führt die Rahmen je Gruppe des Objektsatzes zusammen. Ein Auftrag kann mit `model` ein bestimmtes Modell verlangen, der Worker meldet dafür alle vorhandenen Modelle seiner Analysearten.
- **Übernahme.** `feldblick.analysis.detections` speichert die Markierungen in `detection` und je Gruppe eine Zählung in `count_result` mit Erwartungswert, Intervall, Anzeigeschwelle und Kalibrierung. Korrigierte Zählung und Dichte rechnet die Schnittstelle bei jedem Abruf aus dem aktuellen Stand der Markierungen. Verfahren und Annahmen stehen in `docs/zaehlung.md`.
- **Baumkronen.** Die Analyseart `crowns` bringt Luftbilder mit bekannter Bodenauflösung auf 10 cm und kachelt sie für DeepForest. `feldblick.analysis.crowns` speichert die Kronen als Markierungen mit Polygon im Bezugssystem des Bildes und Geometrie in WGS84, die Fläche als Ellipse im Rahmen und eine Zählung im Objektsatz `kronen`. Kronen je Hektar und Histogramm entstehen beim Abruf aus der Pixelfläche der Georeferenz oder der Angabe von Fachleuten (E-313). Fotoansicht, Karte und Export wählen die Kronen mit derselben Bedingung `in_current_analysis` (E-316).

## Dichte und Hochrechnung

`feldblick.analysis.density` rechnet Dichten je Probefläche, Bootstrap und Poisson-Intervall, Hochrechnung und Korrektur um die Erkennungsleistung ohne Datenbank. Die Route `GET /api/v1/surveys/{id}/density` sammelt die Zählungen und Flächen. Der Abschnitt mit Annahmen kommt aus einer Funktion für alle Ausgaben. Verfahren in `docs/dichte.md`.

## Externe Dienste und Belege

- **Client.** `feldblick.external.client()` setzt User-Agent und Zeitgrenzen, begrenzt Anfragen je Host und wiederholt vorübergehende Fehler. `fetch_json` und `fetch_range` legen Antworten im Zwischenspeicher `external_cache` ab und greifen bei Ausfall, abgeschaltetem Dienst und im Offline-Betrieb auf ihn zurück.
- **Taxoninformationen.** Die App-Aufgabe `taxon_info` fragt GBIF, GloBI und EoL zu einem Taxon ab und schreibt je Dienst eine Zusammenfassung in `taxon_source`.
- **Belege.** `feldblick.evidence` legt jede abgerufene Antwort mit Zitierweise, Lizenz und Prüfsumme in `evidence` ab. Verfahren in `docs/dienste.md`.

## Geodaten und Lebensraumkontext

- **Paket `feldblick.geo`.** `worldcover` liest die Landbedeckung über Bereichsabfragen auf Cloud-optimierte GeoTIFFs, `protected` importiert Schutzgebiete aus dem WFS des BfN nach `protected_area` und sucht Gebiete am Ort und das nächste Gebiet. Abstände und Flächen rechnet das Paket in der UTM-Zone des Ortes. `coverage` kennt das Gebiet, das die Grundkarte abdeckt, voreingestellt den Umriss Deutschlands für basemap.de, und `basemap` die Namensnennung beider Grundkarten und die Herkünfte, die der Browser laden darf. Die Oberfläche liest das Gebiet über `GET /api/v1/interface/basemap-coverage` und prüft den Kartenausschnitt selbst (`web/src/karte/abdeckung.ts`).
- **Aufgabe `habitat_context`.** Der App-Worker legt den Kontext je Foto mit Ort und je Probefläche an, mit Belegen in `evidence`. Ein ausgefallener Dienst lässt die Angabe mit Grund leer.
- **Analyseart `habitat`.** SigLIP 2 stuft Schräg- und Landschaftsfotos in Lebensraumtypen ein. Die Übernahme gleicht den Vorschlag mit der Landbedeckung ab und hält einen Widerspruch fest. Verfahren in `docs/lebensraum.md`.

## Sprachmodell

- **Client.** `feldblick.llm.client.LlmClient` spricht OpenAI-kompatible Endpunkte über httpx an, mit Zeitgrenzen, Begrenzung gleichzeitiger Aufrufe, Prüfung von Kontextlänge und Tokenbudget vor dem Aufruf, Streaming und strukturierter Ausgabe nach JSON-Schema mit genau einem zweiten Versuch.
- **Belegpaket.** `feldblick.llm.belegpaket` setzt Belege als nummerierte Zeilen `[B1]` in einen Block `<belege>`.
- **Laufzeit.** Auf der CPU läuft der llama.cpp-Server mit Qwen3-4B-Instruct-2507 (`deploy/sprachmodell/compose.yml`), in Tests und Demo der Simulator aus `tools/llm-simulator`. Verfahren und Messung in `docs/sprachmodell.md`.

## Begutachtung

- **Paket `feldblick.review`.** `service` übersetzt Aktionen in den neuen Zustand, legt Begutachtungen an, setzt die Vier-Augen-Regel um, schreibt den Begutachtungs-Prüfsatz und rechnet die Bestätigungsquote. Die Korrekturrouten für Markierungen, Cluster und Aufnahmeart legen ebenfalls Begutachtungen an.
- **Routen.** `server/routes/review.py` für Prüfliste, Artbegutachtung, Zweitprüfung, Verlauf, Kennzahl und Taxonsuche. Verfahren in `docs/begutachtung.md`.

## Prüfsätze

- **Paket `feldblick.validation`.** `manifest` beschreibt das einheitliche Format mit JSON-Schema, `licenses` vereinheitlicht Lizenzangaben und weist NC und ND ab, `split` teilt geschichtet auf und erkennt Doppel über den Wahrnehmungs-Hash, `fetch` lädt fortsetzbar und liest einzelne Einträge großer ZIP-Archive über Range-Anfragen. Die Sätze entstehen in `validation/sets/`, `build` ruft sie auf, schreibt Datenblätter und übernimmt Manifeste in die Datenbank.
- **Kommandozeile.** `feldblick pruefsaetze bauen|laden|begutachtung`. Verfahren in `docs/validierung/pruefsaetze.md`.

## Validierungslauf

- **Paket `feldblick.validation`.** `runconfig` beschreibt die Konfiguration mit Version und Grund, `workflows` übersetzt Prüfsatzeinträge in Analyseaufträge mit den Parametern des Betriebs, `run` enthält die App-Aufgaben `validation.run` und `validation.evaluate`, die Übernahme der Ergebnisse und den Takt, der die Auswertung anstößt. `metrics` und `evaluate` rechnen die Kennzahlen, `prior` das Vorwissen ohne Belegzeilen, `report` schreibt Bericht und Diagramme.
- **Weg der Aufträge.** Ein Auftrag mit `params.validierung` holt sein Bild über dieselbe signierte Eingabe wie ein Foto, aber aus dem Verzeichnis der Prüfsätze und ohne Metadaten als Kontext. `jobs.results.accept` übergibt sein Ergebnis an `validation.run.collect` statt an die Übernahme der Analyseart, Folgeanalysen entstehen nicht.
- **Kommandozeile.** `feldblick validierung run|bericht|vergleich|uebernehmen`. Kennzahlen in `docs/validierung/kennzahlen.md`.

## Export

- **Paket `feldblick.export`.** `collect` sammelt Erhebungen, Probeflächen, Fotos, Bestimmungen, Zählungen, Erkennungen, Dichten und Deckung und verallgemeinert Orte. `tables` schreibt CSV und GeoJSON, `dwca` den Ereignis-Kern mit Erweiterungen, `meta.xml` und `eml.xml`. `run` ist die App-Aufgabe `export` und löscht abgelaufene Archive im Takt des App-Workers.
- **Routen.** `server/routes/exports.py`. Verfahren in `docs/export.md`.

## Erhebungen und Probeflächen

- **Paket `feldblick.surveys`.** `sampling` erzeugt Raster und Zufallspläne in UTM mit der eigenen Geometrie aus `geometry`, `assign` ordnet Fotos über PostGIS der Probefläche zu, `rules` hält den Schreibschutz abgeschlossener Erhebungen.
- **Routen.** `server/routes/surveys.py` für Projekte, Mitglieder, Erhebungen, Probeflächen und Zuordnung. Verfahren in `docs/erhebungen.md`.

## Fotoansicht

- **Seite `web/src/pages/Foto.tsx`.** Lädt Foto, Aufträge und Ergebnisse mit TanStack Query und fragt nach, solange Aufträge offen sind. `web/src/foto/Bildbetrachter.tsx` kapselt OpenSeadragon mit Ebenen, Vergleich und Auswahl eines Ausschnitts, `web/src/foto/Ergebnisse.tsx` die Reiter.
- **Belege.** `server/routes/evidence.py` liefert unter `/api/v1/photos/{id}/evidence` die Belege des Fotos, seines Vorwissens und seines Kontexts. Bedienung in `docs/fotoansicht.md`.

## Begutachtung in der Oberfläche

- **Seiten `web/src/pages/Begutachtung.tsx` und `Fall.tsx`.** Prüfliste mit Filtern und Arbeitsansicht mit Art, Markierungen, Clustern und Aufnahmeart. Die Ebenen über dem Foto teilen sich Foto- und Arbeitsansicht über `web/src/foto/schichten.ts`.
- **Einstellungen.** `feldblick.instance_store` legt die fachlichen Einstellungen beim ersten Start an und ändert sie mit Audit, `server/routes/admin_settings.py` bietet sie der Administration an. Verfahren in `docs/begutachtung.md`.

## Ökologische Beschreibung

- **Belegpaket.** `feldblick.summary.package` bildet aus Artbestimmungen, Zählungen, Dichte, Zusammensetzung, Lebensraumkontext, Fundmeldungen und Taxoninformationen nummerierte Sätze in Deutsch und Englisch.
- **Aufgabe `summary`.** Der App-Worker fragt das Sprachmodell je Sprache, `feldblick.summary.check` prüft jeden Satz, das Ergebnis liegt als Version in `summary`. Verfahren in `docs/beschreibung.md`.
- **Berichte als Quelle.** `server/routes/reports.py` nimmt PDF-Dateien der Projektleitung an und legt sie unter `DATA_DIR/berichte/ab/<sha256>` ab. Die Aufgabe `report_index` (`feldblick.reports.index`) gewinnt den Text je Seite in einem Kindprozess (`reports.extract`), bildet Abschnitte (`reports.sections`) und fragt Einbettungen ab. Abschnitte liegen in `report_section` mit Volltextindex und Spalte `vector` von pgvector. `reports.search` verknüpft Volltext und Vektorähnlichkeit, `reports.quotes` macht aus passenden Abschnitten Einträge des Belegpakets. Die Oberfläche steht im Reiter Berichte des Projekts (`web/src/projekt/Berichte.tsx`). Verfahren in `docs/beschreibung.md`.

## Auswertung je Erhebung

- **Seite `web/src/pages/Auswertung.tsx`.** Lädt Artenliste, Dichte, Zusammensetzung und Probeflächen und setzt die Abschnitte aus `web/src/auswertung/` zusammen. Diagramme kapselt `web/src/diagramme/Diagramm.tsx` mit ECharts als SVG. Die Seite wird erst bei Bedarf geladen.
- **Endpunkte.** `server/routes/evaluation.py` liefert die Artenliste der Erhebung und löst Belegmarken einer Beschreibung zu Fotos, Probeflächen und Belegen auf. Die Druckansicht `web/src/pages/Bericht.tsx` liegt außerhalb des Rahmens. Verfahren in `docs/auswertung.md`.

## Betrieb und Verwaltung

- **Seite `web/src/pages/Betrieb.tsx`.** Acht Bereiche unter `/betrieb/{bereich}` aus `web/src/betrieb/`, nur für die Administration und erst bei Bedarf geladen.
- **Endpunkte.** `server/routes/operations.py` (GPU, Kosten, Budget, Dienste, Offline-Betrieb), `operations_jobs.py` (Warteschlangen, Wiederholen, Abbrechen), `operations_models.py` (Modellsperre, Register, Wechsel der Fassung), `operations_system.py` (Systemstatus), `admin_settings.py` (Einstellungen, Logo, Kontrast), `admin_accounts.py` (Konten und alle Schlüssel) und `admin_audit.py` (Protokoll und CSV).
- **Schalter zur Laufzeit.** `feldblick.external.switches` verbindet die Freigabe aus `EXTERNAL_SERVICES` mit den Schaltern der Instanz (`services_off`, `offline`). Zwischenspeicher, Grundkarte und Import der Schutzgebiete fragen nur dort.
- **Löschjob.** `feldblick.retention` löscht nach den Fristen der Instanz und läuft als Takt `aufbewahrung` im App-Worker. `feldblick.svg` bereinigt Logos, `feldblick.colors` prüft den Kontrast der Akzentfarbe. Bedienung in `docs/betrieb.md`.

## Schnittstelle für Programme

- **Beschreibung.** `server/openapi.py` baut OpenAPI 3.1 aus den Routen der Liste in `server/app.py` ohne Worker-Protokoll und ergänzt Anmeldung, Rolle und Recht je Operation, Fehlerschema, 304 und `Idempotency-Key`. `server/routes/reference.py` liefert die Referenz aus `web/referenz.html` mit RapiDoc.
- **Middleware.** `server/idempotency.py` speichert erste Antworten je Absender und Schlüssel in `idempotency_record` und prüft vor jeder Wiederholung die Rechte wie die Route selbst. Antworten mit einmaligem Geheimnis ersetzt sie durch eine Bestätigung ohne Geheimnis (`one_time_secret` in `server/deps.py`), `server/conditional.py` setzt ETags und antwortet mit 304. `server/paging.py` setzt `X-Total-Count` und `Link`.
- **Webhooks.** `feldblick.webhooks` legt bei jedem beendeten Auftrag eines Projekts Zustellungen in `webhook_delivery` an und stellt sie als App-Auftrag `webhook` mit Signatur zu. `jobs.queue.finished` ruft es nach Erfolg, Fehler und Abbruch auf. Ist der Dienst abgeschaltet, stellt die Aufgabe sich mit `worker.Deferred` zurück, `jobs.queue.postpone` gibt den Auftrag ohne gezählten Versuch in die Warteschlange zurück (E-322). Routen in `server/routes/webhooks.py`.
- **Oberfläche.** `web/src/pages/Entwickler.tsx` mit Bausteinen aus `web/src/entwickler/`. Bedienung und Regeln in `docs/schnittstelle.md`.

## Warteschlange und Worker-Protokoll

Aufträge liegen in der Tabelle `job` und durchlaufen die Zustände `QUEUED`, `RUNNING`, `SUCCEEDED`, `FAILED` und `CANCELLED`. Es gibt drei Warteschlangen. `APP` bearbeitet der App-Worker (`python -m feldblick.worker`) direkt an der Datenbank, `CPU` und `GPU` die Analyse-Worker über das Worker-Protokoll.

- **Zuteilung.** `SELECT … FOR UPDATE SKIP LOCKED` wählt den nächsten passenden Auftrag nach Warteschlange, Analyseart und Modell. Eine kleinere Priorität kommt früher an die Reihe, bei gleicher Priorität der ältere Auftrag. Gleichzeitige Worker erhalten nie denselben Auftrag.
- **Lease und Herzschlag.** Ein zugeteilter Auftrag hält einen Lease von 120 Sekunden. Der Worker meldet alle 30 Sekunden einen Herzschlag mit Fortschritt. Läuft der Lease ab, gibt die Anwendung den Auftrag sofort wieder frei. Das zählt als Versuch.
- **Wiederholungen.** Ein wiederholbarer Fehler stellt den Auftrag mit Rückstellung zurück (30, 60, 120 Sekunden bis höchstens 15 Minuten). Nach dem letzten Versuch (Standard drei) oder bei einem nicht wiederholbaren Fehler scheitert er mit Fehlerklasse.
- **Abbruch.** Ein abgebrochener Auftrag nimmt kein Ergebnis mehr an. Der Worker erfährt den Abbruch mit dem nächsten Herzschlag und beendet die Analyse.
- **Idempotenz.** Ein Auftrag mit gleichem `idempotency_key` entsteht nur einmal. Ein Ergebnis wird genau einmal übernommen. Dieselbe Lieferung ein zweites Mal ergibt `bereits_uebernommen`, ein abweichendes Ergebnis den Konflikt `ergebnis_doppelt`. Bricht PostgreSQL die Übernahme wegen einer Verklemmung ab, etwa weil zugleich jemand dasselbe Foto neu bestimmen lässt, wiederholt der Server sie bis zu dreimal. Die hochgeladenen Dateien werden dafür verlinkt und nicht verschoben.
- **Prüfung.** Ergebnisse werden gegen die Schemata in `feldblick_protokoll` geprüft und Dateien am Inhalt erkannt (PNG, WebP, NumPy, JSON), bevor die Übernahmefunktion der Analyseart in die Fachtabellen schreibt. Ein ungültiges Ergebnis des Workers, dem der Auftrag zugeteilt ist, zählt als gescheiterter Versuch und hinterlässt nichts in den Fachtabellen. Ein ungültiges Ergebnis eines anderen Workers, etwa nach abgelaufenem Lease, lässt den Auftrag unverändert.
- **Herkunft.** Jedes Ergebnis trägt Modell, Revision, Parameter, Startwert, Codeversion, Gerät und Laufzeit.
- **Kennzahlen.** Je Auftrag werden Wartezeit bis zum Start, Laufzeit und GPU-Sekunden ausgewiesen.
- **Ereignisse.** `GET /api/v1/jobs/{job_id}/events` und `GET /api/v1/projects/{project_id}/events` senden Server-Sent Events mit den Phasen `wartend` (mit Position), `gpu_startet` (mit erwarteter Bereitschaft aus den letzten Kaltstarts), `laeuft` (mit Fortschritt), `fertig`, `fehler` und `abgebrochen`.

Der Analyse-Worker braucht nur die Adresse der Anwendung und ein Worker-Token. Er kann in einem anderen Netz laufen. Eingaben lädt er über Adressen, die zehn Minuten gültig sind und Auftrag, Datei und Ablaufzeit mit HMAC binden. Den Ablauf hält der Test `test_ablauf_wie_im_sequenzdiagramm` gegen das folgende Diagramm fest.

<!-- worker-ablauf:anfang -->
```mermaid
sequenceDiagram
    participant W as Analyse-Worker
    participant A as Anwendung
    participant D as Datenbank
    W->>A: POST /api/intern/v1/worker/claim
    A->>D: SELECT … FOR UPDATE SKIP LOCKED, Lease setzen
    A-->>W: 200 Auftrag mit signierter Eingabeadresse
    W->>A: GET /api/intern/v1/worker/input/{job_id}/bild
    A-->>W: 200 Bilddatei, Prüfsumme wird verglichen
    loop alle 30 Sekunden
        W->>A: POST /api/intern/v1/worker/jobs/{job_id}/heartbeat
        A->>D: Lease verlängern, Fortschritt speichern
        A-->>W: 200 Lease und Abbruchkennzeichen
    end
    W->>A: POST /api/intern/v1/worker/jobs/{job_id}/result
    A->>D: Schema prüfen, Dateien ablegen, Fachtabellen schreiben
    A-->>W: 200 uebernommen
```
<!-- worker-ablauf:ende -->

Bei einem Fehler meldet der Worker statt des Ergebnisses `POST /api/intern/v1/worker/jobs/{job_id}/failure` mit Fehlerklasse (`eingabe`, `modell`, `speicher`, `zeitueberschreitung`, `abbruch`, `intern`) und der Angabe, ob ein neuer Versuch sinnvoll ist.

## GPU nach Bedarf

Die GPU-Instanz läuft nur, solange GPU-Aufträge anstehen. Die Steuerung ist ein Takt im App-Worker (`feldblick.gpu.ticker`), der höchstens alle 20 Sekunden Bedarf, Zustand der Instanz und Herzschläge der GPU-Worker prüft und jede Entscheidung in `gpu_session` festhält. `GPU_PROVIDER` wählt die Schnittstelle:

| Anbieter | Steuerung |
|---|---|
| `none` | keine. Entweder rechnet der Analyse-Worker die Warteschlange GPU auf der CPU mit, oder ein Worker mit GPU läuft ständig, etwa auf einem eigenen GPU-Server |
| `simulator` | simulierte Instanz mit einstellbarer Startzeit für Tests und Demo |
| `gce` | Compute Engine über die REST-Schnittstelle, Anmeldung mit Dienstkonto (RS256) oder Metadatendienst |
| `scaleway` | Instances-Schnittstelle mit `poweron` und `poweroff` |

```mermaid
stateDiagram-v2
    [*] --> STARTING: GPU-Aufträge warten, Budget reicht
    STARTING --> READY: Instanz läuft (Kaltstart gemessen)
    STARTING --> STOPPING: nach GPU_HEARTBEAT_TIMEOUT_MINUTES nicht bereit
    STARTING --> FAILED: Start abgelehnt
    READY --> STOPPING: Leerlauf gemeldet oder GPU_IDLE_MINUTES ohne Auftrag
    READY --> STOPPING: kein Herzschlag, Höchstlaufzeit oder Budget erreicht
    READY --> STOPPED: Worker hat die Instanz selbst heruntergefahren
    STOPPING --> STOPPED: Instanz steht, Kosten verteilt
    STOPPED --> [*]
    FAILED --> [*]: neuer Versuch frühestens nach 5 Minuten
```

- **Start.** Liegen `GPU`-Aufträge an und läuft keine Sitzung, legt die Steuerung eine Sitzung an und startet die Instanz. Eine Sperre in der Datenbank (`pg_try_advisory_xact_lock`) ordnet die Takte nacheinander, ein eindeutiger Index auf `gpu_session` lässt höchstens eine aktive Sitzung je Anbieter zu. Ein manueller Start in der Administration nutzt denselben Weg.
- **Leerlauf.** Der Worker auf der Instanz holt Aufträge, bis die Warteschlange leer ist. Nach `ANALYSE_LEERLAUF_MINUTEN` ohne Auftrag meldet er `POST /api/intern/v1/worker/idle` und endet, das Startskript `deploy/gpu/instanz-start.sh` fährt die Instanz herunter. Die Steuerung stoppt die Instanz zusätzlich nach `GPU_IDLE_MINUTES` und zwei Minuten Nachfrist ohne Auftrag.
- **Kostenfallen.** Vor jedem Start prüft die Steuerung, ob das Restbudget des Monats eine Sitzung bis zum Leerlaufstopp trägt. Jede Sitzung endet nach `GPU_MAX_SESSION_MINUTES`. Ohne Herzschlag eines GPU-Workers innerhalb von `GPU_HEARTBEAT_TIMEOUT_MINUTES` stoppt sie die Instanz. Erreichen die geschätzten Kosten des Monats das Budget, stoppt sie die Instanz auch während der Arbeit, laufende Aufträge kehren über den Lease in die Warteschlange zurück. Ab 80 Prozent zeigt der Betrieb eine Warnung.
- **Kosten.** Eine Sitzung kostet geschätzt die Dauer von der Startanforderung bis zur Stoppanforderung mal dem Stundenpreis, der beim Start in `GPU_PRICE_EUR_HOUR` stand und an der Sitzung gespeichert ist. Die Kosten verteilen sich anteilig nach GPU-Sekunden auf die Aufträge der Sitzung. Das Budget gilt je Kalendermonat in Europe/Berlin. Eine Sitzung über einen Monatswechsel zählt in jedem Monat mit dem Anteil ihrer Laufzeit in diesem Monat, bei einer laufenden Sitzung bis jetzt. Startfreigabe, Prüfung im Betrieb, Budgetanzeige und Kosten je Monat rechnen gleich (`controller.cost_between`, `controller.month_shares`). Der Verlauf der Sitzungen zeigt jede Sitzung am Tag ihrer Startanforderung in Europe/Berlin, auch wenn der Browser in einer anderen Zeitzone läuft.
- **Wartende Aufträge.** Fehlt die GPU, laufen Analysen der Warteschlange `CPU` weiter. GPU-Aufträge bleiben in der Warteschlange und tragen einen Hinweis mit Code und Text auf Deutsch und Englisch: `gpu_budget`, `gpu_fehler` oder bei `GPU_PROVIDER=none` `gpu_kein_worker`.
- **Betriebsart.** `feldblick.gpu.controller.analysis_mode` leitet aus Anbieter und verbundenen Workern die Betriebsart ab. Mit einem Anbieter heißt sie `bedarf`, sonst `cpu`, wenn jeder verbundene Worker an der Warteschlange GPU eine CPU als Gerät meldet, `dauerhaft`, wenn einer ein anderes Gerät meldet, und `kein_worker` ohne verbundenen Worker. `GET /api/v1/interface/gpu` und `GET /api/v1/operations/gpu` liefern sie im Feld `mode`, die Anzeige im Kopf und der Bereich GPU wählen daraus ihre Wörter (`docs/betrieb.md`, Abschnitt „Anzeige der Analyse“).
- **Betrieb.** `GET /api/v1/operations/gpu` zeigt Anbieter, Betriebsart, Budget, aktive Sitzung, Median des Kaltstarts, Warteschlangen, verbundene GPU-Worker und die letzten Sitzungen. `POST /api/v1/operations/gpu/start` und `/stop` starten und stoppen von Hand, beides steht im Audit. Die Administration kann das Monatsbudget in den Einstellungen der Instanz überschreiben (`docs/betrieb.md`).

## Datenmodell

Bezeichner sind englisch, `docs/glossar.md` ordnet sie den deutschen Begriffen zu. Räumliche Spalten liegen in WGS84 (EPSG:4326) und haben einen GiST-Index. Flächen und Abstände rechnet die Datenbank in ETRS89/UTM 32N (EPSG:25832), etwa `ST_Area(ST_Transform(geom, 25832))`. Zeitpunkte werden als `timestamptz` in UTC gespeichert und in Europe/Berlin angezeigt.

`audit_event` ist unveränderlich. Ein Trigger bricht jedes `UPDATE`, `DELETE` und `TRUNCATE` mit der Meldung „audit_event ist unveränderlich“ ab.

Das Diagramm entsteht aus dem Datenmodell mit `uv run python tools/dokumente/er_diagramm.py`.

<!-- er-diagramm:anfang -->
```mermaid
erDiagram
    account {
        uuid id PK
        string email
        string display_name
        string password_hash
        boolean active
        string language
        datetime created_at
        datetime last_login_at
    }
    account_role {
        uuid account_id PK
        enum role PK
    }
    alert_state {
        string key PK
        string code
        boolean active
        datetime first_at
        datetime last_seen_at
        datetime notified_at
        datetime resolved_at
        jsonb details
    }
    api_key {
        uuid id PK
        uuid account_id FK
        string name
        string prefix
        string key_hash
        jsonb scopes
        jsonb project_ids
        integer rate_limit_per_minute
        datetime expires_at
        datetime revoked_at
        datetime last_used_at
        datetime created_at
    }
    audit_event {
        biginteger id PK
        datetime at
        uuid actor_id
        string actor_label
        string action
        string object_type
        string object_id
        jsonb before
        jsonb after
        string request_id
    }
    candidate_list {
        uuid id PK
        string slug
        string name
        string group
        jsonb query
        datetime retrieved_at
        integer size
        string manifest_sha256
        datetime created_at
    }
    candidate_list_taxon {
        uuid list_id PK
        biginteger taxon_id PK
        integer position
        biginteger occurrence_count
    }
    count_result {
        uuid id PK
        uuid photo_id FK
        uuid job_id FK
        string object_set
        string group_name
        enum kind
        string model
        string model_revision
        jsonb params
        integer seed
        string code_version
        integer detections
        float expected
        integer lower
        integer upper
        float level
        string method
        float display_threshold
        integer above_threshold
        boolean calibrated
        boolean current
        datetime created_at
    }
    dataset {
        uuid id PK
        string slug
        string name
        enum kind
        string version
        uuid project_id FK
        string manifest_path
        string manifest_sha256
        string datasheet_path
        integer item_count
        jsonb licenses
        datetime created_at
    }
    dataset_item {
        uuid id PK
        uuid dataset_id FK
        string external_id
        string source
        string media_url
        string sha256
        string license
        string creator
        string source_dataset
        jsonb labels
        enum split
        string duplicate_group
        uuid photo_id FK
    }
    detection {
        uuid id PK
        uuid photo_id FK
        uuid job_id FK
        enum kind
        string label
        string object_set
        string group_name
        float score
        float probability
        jsonb bbox
        jsonb polygon
        geometry geom
        float area_m2
        enum origin
        enum status
        string model
        string model_revision
        uuid created_by FK
        datetime created_at
    }
    detection_template {
        uuid id PK
        uuid project_id FK
        string name
        jsonb examples
        float min_score
        float display_threshold
        uuid created_by FK
        datetime created_at
    }
    evidence {
        uuid id PK
        enum kind
        string source
        string title
        text citation
        string license
        string url
        datetime retrieved_at
        jsonb content
        string sha256
        uuid project_id FK
        uuid photo_id FK
        datetime created_at
    }
    external_cache {
        string key PK
        string service
        string url
        integer status_code
        jsonb content
        string sha256
        datetime retrieved_at
        datetime expires_at
    }
    gpu_session {
        uuid id PK
        string provider
        string instance
        enum state
        string reason
        uuid requested_by FK
        datetime requested_at
        datetime ready_at
        datetime stopped_at
        string stop_reason
        datetime last_heartbeat_at
        datetime last_job_at
        float price_eur_hour
        float cost_eur
    }
    habitat_context {
        uuid id PK
        uuid photo_id FK
        uuid plot_id FK
        string landcover_class
        jsonb landcover_composition
        jsonb protected_areas
        jsonb nearest_protected_area
        float elevation_m
        jsonb habitat_suggestion
        string conflict
        jsonb evidence_ids
        boolean current
        datetime created_at
    }
    idempotency_record {
        string owner_hash PK
        string key PK
        string method
        string path
        string state
        string body_sha256
        integer status_code
        jsonb headers
        largebinary body
        jsonb project_ids
        boolean secret_withheld
        datetime created_at
    }
    instance_settings {
        integer id PK
        jsonb values
        datetime updated_at
        uuid updated_by FK
    }
    job {
        uuid id PK
        enum queue
        string kind
        jsonb params
        integer priority
        enum status
        integer attempts
        integer max_attempts
        datetime run_after
        datetime lease_until
        datetime heartbeat_at
        string worker_id
        float progress
        integer seed
        jsonb model_versions
        string code_version
        uuid photo_id FK
        uuid project_id FK
        uuid parent_id FK
        string idempotency_key
        string result_digest
        jsonb result
        string error_class
        string error_message
        uuid created_by FK
        datetime created_at
        datetime started_at
        datetime finished_at
        datetime updated_at
        float gpu_seconds
        float cost_eur
    }
    login_attempt {
        biginteger id PK
        string key_hash
        boolean success
        datetime attempted_at
    }
    model_registry {
        uuid id PK
        string task
        string name
        string source
        string revision
        string license
        jsonb files
        jsonb config
        integer config_version
        string reason
        boolean active
        datetime created_at
    }
    photo {
        uuid id PK
        uuid project_id FK
        uuid survey_id FK
        uuid plot_id FK
        enum plot_source
        string plot_note
        string sha256
        string storage_key
        string file_name
        string media_type
        integer width
        integer height
        biginteger size_bytes
        jsonb exif
        datetime captured_at
        geometry location
        enum location_source
        float location_accuracy_m
        float altitude_m
        enum capture_kind
        float capture_kind_confidence
        enum capture_kind_source
        jsonb capture_kind_scores
        jsonb quality_findings
        string license
        string creator
        string source_url
        string phash
        enum status
        jsonb geo
        geometry footprint
        boolean has_tiles
        uuid uploaded_by FK
        datetime created_at
    }
    plot {
        uuid id PK
        uuid survey_id FK
        string code
        geometry geom
        float area_m2
        enum origin
        datetime created_at
    }
    project {
        uuid id PK
        string name
        text description
        string default_license
        string default_creator
        boolean prior_enabled
        uuid candidate_list_id FK
        jsonb settings
        uuid created_by FK
        datetime created_at
        boolean archived
    }
    project_member {
        uuid project_id PK
        uuid account_id PK
        datetime added_at
    }
    protected_area {
        uuid id PK
        string source
        string category
        string source_id
        string name
        geometry geom
        jsonb properties
        datetime imported_at
    }
    report {
        uuid id PK
        uuid project_id FK
        string title
        string origin
        string rights
        string file_name
        string sha256
        biginteger size_bytes
        enum status
        string error_code
        integer pages
        integer sections
        string embedding_model
        uuid job_id FK
        uuid uploaded_by FK
        datetime created_at
        datetime processed_at
    }
    report_section {
        uuid id PK
        uuid report_id FK
        integer position
        integer page
        text content
        tsvector search
        vector embedding
    }
    review {
        uuid id PK
        uuid project_id FK
        uuid photo_id FK
        enum target
        uuid target_id
        string action
        jsonb before
        jsonb after
        text comment
        jsonb model_snapshot
        boolean random_sample
        uuid reviewer_id FK
        uuid second_reviewer_id FK
        datetime second_at
        enum status
        datetime created_at
    }
    sensitive_taxon {
        uuid id PK
        biginteger taxon_id FK
        string origin
        string source
        string license
        string note
        uuid created_by FK
        datetime created_at
    }
    session {
        string id_hash PK
        uuid account_id FK
        datetime created_at
        datetime last_seen_at
        datetime expires_at
    }
    species_prediction {
        uuid id PK
        uuid photo_id FK
        uuid job_id FK
        jsonb region
        uuid candidate_list_id FK
        string model
        string model_revision
        jsonb params
        integer seed
        string code_version
        jsonb candidates
        jsonb candidates_without_prior
        jsonb prediction_set
        float set_level
        float temperature
        boolean prior_used
        float prior_weight
        biginteger top_taxon_id FK
        float top_probability
        jsonb higher_rank
        jsonb hints
        boolean needs_review
        jsonb review_reasons
        float review_priority
        boolean random_sample
        enum status
        biginteger final_taxon_id FK
        string final_rank
        boolean current
        datetime created_at
    }
    structure_cluster {
        uuid id PK
        uuid result_id FK
        integer index
        string color
        float area_fraction
        jsonb suggestions
        string label
        biginteger label_taxon_id FK
        uuid named_by FK
        datetime named_at
    }
    structure_projection {
        uuid id PK
        uuid survey_id FK
        string encoder
        jsonb params
        string file_key
        uuid source_photo_id FK
        datetime created_at
    }
    structure_result {
        uuid id PK
        uuid photo_id FK
        uuid job_id FK
        uuid projection_id FK
        string encoder
        string encoder_revision
        jsonb params
        integer seed
        string code_version
        string quality
        string device
        float runtime_seconds
        jsonb files
        float diversity_index
        boolean current
        datetime created_at
    }
    summary {
        uuid id PK
        enum scope
        uuid scope_id
        string language
        integer version
        text body
        jsonb sentences
        jsonb evidence_package
        jsonb check_report
        string prompt_version
        string model
        boolean generated
        boolean edited
        enum status
        uuid created_by FK
        uuid released_by FK
        datetime released_at
        datetime created_at
    }
    survey {
        uuid id PK
        uuid project_id FK
        string name
        text description
        date start_date
        date end_date
        geometry area
        enum method
        enum sampling_design
        float plot_size_m2
        float total_area_m2
        jsonb observers
        jsonb protocol
        jsonb sampling_plan
        enum status
        datetime created_at
    }
    survey_share {
        uuid id PK
        uuid survey_id FK
        string token_hash
        uuid created_by FK
        datetime created_at
        datetime revoked_at
    }
    taxon {
        biginteger id PK
        biginteger gbif_key
        string scientific_name
        string canonical_name
        string rank
        string kingdom
        string phylum
        string class_name
        string order_name
        string family
        string genus
        string name_de
        string name_en
        string iucn_category
        boolean sensitive
        datetime updated_at
    }
    taxon_source {
        uuid id PK
        biginteger taxon_id FK
        string service
        string status
        jsonb summary
        jsonb evidence_ids
        datetime retrieved_at
        datetime updated_at
    }
    trl_assessment {
        uuid id PK
        string workflow
        integer level
        text rationale
        jsonb evidence
        jsonb missing
        jsonb risks
        datetime assessed_at
        integer version
    }
    validation_result {
        uuid id PK
        uuid run_id FK
        uuid item_id FK
        string external_id
        jsonb expected
        jsonb predicted
        boolean correct
        float runtime_ms
    }
    validation_run {
        uuid id PK
        uuid dataset_id FK
        string workflow
        jsonb config
        string config_version
        enum status
        boolean simulator
        jsonb hardware
        string code_version
        jsonb metrics
        string report_path
        float progress
        uuid job_id FK
        uuid created_by FK
        datetime started_at
        datetime finished_at
        datetime created_at
        jsonb context
    }
    webhook {
        uuid id PK
        uuid account_id FK
        uuid project_id FK
        string url
        jsonb events
        boolean active
        datetime created_at
    }
    webhook_delivery {
        uuid id PK
        uuid webhook_id FK
        string event
        jsonb payload
        integer attempts
        integer status_code
        string error
        integer duration_ms
        datetime delivered_at
        datetime created_at
    }
    worker {
        string id PK
        jsonb queues
        jsonb capabilities
        string device
        string code_version
        datetime first_seen_at
        datetime last_seen_at
        datetime idle_reported_at
    }
    account ||--o{ account_role : "account_id"
    account ||--o{ api_key : "account_id"
    account ||--o{ detection : "created_by"
    account ||--o{ detection_template : "created_by"
    account ||--o{ gpu_session : "requested_by"
    account ||--o{ instance_settings : "updated_by"
    account ||--o{ job : "created_by"
    account ||--o{ photo : "uploaded_by"
    account ||--o{ project : "created_by"
    account ||--o{ project_member : "account_id"
    account ||--o{ report : "uploaded_by"
    account ||--o{ review : "reviewer_id"
    account ||--o{ review : "second_reviewer_id"
    account ||--o{ sensitive_taxon : "created_by"
    account ||--o{ session : "account_id"
    account ||--o{ structure_cluster : "named_by"
    account ||--o{ summary : "created_by"
    account ||--o{ summary : "released_by"
    account ||--o{ survey_share : "created_by"
    account ||--o{ validation_run : "created_by"
    account ||--o{ webhook : "account_id"
    candidate_list ||--o{ candidate_list_taxon : "list_id"
    candidate_list ||--o{ project : "candidate_list_id"
    candidate_list ||--o{ species_prediction : "candidate_list_id"
    dataset ||--o{ dataset_item : "dataset_id"
    dataset ||--o{ validation_run : "dataset_id"
    dataset_item ||--o{ validation_result : "item_id"
    job ||--o{ count_result : "job_id"
    job ||--o{ detection : "job_id"
    job ||--o{ job : "parent_id"
    job ||--o{ report : "job_id"
    job ||--o{ species_prediction : "job_id"
    job ||--o{ structure_result : "job_id"
    job ||--o{ validation_run : "job_id"
    photo ||--o{ count_result : "photo_id"
    photo ||--o{ dataset_item : "photo_id"
    photo ||--o{ detection : "photo_id"
    photo ||--o{ evidence : "photo_id"
    photo ||--o{ habitat_context : "photo_id"
    photo ||--o{ job : "photo_id"
    photo ||--o{ review : "photo_id"
    photo ||--o{ species_prediction : "photo_id"
    photo ||--o{ structure_projection : "source_photo_id"
    photo ||--o{ structure_result : "photo_id"
    plot ||--o{ habitat_context : "plot_id"
    plot ||--o{ photo : "plot_id"
    project ||--o{ dataset : "project_id"
    project ||--o{ detection_template : "project_id"
    project ||--o{ evidence : "project_id"
    project ||--o{ job : "project_id"
    project ||--o{ photo : "project_id"
    project ||--o{ project_member : "project_id"
    project ||--o{ report : "project_id"
    project ||--o{ review : "project_id"
    project ||--o{ survey : "project_id"
    project ||--o{ webhook : "project_id"
    report ||--o{ report_section : "report_id"
    structure_projection ||--o{ structure_result : "projection_id"
    structure_result ||--o{ structure_cluster : "result_id"
    survey ||--o{ photo : "survey_id"
    survey ||--o{ plot : "survey_id"
    survey ||--o{ structure_projection : "survey_id"
    survey ||--o{ survey_share : "survey_id"
    taxon ||--o{ candidate_list_taxon : "taxon_id"
    taxon ||--o{ sensitive_taxon : "taxon_id"
    taxon ||--o{ species_prediction : "final_taxon_id"
    taxon ||--o{ species_prediction : "top_taxon_id"
    taxon ||--o{ structure_cluster : "label_taxon_id"
    taxon ||--o{ taxon_source : "taxon_id"
    validation_run ||--o{ validation_result : "run_id"
    webhook ||--o{ webhook_delivery : "webhook_id"
```
<!-- er-diagramm:ende -->

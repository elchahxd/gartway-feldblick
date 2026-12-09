# Changelog

Alle Änderungen, die Nutzende oder den Betrieb betreffen. Die Versionen folgen SemVer, der Ablauf eines Releases steht in `docs/wartung-und-releases.md`.

## 0.1.2 (09.12.2026)

Fehlerbehebung der Oberfläche nach dem ersten Betrieb der öffentlichen Demo. Keine Migration, das Schema bleibt wie in 0.1.1. Ein Rückfall auf 0.1.1 braucht keine Sicherung.

### Behoben

- Die Anmeldeseite füllt in jeder Fenstergröße genau das Fenster, mit und ohne Hinweisband. Die Zeichnung des Stichprobenplans wird nicht mehr abgeschnitten, der Erklärtext bleibt sichtbar, bei geringer Höhe rollt nur die Formularspalte.
- Liegt der Ausschnitt einer Karte ganz oder teilweise außerhalb des Gebiets der Grundkarte, nennt ein Hinweis in der Karte den Grund statt einer leeren Fläche. Das Gebiet ist für basemap.de voreingestellt und über `BASEMAP_COVERAGE` einstellbar.
- Fotos mit derselben Koordinate liegen auf keiner Zoomstufe mehr unbemerkt übereinander. Ein Bündel, das sich durch Zoomen nicht teilen lässt, öffnet eine Auswahl seiner Fotos mit Vorschaubild, Name und Status, ganz mit der Tastatur bedienbar.
- Ein Foto mit verallgemeinertem oder grobem Ort zeigt beim Auswählen seinen Unsicherheitskreis und in Seitenleiste und Fotoansicht einen Hinweis mit dem tatsächlichen Halbmesser, ab 100 m.
- Ohne GPU nennt die Kopfzeile den tatsächlichen Zustand, etwa „Analyse auf der CPU, 27 Aufträge warten“. Die Ansicht Betrieb zeigt im Bereich GPU dieselbe Betriebsart und dieselbe Zahl wartender Aufträge wie die Kopfzeile und die Tabelle der Warteschlangen.
- `make demo` meldet auf einem Rechner ohne vorhandene Abbilder keinen Fehler mehr beim Versuch, die selbst gebauten Abbilder aus dem Netz zu holen. Alle Dienste mit eigenem Abbild tragen `pull_policy: never`.

### Geändert

- Zweite, frei wählbare Grundkarte für Gebiete außerhalb der ersten, voreingestellt basemap.world des BKG. Sie ist voreingestellt aus und wird über den Dienst `basemap_world` in `EXTERNAL_SERVICES` freigegeben. Die Demo schaltet sie ein. Was der Browser dabei sendet, steht in `docs/datenlizenzen.md` und im Betriebshandbuch.
- Georeferenzierte Luftbilder erscheinen auf der Karte der Erhebung mit Umriss und Vorschau in einer eigenen, zuschaltbaren Ebene.
- Die Schnittstelle nennt das Gebiet der Grundkarte unter `GET /api/v1/interface/basemap-coverage`, die Kartenansicht je Foto `location_accuracy_m` und `location_source` und je Erhebung die Umrisse der Luftbilder.
- Die Warteschlange heißt in Oberfläche und Dokumentation einheitlich „Warteschlange GPU“.

## 0.1.1 (07.12.2026)

Fehlerbehebung mit Sicherheitsanteil. Die Migrationen 0008 bis 0011 erweitern das Schema und rechnen gespeicherte Werte nach oder bereinigen sie. Nach dem Update sind die Handgriffe unter Sicherheit zu prüfen.

### Behoben

- `deploy/probe.sh`, `make demo`, `make demo-ende`, `make demo-loeschen` und `make e2e-container` nennen ihr Compose-Projekt in jedem Befehl. Ein gesetztes `COMPOSE_PROJECT_NAME` lenkt sie nicht mehr auf eine laufende Instanz um.
- `deploy/probe.sh` arbeitet nur in einem leeren oder neuen Verzeichnis und entfernt am Ende nur, was die Probe angelegt hat.
- `deploy/update.sh` verlangt für einen neuen Commit eine eigene Version, damit die Abbilder der laufenden Version für den Rückfall erhalten bleiben.
- Schritt 5 für Google Cloud bricht ab, wenn das Worker-Token fehlt, statt ein leeres Geheimnis anzulegen, und ergänzt bei einem zweiten Lauf eine neue Version. Der Trockenlauf von Schritt 4 nennt eine bleibende Datei für die `.env`, die Anleitung die richtigen Skripte und Variablen.
- Caddy und nginx lassen Uploads bis `UPLOAD_MAX_BYTES` samt Formular durch (201 MiB). Die nginx-Vorlage ist mit nginx 1.22, 1.24 und 1.27 geprüft.
- Neu angelegte Dateien mit Geheimnissen sind auch unter einer strengen umask für die Gruppe lesbar.
- `make e2e-container` räumt auch nach einem gescheiterten Test auf und meldet den Fehlschlag.
- Bricht ein Upload mit Idempotenzschlüssel ab oder endet der Server während der Bearbeitung, lässt sich die Anfrage mit demselben Schlüssel erneut senden. Der Feldmodus lädt eine abgebrochene Aufnahme beim nächsten Versuch vollständig hoch.
- Eine Wiederholung mit Idempotenzschlüssel vergleicht bei Routen, die keinen Inhalt lesen, nur Methode und Pfad.
- Die Web-Anwendung schreibt mit `feldblick start` und `feldblick server` ihr Protokoll mit einer Zeile je Anfrage und deren Kennung.
- Zahlen von Tokens wie `tokens` und `max_new_tokens` stehen ungeschwärzt im Protokoll.
- Ein Foto, das nach einer Freigabe in die Erhebung kommt oder seine interne Lizenz verliert, erscheint nach der Erkennung von Personen und Kennzeichen in der bestehenden Leseansicht. Gleichzeitige Freigaben teilen sich den Auftrag.
- Ein Zeitversatz außerhalb der Zeitzonen der Erde in den EXIF-Angaben gilt als fehlend, das Foto wird angenommen. Dasselbe gilt für eine Aufnahmezeit außerhalb der Jahre 1800 bis 2999.
- Gleichzeitige Uploads derselben Datei ergeben eine Annahme und eine Dublette mit Verweis auf das angenommene Foto. Die übrigen Dateien der Anfragen laufen weiter.
- Bildfläche, Kronenflächen und Kronen je Hektar stimmen für GeoTIFFs in geografischen Bezugssystemen wie EPSG:4326, in Web Mercator und mit rechteckigen oder gedrehten Pixeln. Das Update rechnet gespeicherte Bodenauflösung und Kronenflächen neu.
- Ein GeoTIFF, dessen Georeferenz sich nicht auswerten lässt, wird mit `georeferenz_ungueltig` und einem Hinweis abgelehnt. Die übrigen Dateien des Uploads laufen weiter.
- TIFFs mit getrennt gespeicherten Farbkanälen behalten ihre Farben für die Analyse. Paletten, CMYK und invertierte Graustufen zeigt die Vorschau in denselben Farben wie die Analyse.
- TIFFs mit mehr als 8 Bit je Kanal oder mit Gleitkommazahlen werden als RGB mit 8 Bit gespeichert, gestreckt zwischen dem 1. und 99. Perzentil. Vorschau und Analyse sehen dieselben Werte, Bilder mit Gleitkommazahlen lassen sich auswerten.
- Karte der Erhebung und Erhebungsexport zeigen nach einer erneuten Kronenanalyse dieselben Kronen wie das Foto, ohne die der ersetzten Analyse.
- Manifest und Schnittstelle nennen bei CSV-Exporten die Zahl der Datensätze, auch wenn eine Zelle einen Zeilenumbruch enthält.
- Zeitpunkte und Tage im Export stehen in der Ortszeit der Instanz mit Versatz. Eine Aufnahme kurz nach Mitternacht fällt im Darwin Core Archive nicht mehr auf den Vortag.
- Fotos mit derselben abgelegten Datei stehen einmal im Export-Archiv statt mit doppeltem Namen.
- Ein abgebrochener Export hinterlässt keine unfertige Datei, ältere Reste löscht die Aufbewahrung.
- `tools/modelle/sperre_schreiben.py --abgleich` lässt die Modellsperre bei einer Abweichung von Hugging Face unverändert und endet mit Fehler.
- Webhook-Zustellungen warten bei abgeschaltetem Dienst oder im Offline-Betrieb bis zu sieben Tage, statt nach fünf Versuchen verloren zu gehen.
- Ein verspätetes, ungültiges Ergebnis eines Workers lässt den Auftrag eines anderen Workers unverändert.
- Eine im Feldmodus verworfene Aufnahme wird nicht mehr hochgeladen, auch wenn ihr Upload schon lief, die Seite verlassen wurde oder ein zweites Fenster offen ist. Verwerfen bricht eine laufende Übertragung ab.
- Die Warteschlange des Feldmodus läuft weiter, wenn die Prüfung der Sitzung keine Antwort erhält, und „Jetzt senden“ wirkt dann sofort.
- Nach einer abgelaufenen Sitzung und neuer Anmeldung wiederholt der Feldmodus Fehlversuche wieder selbst.
- „In dieser Sitzung hochgeladen“ zeigt nur Fotos der gewählten Erhebung.
- Das Vorwissen eines Projekts wirkt auch beim Ein- und Ausschalten nicht auf Ausschnitte für Cluster. Karte, Prüfliste und Vorschläge der Zusammensetzung stimmen überein. Das Update rechnet betroffene Ausschnitte einmal aus dem Bild allein neu.
- Zeigen zwei Cluster dasselbe Quadrat, behalten beide ihre Artbestimmung. Ausschnitte eines früheren Strukturergebnisses gelten nach einer neuen Analyse nicht mehr.
- Im Validierungslauf gilt das Vorwissen eines Bundeslands nur für den Zeitraum, für den es abgefragt wurde. Die abgelegten Läufe sind nicht betroffen, weil alle Einträge mit Fundort aus einem Jahr stammen.
- Die Satzprüfung der Beschreibung erkennt Zahlen in Worten und Zahlen mit Einheit. Prozentangaben und Anteile gelten nur dann als gleich, wenn eine Seite ausdrücklich Prozent nennt, eine Null nur bei einer Null im Beleg.
- Ein nur vorgeschlagenes Taxon gilt in jedem Satz der Beschreibung als Vorschlag, auch mit deutschem oder englischem Namen und in Sätzen über Fundmeldungen.
- „geschützt“, „Schutzstatus“ und „unter Schutz“ verlangen in der Beschreibung eine Quelle wie andere Aussagen zum Schutz.
- Der Bericht eines Validierungslaufs der Beschreibung nennt Rate und Kosten je Belegpaket statt je Bild.
- Kennzahlen und Bericht eines Validierungslaufs der Beschreibung nennen die Fassung der Satzprüfung.
- README, Messbericht und Modellwahl nennen für die Beschreibung fünf beanstandete Sätze mit zusammen acht Befunden statt acht beanstandeter Sätze.
- Probeflächen von Hand und aus dem Import und das Gebiet einer Erhebung nehmen GeoJSON mit Höhe an. Umriss und Fläche stimmen mit derselben Geometrie ohne Höhe überein.
- Eine Zuordnung von Hand zu einer von zwei überlappenden Probeflächen, in denen der Aufnahmeort liegt, gilt nicht mehr als Abweichung.
- Aufnahmezeitraum und Kameras einer Erhebung umfassen alle Fotos, auch über 500, und das Blättern zwischen Fotos reicht über die ganze Erhebung. Die Schnittstelle nennt dafür `captured_from`, `captured_to` und `cameras` an der Erhebung und `GET /api/v1/photos/{id}/neighbors`.
- Eine GPU-Sitzung über einen Monatswechsel zählt im Budget beider Monate mit ihrem Anteil, für Startfreigabe, Stopp im Betrieb und Anzeige gleich.
- Der GPU-Verlauf der Betriebsseite ordnet Sitzungen dem Tag in Europe/Berlin zu, auch wenn der Browser in einer anderen Zeitzone läuft.
- Zu große Ganzzahlen in Kennungen, Nummern und Filtern ergeben 422 mit dem Feldnamen statt eines Serverfehlers. Jede Zahl der Schnittstelle hat in der OpenAPI-Beschreibung beide Grenzen.
- Unendliche und undefinierte Zahlen in JSON-Eingaben ergeben 422 mit dem Feldnamen. Die Gesamtfläche einer Erhebung reicht bis 10^12 m², das Update leert Gesamtflächen, die keine endliche Zahl sind.
- Die Liste sensibler Taxa nimmt GBIF-Schlüssel nur aus den Ziffern 0 bis 9 an und meldet andere Zeichen als ungültigen Schlüssel.
- Ein SVG-Logo mit mehr als 100 Ebenen der Verschachtelung wird mit Begründung abgelehnt. Breite und Höhe dürfen beide Nachkommastellen haben.
- Fehlt ein Text in der gewählten Sprache, zeigt die Oberfläche die andere Sprache oder den Schlüssel statt „undefined“. Die Exportliste nennt Dateien mit ihrem Namen, Zeitüberschreitungen, ungültige Ergebnisse, Annahmen der Dichte und Orte aus dem Import haben eigene Texte.
- Datumsangaben ohne Uhrzeit erscheinen in jeder Zeitzone am richtigen Tag. Der Filter „bis“ im Protokoll endet auch an Tagen der Zeitumstellung um Mitternacht.
- Achsen mit Schritt 0,25 oder 0,025 zeigen ihre Enden ohne Rundungsfehler. Ein Gebiet aus mehreren Polygonen nennt die Zahl seiner Eckpunkte.
- Datenblätter mit einer Zeile, die mit „|“ beginnt, aber keine Tabelle ist, werden angezeigt, statt die Seite anzuhalten.

### Geändert

- Abhängigkeiten aktualisiert, darunter cryptography 51.0.1, transformers 5.25.1, Vite 8.4.1 und Playwright 1.65.2. Die Datenbank bleibt bei PostgreSQL 16.

### Sicherheit

- Einmalig ausgegebene Geheimnisse (neue API-Schlüssel, Webhook-Geheimnisse, Adressen von Freigaben) werden nicht mehr im Wiederholungsspeicher für Idempotenzschlüssel abgelegt. Das Update leert diesen Speicher. Wer solche Geheimnisse vor 0.1.1 mit `Idempotency-Key` angelegt hat, ersetzt sie, weil Sicherungen aus dieser Zeit sie enthalten können.
- Eine Wiederholung mit Idempotenzschlüssel prüft Anmeldung, Rolle, Recht des Schlüssels und Projektzugang so wie die erste Anfrage.
- Der Zugang öffentlicher Freigaben erscheint nicht im Protokoll der Anwendung und nicht im Zugriffsprotokoll der nginx-Vorlage. `feldblick freigaben im-protokoll` zeigt, ob ältere Protokolle Zugänge gültiger Freigaben enthalten.
- Leseansicht und Export verallgemeinern alle Orte, sobald einem Foto der Erhebung ein sensibles Taxon zugeordnet ist, gleich auf welchem Weg.
- Der Erhebungsexport enthält keine Erkennungen von Personen und Kennzeichen mehr.
- Texte in CSV-Dateien aus Export, Protokoll und schwierigen Fällen erscheinen in Tabellenprogrammen immer als Text, Zahlen bleiben Zahlen.
- Die Einstufung des Sprachmodell-Endpunkts erkennt Adressen in jeder Schreibweise. Ein Dienstname ohne Punkt, der auf eine öffentliche Adresse auflöst, gilt als extern.
- `deploy/modelle-laden.sh` und `deploy/probe.sh` geben Zugangsschlüssel, Sitzung und CSRF-Token nicht mehr in der Befehlszeile an curl.
- Die Fotofrist löscht mit den Fotos auch die Ergebnisdateien ihrer Aufträge, etwa Karten der Struktur und Kacheln. Die Suche nach verwaisten Dateien umfasst Ergebnisordner ohne Auftrag.
- Ausstehende Aufnahmen im Feldmodus gehören dem Konto, mit dem sie entstanden. Ein anderes Konto im selben Browser sieht sie nicht und kann sie weder senden noch verwerfen.
- Gespeicherte Originale enden mit dem ersten Bild und tragen nur noch die erlaubten Abschnitte und Felder, auch bei Zweitbildern und Anhängen hinter dem Bild. Die Bereinigung prüft ihr Ergebnis vor dem Speichern. Nach dem Update schreibt `feldblick originale bereinigen` ältere Originale nach diesen Regeln neu.

## 0.1.0 (06.12.2026)

Erste öffentliche Fassung.

### Umfang

- Projekte, Erhebungen mit Methode und Probeflächen, Upload einzeln und als ZIP, Karte mit Grundkarte, Landbedeckung und Schutzgebieten, Feldmodus für das Telefon ohne Verbindung.
- Zuordnung jedes Fotos zu einer Aufnahmeart und einem Analyseweg.
- Artbestimmung mit BioCLIP 2 auf der CPU und BioCLIP 2.5 auf der GPU, mit eigener Kalibrierung je Modell, Vorhersagemengen nach LAC und Vorwissen aus Fundmeldungen am Ort.
- Zählung von Blüten und Baumkronen mit Intervall, Strukturanalyse mit dichten Bildmerkmalen, Lebensraumkontext.
- Begutachtung unsicherer Ergebnisse, ganz mit der Tastatur, mit Vier-Augen-Prüfung.
- Auswertung mit Artenliste, Dichte, Zusammensetzung und ökologischer Beschreibung mit geprüften Belegen und Berichten als Quelle, Export als Darwin-Core-Archiv, CSV und GeoJSON, öffentliche Freigabe mit Schutz sensibler Arten.
- Prüfsätze, Validierungsläufe, Reifegrad je Arbeitsablauf und Werkzeuge für Messungen unter `tools/messungen/`.
- GPU nach Bedarf mit Budget und Leerlaufgrenze, Betrieb ganz ohne GPU, Sicherung, Update und Rückfall, Demo mit einem Befehl.
- REST-Schnittstelle unter `/api/v1` mit OpenAPI 3.1, API-Schlüsseln und Webhooks.

Gemessene Kennzahlen stehen in `docs/validierung/messung-cpu.md`, Grenzen in `docs/grenzen.md`.

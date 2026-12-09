# Entscheidungen

Jede Entscheidung steht mit Datum, Inhalt und Begründung. Neue Einträge kommen ans Ende.

## E-001 Ein Arbeitsbereich je Sprache

01.12.2026. Anwendung (`app/`), Protokoll (`protokoll/`), Analyse-Worker (`analyse/`) und die Werkzeuge unter `tools/` bilden einen `uv`-Arbeitsbereich mit dem gemeinsamen Lockfile `uv.lock`. Die Oberfläche ist das einzige Paket eines pnpm-Arbeitsbereichs mit `pnpm-lock.yaml` im Wurzelverzeichnis.

Begründung: Ein Lockfile je Sprache genügt. `uv sync --frozen` und `pnpm install --frozen-lockfile` laufen aus dem Wurzelverzeichnis. Jedes Abbild installiert mit `uv sync --package …` nur sein eigenes Paket, das App-Abbild enthält deshalb keine Modellbibliotheken.

## E-002 Eigenes Paket für das Worker-Protokoll

01.12.2026. Die Schemata des Worker-Protokolls liegen im kleinen Paket `feldblick_protokoll` unter `protokoll/`, das nur von Pydantic abhängt. Anwendung, Analyse-Worker und Analyse-Simulator nutzen dasselbe Paket.

Begründung: Anwendung und Worker müssen exakt dieselben Schemata prüfen. Ein gemeinsames Paket verhindert auseinanderlaufende Kopien, ohne dass der Analyse-Worker die Abhängigkeiten der Anwendung oder die Anwendung die Modellbibliotheken mitbringt.

## E-003 Python 3.12

01.12.2026. Die Anwendung läuft auf Python 3.12, festgelegt in `.python-version` und `requires-python`. Wo eine andere Fassung vorinstalliert ist, bezieht `uv python install 3.12` die passende.

Begründung: 3.12 ist die neueste Fassung, für die alle Modellbibliotheken (PyTorch, Transformers, OpenCLIP, DeepForest, rasterio) als fertige Pakete vorliegen.

## E-004 TypeScript 6 statt 7

01.12.2026. Die Oberfläche nutzt TypeScript 6.0.3, obwohl 7.0.2 als aktuelle Version veröffentlicht ist.

Begründung: `typescript-eslint` 8.74 unterstützt TypeScript nur bis unter 6.1. Ohne diese Brücke entfielen die typgestützten Lint-Regeln. Sobald `typescript-eslint` TypeScript 7 unterstützt, wird gewechselt.

## E-005 Datenbank-Abbild auf PostGIS 3.6

01.12.2026. `deploy/db/Dockerfile` baut auf `postgis/postgis:16-3.6` (Debian 13) und installiert pgvector aus der Paketquelle von PostgreSQL.

Begründung: Das Abbild `postgis/postgis:16-3.5` beruht auf Debian 11. Dessen Paketquelle wird von apt.postgresql.org nicht mehr bedient, pgvector ließe sich nicht nachinstallieren. PostGIS läuft als eigener Datenbankserver und wird von Feldblick nicht gelinkt, die GPL-Lizenz von PostGIS betrifft den Code von Feldblick deshalb nicht.

## E-006 Chromium und Firefox für Playwright

01.12.2026. Die End-to-End-Tests laufen in Chromium und Firefox. Ist `PLAYWRIGHT_CHROMIUM_PFAD` gesetzt, startet Playwright das dort liegende Chromium, sonst das zur Playwright-Version passende.

Begründung: In vorbereiteten Umgebungen liegt oft ein Chromium bereit, das zu einer anderen Playwright-Version gehört. Der Pfad als Variable vermeidet einen zweiten Download, ohne frische Umgebungen zu brechen.

## E-007 Worker-Token als SHA-256-Hash

01.12.2026. `WORKER_TOKENS` enthält nur SHA-256-Hashes der Token. Der Vergleich läuft in konstanter Zeit. `feldblick worker token` erzeugt ein Token mit 256 Bit Zufall und gibt Token und Hash aus.

Begründung: Worker-Token sind lange Zufallswerte, ein langsames Passwortverfahren wie argon2id bringt dafür keinen Gewinn, kostet aber bei jedem Abruf eines Auftrags Rechenzeit. Wer die Konfiguration liest, erhält keine verwendbaren Token.

## E-008 Einstufung von Endpunkten

01.12.2026. Ein Endpunkt gilt als lokal, wenn sein Host localhost ist, eine Loopback-, private, verbindungslokale oder gemeinsam genutzte Adresse (100.64.0.0/10) hat, ein Name ohne Punkt ist (Dienstname im Compose-Netz) oder ausschließlich auf solche Adressen auflöst. Nicht auflösbare Namen in `.local`, `.internal`, `.lan` und `.home.arpa` gelten ebenfalls als lokal, eine lokale PMTiles-Datei ebenso. Alles andere gilt als extern, auch eine gemischte Auflösung und `0.0.0.0`. Ein externer Sprachmodell-Endpunkt verhindert den Start ohne `ALLOW_EXTERNAL_LLM=true`.

Begründung: Die Einstufung soll im Zweifel zur sicheren Seite fallen. Ein Name, der teilweise auf öffentliche Adressen zeigt, kann Belegpakete nach außen tragen.

## E-009 Zeitpunkte in UTC, Anzeige in Europe/Berlin

01.12.2026. Alle Zeitpunkte liegen als `timestamptz` in der Datenbank, die Verbindung arbeitet in UTC. Datumsangaben der Fachlogik (Erhebungszeitraum, Fristen, Monatsbudget der GPU) gelten in Europe/Berlin und werden über `feldblick.config.now()` und `to_local()` gerechnet.

Begründung: So bleiben gespeicherte Werte eindeutig, und Monatsgrenzen fallen auf die Ortszeit der Nutzenden.

## E-010 Rollen schließen einander ein

01.12.2026. Die Rollen Erfassung, Begutachtung, Projektleitung und Administration bauen aufeinander auf. Wer eine höhere Rolle erhält, bekommt die niedrigeren mit. Der Zugang zu Projekten hängt zusätzlich an der Mitgliedschaft, nur die Administration sieht alle Projekte.

Begründung: Jede höhere Rolle soll die Rechte der niedrigeren zusätzlich haben. Eingeschlossene Rollen machen Abfragen einfach und verhindern widersprüchliche Kombinationen.

## E-011 Koordinaten im Betriebsprotokoll

01.12.2026. Das Betriebsprotokoll verallgemeinert Koordinaten auf den Mittelpunkt einer Rasterzelle von 0,05 Grad. Erkannt werden Felder wie `lat`, `lon`, `latitude`, `longitude`, `decimalLatitude`, Abfrageparameter mit diesen Namen und Koordinatenpaare mit mindestens drei Nachkommastellen in Texten, etwa in Pfaden und WKT.

Begründung: Fundorte können private Flächen oder sensible Arten verraten. Das Protokoll braucht für die Fehlersuche keine genaue Lage. Die Rasterweite entspricht der Voreinstellung für externe Abfragen, die in den Einstellungen der Instanz geändert werden kann.

## E-012 Eine Schnittstelle für Oberfläche und Programme

01.12.2026. Oberfläche und externe Programme nutzen dieselbe REST-Schnittstelle unter `/api/v1`. Eine Anfrage meldet sich entweder mit dem Sitzungscookie oder mit einem API-Schlüssel (`X-Api-Key` oder `Authorization: Bearer fbk_…`) an, ein Schlüssel geht vor. Jede Route trägt eine Zugriffsklasse aus Rolle und, falls Schlüssel zugelassen sind, dem nötigen Recht (`lesen` oder `auftraege`). Ändernde Anfragen mit Sitzung brauchen das CSRF-Token und eine passende Herkunft, Anfragen mit Schlüssel tragen keine Cookies und brauchen kein CSRF-Token. Pfade der Schnittstelle sind englisch, Pfade der Oberfläche deutsch.

Begründung: Eine einzige Schnittstelle hält Rechteprüfung, Dokumentation und Vertragstests an einer Stelle. Der Rechtetest spielt die Matrix für beide Anmeldearten über alle Routen durch.

## E-013 Kein psycopg in den Tests

01.12.2026. Der Vergleich von Datenmodell und Migration läuft über asyncpg, nicht über psycopg.

Begründung: psycopg steht unter LGPL-3.0 und liegt außerhalb der erlaubten Lizenzen, auch als Testabhängigkeit.

## E-014 GeoTIFF ohne GDAL

01.12.2026. GeoTIFF wird mit tifffile gelesen und geschrieben, Koordinaten rechnet pyproj um. Geometrische Operationen wie Flächen, Verschneidungen und Rasterzellen übernimmt PostGIS. rasterio, GDAL und shapely werden nicht eingesetzt.

Begründung: Die Python-Pakete von rasterio und shapely bringen GDAL und GEOS als Binärbibliotheken mit. GEOS steht unter LGPL-2.1 und liegt außerhalb der erlaubten Lizenzen. tifffile (BSD-3-Clause) und pyproj (MIT, PROJ unter MIT) decken das Lesen der Geo-Kennungen ab, und PostGIS rechnet ohnehin in der Datenbank.

## E-015 HEIC wird nicht angenommen

01.12.2026. HEIC-Dateien werden erkannt und mit dem Code `datei_typ` und einem Hinweis abgelehnt, sie vorher als JPEG zu exportieren.

Begründung: Die verbreiteten Python-Anbindungen bringen libheif mit, das unter LGPL-3.0 steht. Eine Bibliothek mit erlaubter Lizenz, die HEIC dekodiert, gibt es derzeit nicht. Smartphones lassen sich auf JPEG umstellen, und die Upload-Seite weist darauf hin.

## E-016 Dubletten

01.12.2026. Eine Datei, deren SHA-256 im selben Projekt schon vorkommt, wird als Dublette gemeldet und nicht gespeichert. Ein Foto, dessen Wahrnehmungs-Hash (64-Bit-dHash) höchstens 4 Bit von einem vorhandenen abweicht, wird angenommen und erhält den Befund `moegliche_dublette` mit den Kennungen der ähnlichen Fotos.

Begründung: Exakte Kopien bringen keine Information. Ähnliche Fotos können dagegen absichtlich entstanden sein, etwa zwei Aufnahmen derselben Probefläche. Ob sie doppelt sind, entscheiden Fachleute in der Prüfliste.

## E-017 Bereinigte Ablage und Aufnahmezeit

01.12.2026. Vor der Ablage schreibt die Anwendung jede Datei ohne nicht benötigte Metadaten neu. Erhalten bleiben Aufnahmezeit, Ort, Höhe, Ausrichtung, Kameramodell, Brennweite und bei GeoTIFF die Geo-Kennungen. Die Bilddaten selbst bleiben unverändert. `photo.sha256` ist die Prüfsumme der hochgeladenen Datei für die Dublettenprüfung, `photo.storage_key` die der bereinigten Datei in der Ablage. Eine Aufnahmezeit ohne Zeitzonenangabe gilt als Ortszeit Europe/Berlin.

Begründung: So stehen Seriennummern, Namen und Softwareangaben weder in der Datenbank noch in einer Datei unter `DATA_DIR`. Kameras ohne Zeitzone speichern Ortszeit, und die Anwendung richtet sich an Erhebungen in Deutschland.

## E-018 Worker-Protokoll als eigenes Paket mit Client

01.12.2026. `feldblick_protokoll` enthält neben den Schemata auch den HTTP-Client und die Arbeitsschleife eines Analyse-Workers. Analyse-Worker und Simulator nutzen dieselbe Schleife und unterscheiden sich nur in der Analysefunktion. Der Worker liefert Rohwerte, die Anwendung rechnet Kalibrierung, Vorhersagemengen, Hochrechnung und Geokoordinaten.

Begründung: So bleibt das Protokoll an einer Stelle festgelegt, und der Simulator prüft genau den Code, den der echte Worker ausführt. Rohwerte im Ergebnis erlauben, die Kalibrierung zu ändern, ohne die Bilder erneut auszuwerten.

## E-019 Ablauf eines Lease ohne Rückstellung

01.12.2026. Läuft der Lease eines Auftrags ab, gibt die Anwendung ihn sofort wieder frei. Der Versuch zählt, eine Rückstellung gibt es nur nach gemeldeten Fehlern und ungültigen Ergebnissen.

Begründung: Ein abgelaufener Lease bedeutet meist einen ausgefallenen Worker, etwa eine beendete GPU-Instanz. Der Auftrag selbst ist dann in Ordnung und soll ohne Wartezeit weiterlaufen. Die Zahl der Versuche begrenzt Aufträge, die Worker wiederholt zum Absturz bringen.

## E-020 Ereignisse über Abfragen statt LISTEN/NOTIFY

01.12.2026. Die Server-Sent Events fragen die Aufträge einmal je Sekunde ab und senden nur Änderungen. Jede Abfrage nutzt eine eigene kurze Datenbanksitzung.

Begründung: Die Zahl gleichzeitiger Betrachter ist klein. Abfragen kommen ohne dauerhaft belegte Verbindung je Stream aus und funktionieren auch hinter Verbindungspoolern. Die Ereignisse enthalten Phase, Position, Fortschritt und Kennzahlen, damit die Oberfläche ohne zusätzliche Anfragen auskommt.

## E-021 Simulator mit Bildmerkmalen statt Zufallsbildern

01.12.2026. Der Analyse-Simulator rechnet seine Strukturkarten aus einfachen Merkmalen des echten Bildes (Farbe, lokale Textur, Grünanteil) mit PCA, Varimax und K-Means. Erkennungen liegen bevorzugt an farbkräftigen Stellen. Alle Zufallszahlen hängen am Hash des Bildes und am Startwert des Auftrags.

Begründung: So sehen Demo und End-to-End-Läufe plausibel aus und bleiben trotzdem ohne Modelle, ohne GPU und in Sekunden wiederholbar. Die Ergebnisse tragen das Modell `feldblick-simulator` und sind dadurch überall als Simulation erkennbar.

## E-022 Worker ohne Modellangabe

01.12.2026. Verlangt ein Auftrag ein bestimmtes Modell (`params.model`), erhält ihn nur ein Worker, der dieses Modell meldet. Ein Worker ohne Modellangabe nimmt jeden Auftrag seiner Analysearten an.

Begründung: Der echte Analyse-Worker meldet seine geladenen Modelle mit Revision. Der Simulator kennt keine Modelle und soll trotzdem jeden Auftrag bearbeiten können.

## E-023 PyTorch für die CPU im Lockfile, CUDA im GPU-Abbild

01.12.2026. Das Lockfile legt PyTorch und torchvision aus dem CPU-Index von pytorch.org fest. Das GPU-Abbild baut auf demselben Lockfile auf und ersetzt nur diese beiden Pakete durch die CUDA-Fassung derselben Version (`--build-arg VARIANTE=cu128`).

Begründung: Entwicklung, Tests und Demo laufen ohne GPU, und die CPU-Fassung ist um Gigabytes kleiner. Die CUDA-Fassung bringt die Laufzeitbibliotheken von NVIDIA unter deren eigener Lizenz mit. Sie gehören wie der Grafiktreiber zur Plattform des Betreibers und werden nur im GPU-Abbild beim Betreiber gebaut.

## E-024 Modellsperre als Textdatei mit Tabulatoren

01.12.2026. `deploy/modelle.lock` hat eine Zeile je Datei mit Modell, Aufgabe, Quelle, Revision, Datei, SHA-256, Größe, Lizenz und Zugang. `deploy/modelle-laden.sh` lädt mit `curl` über die Adresse `/<quelle>/resolve/<revision>/<datei>` und prüft mit `sha256sum`. Eine abweichende Datei wird verworfen. `tools/modelle/sperre_schreiben.py --abgleich` erzeugt die Sperre aus geprüften lokalen Kopien und vergleicht die Prüfsummen mit den Angaben von Hugging Face.

Begründung: Das Ladeskript braucht so weder Python noch eine Bibliothek von Hugging Face und läuft auf jedem Server mit Bash. Die Sperre ist mit einem Blick lesbar und lässt sich mit `grep` und `awk` auswerten.

## E-025 Modelle ohne Herstellerpakete laden

01.12.2026. BioCLIP 2 wird über open_clip direkt aus `open_clip_config.json` und den Gewichten aufgebaut, nicht über pybioclip. Das Baumkronenmodell wird direkt in ein RetinaNet aus torchvision geladen, nicht über das Paket deepforest. Alle Modelle laden mit `local_files_only`, und das Abbild setzt `HF_HUB_OFFLINE=1`.

Begründung: Die Herstellerpakete laden bei Bedarf selbst aus dem Netz und bringen weitere Abhängigkeiten mit, deepforest etwa GDAL und GEOS (siehe E-014). Der direkte Weg hält die Gewichte an die geprüften Dateien der Sperre gebunden.

## E-026 Lizenzangaben gebündelter Bestandteile

01.12.2026. Einige erlaubte Pakete enthalten Bestandteile unter weiteren freizügigen Lizenzen: numpy unter anderem Zlib und CC0-1.0, Pillow die Lizenz MIT-CMU (eine Form der HPND), PyTorch BSL-1.0 und Apache-2.0 mit LLVM-Ausnahme, regex CNRI-Python, cffi MIT-0. Diese Lizenzen gelten als gleichwertig zu den erlaubten, weil sie keine Weitergabepflichten über einen Lizenzhinweis hinaus enthalten. Die Lizenzprüfung führt sie ausdrücklich in ihrer Liste.

Begründung: Die Bestandteile sind fester Teil der genutzten Bibliotheken. Ein Verzicht wäre nur durch Verzicht auf PyTorch und numpy möglich.

## E-027 GPU-Steuerung als Takt im App-Worker

01.12.2026. Die Steuerung läuft als Takt im App-Worker und fragt den Anbieter höchstens alle 20 Sekunden ab. Eine Sperre in der Datenbank (`pg_try_advisory_xact_lock`) ordnet gleichzeitige Takte nacheinander, ein eindeutiger Teilindex auf `gpu_session` verhindert eine zweite aktive Sitzung auch bei einem manuellen Start. Nach einem fehlgeschlagenen Start wartet die Steuerung fünf Minuten.

Begründung: Ein eigener Dienst wäre ein weiterer Prozess ohne Mehrwert. Mehrere App-Worker sind erlaubt, die Sperre hält die Entscheidungen trotzdem eindeutig. Die Pause nach einem Fehler verhindert eine Schleife aus Startversuchen, wenn ein Anbieter keine GPU frei hat.

## E-028 Kosten ab der Startanforderung geschätzt

01.12.2026. Eine Sitzung kostet geschätzt die Dauer von der Startanforderung bis zur Stoppanforderung mal `GPU_PRICE_EUR_HOUR`. Die Kosten einer Sitzung verteilen sich nach GPU-Sekunden auf ihre Aufträge, Leerlauf und Kaltstart eingeschlossen. Das Budget gilt je Kalendermonat in Europe/Berlin. Vor einem Start muss das Restbudget eine Sitzung bis zum Leerlaufstopp tragen. Erreicht die Schätzung das Budget während der Arbeit, stoppt die Instanz, laufende Aufträge kehren über den Lease zurück.

Begründung: Die Anbieter rechnen nach Laufzeit der Instanz ab, nicht nach Rechenzeit der Aufträge. Die Schätzung liegt eher über der Rechnung, weil sie die Zeit bis zur Bereitschaft mitzählt. Das harte Budget schützt vor Kostenfallen, auch wenn ein Auftrag dabei unterbrochen wird.

## E-029 Anmeldung bei Compute Engine ohne Google-Bibliothek

01.12.2026. Die Anmeldung mit Dienstkonto baut die signierte Anfrage nach RFC 7523 selbst mit `cryptography` (Apache-2.0 oder BSD) und tauscht sie am Token-Endpunkt gegen ein Zugangstoken mit dem Bereich `compute`. Ohne Schlüsseldatei fragt sie den Metadatendienst der eigenen Instanz.

Begründung: Gebraucht werden drei Aufrufe (Start, Stopp, Zustand). Die Google-Bibliotheken brächten viele Abhängigkeiten für diesen Zweck. `cryptography` ist gut gepflegt und unter einer erlaubten Lizenz.

## E-030 Antworten der Anbieter nachgebildet

01.12.2026. Die Tests für `gce` und `scaleway` laufen gegen Antworten, die nach den öffentlichen API-Referenzen nachgebildet und auf die gelesenen Felder gekürzt sind (`app/tests/daten/gpu/`). Echte Aufrufe stehen in `docs/validierung/gpu-anbieter.md` als nicht geprüft.

Begründung: Für eine Aufzeichnung echter Antworten bräuchte es ein bezahltes Konto bei beiden Anbietern, das hier nicht vorgesehen ist. Die Nachbildung prüft Adressen, Kopfzeilen, Rumpf, Zustandsabbildung und Fehlerfälle. Ob die Anbieter genau so antworten, zeigt erst die Messung beim Betreiber.

## E-031 Instanz fährt nach dem Ende des Workers immer herunter

01.12.2026. `deploy/gpu/instanz-start.sh` fährt die Instanz herunter, sobald der Analyse-Worker endet, nach gemeldetem Leerlauf ebenso wie nach einem Fehler.

Begründung: Eine Instanz ohne laufenden Worker kostet Geld und leistet nichts. Die Steuerung startet sie bei Bedarf neu. Für Wartungsarbeiten lässt sich das Herunterfahren mit `FELDBLICK_HERUNTERFAHREN=nein` abschalten.

## E-032 Regeldatei der Analysewege mit Schema und Startprüfung

01.12.2026. `config/analysewege.yaml` wird mit einem Pydantic-Modell geprüft, aus dem auch `config/analysewege.schema.json` für Editoren entsteht. Unbekannte Schlüssel, fehlende Klassen, unbekannte Analysen und Analysearten, Kreise in den Folgeanalysen und reservierte Parameter sind Fehler. Eine ungültige Datei verhindert den Start mit Exit-Code 2. Der Pfad ist mit `ANALYSIS_PATHWAYS_FILE` einstellbar.

Begründung: Die Datei entscheidet, welche Analysen ein Foto durchläuft. Ein Tippfehler darf nicht erst bei der ersten Bildzuordnung auffallen. Das Schema neben der Datei hilft beim Bearbeiten.

## E-033 Hinweise aus Metadaten als Faktoren in der Anwendung

01.12.2026. Der Analyse-Worker liefert nur die Modellwerte der Bildzuordnung. Die Anwendung multipliziert sie mit den Faktoren zutreffender Hinweise aus der Regeldatei und normiert neu. Modellwerte, Hinweise und kombinierte Verteilung werden gespeichert. Die Herkunft lautet `METADATA`, wenn die Hinweise die Entscheidung gegenüber dem Modell geändert haben.

Begründung: Die Regeln gelten so für echten Worker und Simulator gleich und lassen sich ohne neues Abbild anpassen. Die getrennte Speicherung macht nachvollziehbar, ob ein Bild oder eine Metadatenangabe die Zuordnung bestimmt hat.

## E-034 Beschreibungen der Klassen reisen mit dem Auftrag

01.12.2026. Der Auftrag `capture_kind` enthält Satzname und alle Beschreibungen je Klasse in den Parametern. Der Worker hat keine eigenen Beschreibungen.

Begründung: Das Ergebnis nennt die verwendeten Beschreibungen, die Zuordnung ist damit wiederholbar. Eine Änderung der Beschreibungen braucht kein neues Worker-Abbild.

## E-035 Folgeanalysen statt gleichzeitiger Aufträge

01.12.2026. Eine Analyse kann in der Regeldatei Folgeanalysen nennen (`then`), die nach ihrem erfolgreichen Abschluss angelegt werden. Die Strukturanalyse steht zweimal in der Datei: für Draufsichten mit der Zusammensetzung als Folgeanalyse und für Luftbilder ohne.

Begründung: Die Zusammensetzung braucht die Cluster der Strukturanalyse. Ein gleichzeitig angelegter Auftrag müsste warten oder scheitern.

## E-036 Korrektur der Bildzuordnung als neue Generation

01.12.2026. Eine Korrektur bricht offene Aufträge der Kette ab, lässt abgeschlossene Ergebnisse als Verlauf stehen und legt die Analysen des neuen Wegs mit der nächsten Generationsnummer an. Ein Modellergebnis, das nach einer Korrektur eintrifft, ergänzt nur die Modellwerte.

Begründung: Ergebnisse alter Generationen können für die Validierung und für Rückfragen wertvoll sein. Die Generationsnummer hält die Idempotenz der Aufträge auch bei mehrfacher Korrektur aufrecht.

## E-037 Bildprüfung beim Upload in der Anwendung

01.12.2026. Unschärfe, Belichtung und Auflösung misst die Anwendung beim Upload mit numpy auf einer Fassung mit höchstens 1024 Pixeln Kantenlänge. Die Schwellen stehen in der Regeldatei.

Begründung: Die Prüfung dauert Millisekunden und braucht kein Modell. Die Befunde stehen damit sofort in der Antwort des Uploads. Die feste Messgröße macht die Schwelle der Unschärfe unabhängig von der Auflösung der Kamera.

## E-038 Analysearten liefern Nutzlast, die Hülle entsteht zentral

01.12.2026. Eine Analyseart des echten Workers liefert Nutzlast und Dateien. `feldblick_analyse.kinds.execute` setzt den Startwert, misst die Laufzeit und ergänzt Modell, Revision, Gerät und Codeversion zum Ergebnis des Protokolls.

Begründung: Herkunftsangaben sind für jede Analyseart gleich und dürfen nicht in einzelnen Umsetzungen fehlen.

## E-039 Kandidatenliste aus Beobachtungen in GBIF

01.12.2026. Die Liste „Gefäßpflanzen Deutschland“ zählt Nachweise mit `basis_of_record=HUMAN_OBSERVATION` und `occurrence_status=PRESENT` seit dem Jahr 2000 über die Facette `speciesKey`. Volksnamen kommen aus den Checklisten im GBIF-Artenindex. Ist kein Name als bevorzugt markiert, gilt der häufigste über die Quellen, die Quelle steht je Name in der Liste. Die gebaute Liste liegt mit Manifest im Repository.

Begründung: Beobachtungen spiegeln wider, was Menschen im Gelände fotografieren. Herbarbelege und Literaturdaten würden seltene, alte und schwer zu fotografierende Arten nach vorne bringen. Die Liste im Repository macht Demo und Tests ohne Netz möglich, `make kandidaten` erneuert sie.

## E-040 Wahrscheinlichkeiten über die besten 20 Kandidaten

01.12.2026. Der Worker liefert die Rohwerte der besten 20 Kandidaten. Die Anwendung normiert die Wahrscheinlichkeiten über diese 20. Liegt die richtige Art eines Kalibrierfotos außerhalb, zählt ihr Konformitätswert als unendlich.

Begründung: So bleibt das Ergebnis klein und die Kalibrierung in der Anwendung. Die Masse außerhalb der 20 Kandidaten ist bei BioCLIP gering. Fehlt die Art in den 20, wirkt das als größere Schwelle und damit als breitere Mengen. Die Grenze steht in `docs/unsicherheit.md`.

## E-041 APS ohne Zufallsanteil, beste Art immer in der Menge

01.12.2026. Die Mengen folgen APS ohne den zufälligen Anteil der Originalarbeit. Die Menge enthält alle Kandidaten mit kumulierter Wahrscheinlichkeit bis zur Schwelle und immer den besten. Ohne Kalibrierung gilt das Niveau selbst als Schwelle, die Menge trägt dann den Hinweis `nicht_kalibriert` und einen eigenen Satz ohne Abdeckungszusage.

Begründung: Zufällige Mengen sind für Fachleute schwer nachzuvollziehen. Die Variante ohne Zufall hält die Abdeckung ein und ist höchstens etwas größer. Ein Eigenschaftstest auf künstlichen Daten belegt die Abdeckung.

## E-042 Konformitätswerte im Modellregister

01.12.2026. Eine Kalibrierung speichert Temperatur, alle Konformitätswerte des Kalibrierteils und Angaben zum Prüfsatz als neue Fassung im Modellregister. Die Schwelle für das eingestellte Niveau wird bei jeder Übernahme aus diesen Werten berechnet.

Begründung: Das Niveau ist in den Einstellungen änderbar. Mit den gespeicherten Werten gilt eine Änderung sofort, ohne neue Kalibrierung.

## E-043 Feste Stichprobe für die Prüfliste

01.12.2026. Ob ein Vorschlag als Stichprobe auf die Prüfliste kommt, entscheidet ein Hash der Auftragskennung gegen die eingestellte Quote.

Begründung: Die Auswahl ist zufällig verteilt und trotzdem wiederholbar. Derselbe Auftrag landet bei erneuter Übernahme gleich auf der Liste.

## E-044 Texte für BioCLIP aus der taxonomischen Kette

01.12.2026. Je Taxon entstehen die Texte „a photo of Plantae Tracheophyta … Gattung Art.“ und, mit englischem Volksnamen, derselbe Text mit „with common name …“. Die Merkmale beider Texte werden gemittelt. Die Fassung der Texte (`taxonomie-v1`) gehört zum Schlüssel des Zwischenspeichers.

Begründung: BioCLIP wurde mit taxonomischen Ketten und Volksnamen trainiert. Deutsche Namen kennt das Modell kaum, sie dienen nur der Anzeige.

## E-045 Vorwissen als eigener Auftrag des App-Workers

01.12.2026. Das Vorwissen wird nicht bei der Übernahme des Worker-Ergebnisses berechnet, sondern in einem eigenen Auftrag `species_prior` der Warteschlange `APP`. Er schreibt in denselben Vorschlag und bewahrt das Ergebnis allein aus dem Bild.

Begründung: Die Übernahme eines Ergebnisses soll keine externen Dienste abwarten. Fällt GBIF aus, bleibt die Bestimmung erhalten und der Auftrag läuft mit Rückfall oder später erneut. Derselbe Auftrag rechnet nach dem Projektschalter alle aktuellen Vorschläge neu.

## E-046 Glättung mit Pseudozählungen je Stufe

01.12.2026. Das Vorwissen für Deutschland ist die Zahl der Beobachtungen aus der Kandidatenliste mit Laplace-Glättung. Bundesland und Umkreis werden darauf mit 50 Pseudobeobachtungen der gröberen Stufe geglättet. Das Bundesland ermittelt die Rückwärtsgeokodierung von GBIF (GADM-Ebene 1) an der Zellmitte.

Begründung: In dünn beobachteten Zellen soll das Vorwissen auf die Region zurückfallen, in gut beobachteten soll der Umkreis überwiegen. 50 Beobachtungen sind eine vorsichtige Wahl, die das Gewicht im Validierungslauf ausgleicht. Die Rückwärtsgeokodierung braucht keine eigenen Grenzdaten und sendet nur die Zellmitte.

## E-047 Gewicht des Vorwissens bis zur Kalibrierung

01.12.2026. Bis der Validierungslauf Gewicht und Konformitätswerte mit Vorwissen am Kalibrierteil bestimmt, gilt das Gewicht 0,5. Die Menge mit Vorwissen ist dann als nicht kalibriert gekennzeichnet, auch wenn die Bildwahrscheinlichkeiten kalibriert sind.

Begründung: Eine Menge mit Vorwissen hält die Abdeckung nur, wenn die Schwelle mit Vorwissen bestimmt wurde. Das halbe Gewicht dämpft ein Vorwissen, das vor allem die Beobachtungsdichte spiegelt.

## E-048 Hinweise zum Vorwissen nur für Vorschlag und Menge

01.12.2026. „Kein Nachweis im Umkreis von 50 km“ und „Außerhalb der üblichen Beobachtungsmonate“ werden für den besten Vorschlag und die Mitglieder der Menge geprüft, die Monatsverteilung für höchstens fünf Arten. Als außerhalb gilt ein Monat mit weniger als 2 Prozent der Beobachtungen in Deutschland, wenn mindestens 50 vorliegen. Nur Hinweise zum besten Vorschlag erhöhen die Prüfpriorität.

Begründung: Hinweise zu Arten, die ohnehin nicht vorgeschlagen werden, helfen Fachleuten nicht und kosten Abfragen. Die Mindestzahl verhindert Hinweise aus zufällig wenigen Beobachtungen.

## E-049 Abgelaufene Antworten als Rückfall

01.12.2026. Ist ein Dienst abgeschaltet, offline oder nicht erreichbar, nutzt die Anwendung auch abgelaufene Antworten aus dem Zwischenspeicher. Der Beleg nennt das ursprüngliche Abrufdatum.

Begründung: Eine ältere Zählung ist für das Vorwissen besser als keine, und das Abrufdatum macht das Alter sichtbar. Im Offline-Betrieb ist der Zwischenspeicher die einzige Quelle.

## E-050 Begrenzung von Pillow in vividRGB aufgehoben

01.12.2026. vividRGB 0.1.0 verlangt Pillow unter 13, die Anwendung nutzt Pillow 13. Der Arbeitsbereich hebt die Obergrenze mit `override-dependencies` in `pyproject.toml` auf.

Begründung: vividRGB nutzt aus Pillow nur `Image` und `ImageOps` mit Funktionen, die sich in Pillow 13 nicht geändert haben. Die Tests des Adapters laufen mit Pillow 13. Ein Rückschritt auf Pillow 12 hätte die ganze Anwendung betroffen. Sobald vividRGB die Grenze anhebt, entfällt die Ausnahme.

## E-051 Arbeitsgröße und Vorschauqualität der Strukturanalyse

01.12.2026. Die Strukturanalyse rechnet in voller Qualität mit höchstens 2048 Pixeln an der langen Seite, Ausschnitten von 384 Pixeln, drei Vierteln Überlappung und Spiegelungen. Die Vorschau auf der CPU nutzt 768 Pixel, Ausschnitte von 224 Pixeln, halbe Überlappung, keine Spiegelungen und eine Kalibrierung nur mit der gewählten Ausschnittgröße.

Begründung: vividRGB rechnet in Originalgröße. Bei 12 Megapixeln entstünden über 7.000 Encoder-Aufrufe und eine Merkmalskarte von 768 MB. 2048 Pixel halten Struktur im Zentimeterbereich bei Draufsichten und passen in den Speicher einer kleinen GPU. Die Vorschau bleibt auf vier CPU-Kernen im Bereich von ein bis zwei Minuten und ist überall gekennzeichnet.

## E-052 Anpassung an die Ausschnittgröße des Encoders im Adapter

01.12.2026. Der Adapter bringt jede Eingabe an den Encoder auf ein Vielfaches seiner Ausschnittgröße, statt vividRGB zu ändern.

Begründung: vividRGB verkleinert Ausschnitte der Kalibrierung fest auf 384 Pixel. Das passt zu DINOv3 mit 16 Pixeln, nicht zu DINOv2 mit 14 Pixeln. Die Anpassung um wenige Pixel ändert die Merkmale kaum, und die Bibliothek bleibt unverändert.

## E-053 Projektion als JSON und Rückfall bei fremdem Encoder

01.12.2026. Die Projektion liegt als JSON mit PCA-Basis, Mittelwert, Farbgrenzen und Varimax-Drehung vor. Passt der Encoder eines Workers nicht zur gemeinsamen Projektion, kalibriert er neu und vermerkt `encoder_abweichend`.

Begründung: Die Ergebnisübernahme nimmt nur PNG, NPY, WebP und JSON an. Eine NPY-Datei kann nicht alle Teile aufnehmen. Ein harter Fehler bei fremdem Encoder würde Analysen in gemischten Umgebungen blockieren, der Vermerk macht die fehlende Vergleichbarkeit sichtbar.

## E-054 Clusterfarben

01.12.2026. Cluster werden nach Flächenanteil nummeriert. Die Farben sind die acht Farben nach Okabe und Ito und danach vier Farben der Palette „muted“ von Paul Tol. Die Palette steht im Protokollpaket, damit Simulator, Worker und Oberfläche dieselben Farben nutzen.

Begründung: Beide Paletten bleiben bei Farbfehlsichtigkeit unterscheidbar. Die Ordnung nach Fläche macht Cluster zwischen Läufen mit gleicher Projektion leichter vergleichbar.

## E-055 Zusammenführen je Gruppe mit Enthaltensein

01.12.2026. Rahmen aus verschiedenen Kacheln und Klassen werden je Gruppe zusammengeführt. Ein Rahmen entfällt bei einer IoU über 0,5 mit einem stärkeren Rahmen oder wenn er zu mehr als 70 Prozent in ihm liegt.

Begründung: Klassen nach Farbe und Form überlappen (eine gelbe Blüte ist oft auch ein Blütenkopf). An Kachelgrenzen liefert ein Modell abgeschnittene Teile, deren IoU mit dem ganzen Objekt klein ist, die aber fast ganz in ihm liegen. Eine reine IoU-Regel würde beide doppelt zählen.

## E-056 Zählung aus allen Markierungen, Anzeigeschwelle getrennt

01.12.2026. Erwartungswert und Intervall rechnen mit allen Markierungen ab der Mindestwahrscheinlichkeit 0,05. Die Anzeigeschwelle wirkt nur auf die Darstellung, die Zahl darüber steht als eigene Angabe daneben.

Begründung: Eine Schwelle, die die Zählung verändert, würde die Zahl je nach Einstellung stillschweigend verschieben. Mit allen Wahrscheinlichkeiten ist der Erwartungswert bei kalibrierten Werten unverzerrt.

## E-057 Intervall der Poisson-Binomial-Verteilung

01.12.2026. Das Intervall ist das zentrale 90-Prozent-Intervall der Poisson-Binomial-Verteilung, bis 4.000 Markierungen exakt, darüber über die Normalnäherung.

Begründung: Die exakte Faltung kostet quadratisch viel Zeit und bleibt bis 4.000 Markierungen unter einer Sekunde. Darüber ist die Normalnäherung auf wenige Zähler genau, wie ein Test am Übergang zeigt. 90 Prozent entsprechen dem Standard der Vorhersagemengen.

## E-058 Korrigierte Zählung und Dichte beim Abruf

01.12.2026. Korrigierte Zählung und Dichte werden nicht gespeichert, sondern bei jedem Abruf aus Markierungen, Maßstab und Probefläche berechnet. Korrekturen beziehen sich auf die Markierungen des aktuellen Auftrags und auf ergänzte Markierungen.

Begründung: Fachleute ändern Markierungen einzeln. Eine gespeicherte Summe müsste bei jeder Änderung nachgeführt werden und könnte veralten. Die Rechnung ist schnell, und das Protokoll hält jede Änderung fest.

## E-059 Maßstab als quadratischer Rahmen

01.12.2026. Der Maßstab im Bild ist ein quadratischer Rahmen mit vier Ecken in Pixeln und bekannter Kantenlänge. Die Fläche ist das Quadrat der Kantenlänge, gezählt wird innerhalb des Rahmens.

Begründung: Zählrahmen sind in der Vegetationskunde üblich. Mit vier Ecken bleibt die Zählung auch bei schräger Aufnahme auf den Rahmen beschränkt, ohne eine Entzerrung vorauszusetzen.

## E-060 Luftbilder auf 10 cm Bodenauflösung bringen

01.12.2026. Ist die Bodenauflösung bekannt und weicht sie um mehr als den Faktor 1,3 von 10 cm ab, bringt der Worker das Bild vor der Kronenerkennung auf 10 cm. Die lange Seite bleibt höchstens 16.384 Pixel. Ohne Bodenauflösung rechnet er in Originalgröße.

Begründung: Das RetinaNet von DeepForest wurde an Orthofotos mit etwa 10 cm Bodenauflösung trainiert und erkennt Kronen in einer bestimmten Pixelgröße. Drohnenbilder mit 2 cm oder Orthofotos mit 20 cm je Pixel zeigen Kronen fünfmal größer oder halb so groß. Die Toleranz verhindert Umrechnungen ohne Nutzen, die Obergrenze hält den Speicher bei großen Orthofotos beherrschbar.

## E-061 Abgeschnittene Rahmen beim Zusammenführen nachrangig

01.12.2026. Beim Zusammenführen über Kachelgrenzen kommen Rahmen, die an einen inneren Kachelrand stoßen, nach allen anderen an die Reihe. Das gilt für Kronen und für die Objekterkennung. Kronen werden mit einer IoU von 0,15 zusammengeführt, Kacheln sind 400 Pixel groß und überlappen zu einem Viertel.

Begründung: Ein Modell kann einer halben Krone denselben Wert geben wie der ganzen. Bei Gleichstand blieb sonst der abgeschnittene Rahmen stehen und verdrängte über die Regel des Enthaltenseins den vollständigen. Der Test mit Kronen auf Kachelgrenzen hat diesen Fall gezeigt. 400 Pixel entsprechen der Eingabegröße, mit der DeepForest trainiert wurde, die kleine IoU folgt der Voreinstellung von DeepForest für gekachelte Vorhersagen.

## E-062 Kronen als Rahmen mit Ellipsenfläche

01.12.2026. Kronen werden als Rahmen gespeichert, das Polygon im Bezugssystem und in WGS84 ist der umgerechnete Rahmen. Die Kronenfläche ist die Ellipse im Rahmen (π/4 · Breite · Höhe).

Begründung: DeepForest liefert keine Umrisse. Ein erfundener Umriss täuschte eine Genauigkeit vor, die das Modell nicht hat. Die Ellipse kommt runden Kronen näher als der Rahmen, der ihre Fläche um etwa 27 Prozent überschätzt. Die Annahme steht in jeder Antwort.

## E-063 Kronen je Hektar über die ganze Bildfläche

01.12.2026. Kronen je Hektar beziehen sich auf die ganze Bildfläche aus Pixelzahl und Bodenauflösung. Das Intervall ist das Intervall der Zählung geteilt durch die Fläche. Das Histogramm der Kronenflächen hat feste Klassen von 0 bis 320 Quadratmetern und mehr und zeigt je Klasse die erwartete Zahl und die Zahl über der Anzeigeschwelle.

Begründung: Eine Maske gültiger Bildpunkte gibt es nicht in jedem Orthofoto, und ihre Erkennung wäre eine eigene Fehlerquelle. Die Annahme ist ausgewiesen. Feste Klassen machen Histogramme verschiedener Bilder vergleichbar, die erwartete Zahl folgt derselben Logik wie die Zählung.

## E-064 GeoJSON nur in WGS84 und Bodenauflösung als Angabe

01.12.2026. Der Export der Kronen ist GeoJSON nach RFC 7946 in WGS84. Bilder ohne Georeferenz erhalten `409 keine_georeferenz`. Fachleute können die Bodenauflösung nur für Bilder ohne Georeferenz angeben. Flächen und Dichte folgen der Angabe sofort, die Erkennung erst nach neuer Anforderung.

Begründung: RFC 7946 sieht nur WGS84 vor, und Programme für Geodaten lesen diese Form ohne Rückfragen. Das Bezugssystem des Bildes steht als Eigenschaft der Sammlung und im Polygon der Datenbank. Die Georeferenz eines GeoTIFF ist genauer als jede Angabe und wird deshalb nicht überschrieben. Eine sofortige Neuberechnung der Erkennung bei jeder Angabe würde GPU-Zeit verbrauchen, ohne dass sie angefordert wurde.

## E-065 Ausschnitte je Cluster nach Mehrheit im Fenster

01.12.2026. Für die Vorschläge je Cluster wählt die Anwendung bis zu drei nicht überlappende Quadrate mit 15 Prozent der kurzen Bildseite, in denen der Cluster die Mehrheit hat, sonst das beste Quadrat mit mindestens einem Viertel Anteil. Cluster unter 5 Prozent Fläche erhalten keine Ausschnitte.

Begründung: Die Artbestimmung braucht einen Ausschnitt, der überwiegend den Cluster zeigt. Cluster in Wiesen sind räumlich zerklüftet, eine strengere Schwelle ließ im Test viele Cluster ohne Ausschnitt. Der Anteil im Ausschnitt steht im Auftrag und lässt sich später auswerten. Drei Ausschnitte begrenzen die GPU-Zeit auf höchstens 36 Bestimmungen je Foto.

## E-066 Vorschläge je Cluster als Mittel über Ausschnitte, ohne Prüfliste und Vorwissen

01.12.2026. Der Vorschlag für ein Taxon ist die mittlere Wahrscheinlichkeit über alle Ausschnitte des Clusters, fehlende Taxa zählen null. Ausschnitte für Cluster gehen nicht in die Prüfliste der Artbestimmung, das Vorwissen wird auf sie nicht angewandt.

Begründung: Das Mittel belohnt Taxa, die in mehreren Ausschnitten auftauchen, und bleibt eine Wahrscheinlichkeit zwischen null und eins. Die Ausschnitte sind Hilfsmittel für die Benennung durch Fachleute und keine Funde. In der Prüfliste würden sie die Arbeit an echten Bestimmungen verdrängen.

## E-067 Gemeinsame Cluster über Zentren des Quellbildes

01.12.2026. Gemeinsame Cluster einer Erhebung entstehen, indem die Bildpunkte weiterer Bilder den mittleren Merkmalen je Cluster eines Quellbildes zugeordnet werden. Nummern und Farben bleiben gleich, auch bei Anteil null. Die Benennung gilt für alle Ergebnisse der geteilten Projektion.

Begründung: Ein gemeinsames Clustering über alle Bilder bräuchte alle Merkmalskarten gleichzeitig und einen eigenen Auftrag über mehrere Fotos. Die Zuordnung zum nächsten Zentrum ist schnell, reproduzierbar und nutzt die vorhandene geteilte Projektion. vividRGB bleibt unverändert, die Zentren rechnet der Adapter aus Merkmalen und Clusternummern.

## E-068 Deckungsklassen fest im Code, Schatten und Sonstiges ausgeschlossen

01.12.2026. Die Deckungsklassen Gräser, Kräuter in Blüte, Kräuter ohne Blüte, Gehölz, Moos, Streu, offener Boden, Schatten und Sonstiges stehen fest im Code. Schatten, Sonstiges und nicht benannte Cluster zählen nicht zu Matrix, Ordination und Indizes und erscheinen als ausgeschlossene Anteile.

Begründung: Feste Schlüssel machen Erhebungen untereinander vergleichbar. Schatten ist keine Vegetation und würde Unterschiede zwischen Probeflächen vortäuschen, die nur vom Licht kommen. Offener Boden und Streu sind in der Vegetationskunde übliche Deckungsangaben und bleiben in der Matrix.

## E-069 Ordination als PCA auf Hellinger-Anteilen, ohne NMDS

01.12.2026. Die Ordination ist eine PCA auf Hellinger-transformierten Anteilen ab drei Probeflächen und zwei Klassen. NMDS ist nicht umgesetzt. Die Unähnlichkeit ist Bray-Curtis auf den unveränderten Flächenanteilen.

Begründung: Die Hellinger-Transformation macht die euklidische Distanz der PCA für Zusammensetzungsdaten geeignet (Legendre und Gallagher 2001). NMDS gibt es mit erlaubter Lizenz vor allem in scikit-learn, das die Anwendung sonst nicht braucht, und das Ergebnis hängt vom Startwert ab. Bray-Curtis auf Anteilen ist das übliche Maß für Deckungsdaten.

## E-070 Bootstrap über Probeflächen mit festem Startwert

01.12.2026. Das Intervall der mittleren Dichte einer Erhebung ist das Perzentilintervall eines Bootstraps über die Dichten der Probeflächen, mit 2.000 Wiederholungen und festem Startwert als Voreinstellung. Der Standardfehler ist s / √n.

Begründung: Dichten je Probefläche sind schief verteilt und oft null. Der Bootstrap braucht keine Normalverteilung und ist mit festem Startwert reproduzierbar. Das Perzentilintervall ist einfach zu erklären. Die Grenzen bei wenigen Probeflächen stehen als Hinweis in der Antwort.

## E-071 Eine Probefläche mit exaktem Poisson-Intervall

01.12.2026. Bei nur einer Probefläche gilt das exakte Poisson-Intervall nach Garwood für die gerundete Zählung, geteilt durch die Fläche. Die Grenzen entstehen durch Intervallhalbierung über die Verteilungsfunktion der Poisson-Verteilung, ohne zusätzliche Bibliothek.

Begründung: Ein Bootstrap über einen Wert ergibt ein Intervall der Breite null und täuscht Sicherheit vor. Das Poisson-Intervall ist die übliche Untergrenze der Unsicherheit einer Zählung. Die Werte stimmen mit den Quantilen der Chi-Quadrat-Verteilung überein, geprüft mit mpmath.

## E-072 Hochrechnung nur mit Stichprobenplan und Gesamtfläche

01.12.2026. Eine Hochrechnung auf die Gesamtfläche gibt es nur bei zufälligem oder systematischem Plan und angegebener Gesamtfläche. Bei gelegentlichen Fotos verweigert die Schnittstelle sie mit Hinweis.

Begründung: Ohne Plan sind fotografierte Stellen keine Stichprobe des Gebiets, Fotografierende wählen auffällige Stellen. Eine Zahl für das ganze Gebiet wäre dann eine Behauptung ohne Grundlage.

## E-073 Korrektur um die Erkennungsleistung nur auf Anforderung

01.12.2026. Die Korrektur mit Präzision durch Trefferquote ist nur mit `correct_detection` aktiv und als Modellannahme gekennzeichnet. Die Leistung kommt aus dem Modellregister als Zählung richtig und falsch Positiver und falsch Negativer. Im Bootstrap werden Präzision und Trefferquote aus Beta-Verteilungen mit Gleichverteilung als Vorwissen gezogen.

Begründung: Die Korrektur hängt davon ab, dass der Prüfsatz den eigenen Fotos ähnelt, das ist nicht selbstverständlich. Als Voreinstellung bleibt die unkorrigierte Dichte mit dem ehrlichen Hinweis, dass sie eine Untergrenze ist. Mit Zählungen statt fester Raten geht die Unsicherheit eines kleinen Prüfsatzes in das Intervall ein.

## E-074 Mehrere Draufsichten einer Probefläche gepoolt

01.12.2026. Hat eine Probefläche mehrere Draufsichten, ist ihre Dichte die Summe der Zählungen geteilt durch die Summe der Flächen. Eine korrigierte Zählung ersetzt die automatische.

Begründung: Mehrere Fotos einer Fläche sind Teilflächen derselben Stichprobeneinheit und keine unabhängigen Probeflächen. Das Pooling gewichtet nach Fläche, und der Bootstrap bleibt bei den Probeflächen als Einheit.

## E-075 Landbedeckung über Bereichsabfragen auf WorldCover

01.12.2026. Die Landbedeckung kommt aus ESA WorldCover 10 m 2021 v200 (CC BY 4.0). Feldblick liest den Kopf der Cloud-optimierten GeoTIFF-Datei und nur die internen Kacheln um den Ort über HTTP-Range-Anfragen, mit tifffile zum Lesen und Entpacken. Bytebereiche liegen als Dateien im Zwischenspeicher, ihr Eintrag mit Prüfsumme in `external_cache`. Die Flächenanteile im Umkreis von 250 m sind mit der Fläche jedes Pixels in der UTM-Zone des Ortes gewichtet.

Begründung: Eine Datei hat über 100 MB, der Datensatz für Deutschland mehrere GB. Bereichsabfragen brauchen je Ort einige hundert KB und verraten dem Dienst nur eine Kachel von rund 9,5 mal 6 km. tifffile (BSD-3-Clause) ist bereits Abhängigkeit, GDAL oder rasterio wären eine schwere zusätzliche Abhängigkeit für eine einzige Leseoperation. Die Gewichtung in UTM vermeidet den Fehler, der entsteht, wenn Pixel in Grad als gleich groß gelten.

## E-076 Eigener Schutzgebietsimport statt Gartway Geoimport

01.12.2026. Der Import der Schutzgebiete ist eine kleine eigene Umsetzung mit httpx (WFS 2.0 `GetFeature` als GeoJSON, seitenweise) und PostGIS (`ST_GeomFromGeoJSON`, `ST_MakeValid`, `ST_Multi`). OWSLib und GDAL werden nicht benötigt.

Begründung: Für eine Abfrage im GeoJSON-Format reichen wenige Zeilen über den vorhandenen HTTP-Client, der sich in Tests durch eine Attrappe ersetzen lässt.

## E-077 Schutzgebietsimport gegen eine nachgebaute Antwort geprüft

01.12.2026. Der WFS des BfN antwortete bei der Entwicklung mit „Zugriff verweigert“ (HTTP 403). Die Ebenennamen stammen deshalb aus der öffentlichen Beschreibung des Dienstes und lassen sich beim Aufruf überschreiben. Der Test nutzt eine von Hand gebaute Antwort im üblichen GeoJSON-Format von WFS-Servern, als solche gekennzeichnet. Der Import erkennt vertauschte Achsen an den Wertebereichen für Deutschland.

Begründung: Eine erfundene Aufzeichnung als echte auszugeben wäre eine ungeprüfte Behauptung. Der erste echte Lauf von `make geodaten` beim Betreiber prüft die Namen, das Manifest hält das Ergebnis fest.

## E-078 Höhe und CLC5 weggelassen

01.12.2026. Der Kontext enthält keine Höhe und keine Landbedeckung aus CLC5-2018. `elevation` steht mit dem Status `nicht_erhoben` in der Antwort.

Begründung: Ein Höhenmodell, das sich über Bereichsabfragen lesen lässt, gibt es als Copernicus DEM unter einer eigenen Lizenz, die nicht zu den zugelassenen gehört. Die offenen Höhenmodelle des Bundes und der Länder unter dl-de/by-2-0 werden überwiegend als Kacheln zum Herunterladen angeboten. CLC5 deckt sich in der Aussage weitgehend mit WorldCover. Beide lassen sich später als Import ergänzen.

## E-079 Widerspruch zwischen Foto und Landbedeckung wird angezeigt, nicht aufgelöst

01.12.2026. Der Lebensraumvorschlag aus dem Foto wird mit der Landbedeckung abgeglichen. Welche Lebensraumtypen zu welcher Klasse passen, steht in `config/analysewege.yaml`. Gezählt werden die Klasse am Ort und jede Klasse mit mindestens 20 Prozent Fläche im Umkreis. Unter 40 Prozent Wahrscheinlichkeit wird nicht abgeglichen. Bei einem Widerspruch hält der Kontext beide Angaben und einen Satz fest und wählt keine aus.

Begründung: Beide Quellen irren auf verschiedene Weise. Satellitendaten mit 10 m Auflösung übersehen schmale Strukturen wie Blühstreifen und Hecken, das Foto zeigt nur einen Ausschnitt. Ein Widerspruch ist eine Information für die Fachleute und kein Fehler, den die Anwendung still beheben sollte.

## E-080 Kontext für jedes Foto mit Ort, Lebensraumvorschlag nur für Schräg- und Landschaftsfotos

01.12.2026. Die Aufgabe `habitat_context` steht in jedem Analyseweg. Ohne Aufnahmeort endet sie ohne Kontext. Die Einstufung in Lebensraumtypen läuft nur für Schrägaufnahmen und Landschaftsfotos. Das Testpaket sperrt jeden Netzzugriff über den Client für externe Dienste, Tests setzen ihre eigenen Attrappen ein.

Begründung: Landbedeckung und Schutzgebiete gehören zu jedem Fundort, auch zu Nahaufnahmen. Eine Nahaufnahme einer Blüte oder eine Draufsicht zeigt dagegen keinen Lebensraum, eine Einstufung wäre geraten. Die Sperre im Testpaket stellt sicher, dass kein Test unbemerkt einen echten Dienst anfragt.

## E-081 Ein gemeinsamer Client mit Begrenzung je Host

01.12.2026. Alle Anfragen an externe Dienste laufen über einen httpx-Client mit eigenem Transport. Er begrenzt je Host die gleichzeitigen Anfragen und den Abstand zwischen ihnen und wiederholt vorübergehende Fehler höchstens dreimal mit wachsender Pause unter Beachtung von `Retry-After`. Die Grenzen liegen unter den veröffentlichten Grenzen der Dienste.

Begründung: Ein Transport wirkt für jeden Aufrufer gleich, auch für Aufgaben, die mehrere Dienste nacheinander abfragen. Die Begrenzung je Host statt je Aufgabe verhindert, dass parallele Aufträge einen Dienst überlasten. Der Zustand gilt je Ereignisschleife, weil asyncio-Semaphoren an ihre Schleife gebunden sind.

## E-082 GloBI mit einzelnen Beobachtungen und `hasParasite`

01.12.2026. GloBI wird mit `includeObservations=true` abgefragt. Für „parasitiert von“ dient der Typ `hasParasite`, weil die API `parasitizedBy` mit HTTP 500 beantwortet.

Begründung: Ohne einzelne Beobachtungen liefert GloBI keine Quellenangaben, eine Interaktion ohne Studie wäre aber kein Beleg. Die Grenze von 500 Beobachtungen je Art hält die Antworten klein, die Zusammenfassung weist eine gekürzte Abfrage aus.

## E-083 EoL nur als Verweis

01.12.2026. Die klassische EoL-API (Version 1) ist erreichbar und wird für Seitenkennung und Verweis genutzt. Texte werden nur mit CC0, gemeinfrei oder CC BY übernommen, auf Deutsch oder Englisch.

Begründung: Bei den geprüften Arten standen alle Texte unter CC BY-SA oder CC BY-NC. Beides gehört nicht zu den zugelassenen Lizenzen. Ein Verweis auf die Seite gibt Fachleuten den Zugang, ohne fremde Texte unter unpassender Lizenz weiterzugeben.

## E-084 Gefährdungskategorie nur als Angabe der IUCN über GBIF

01.12.2026. Die Gefährdungskategorie stammt aus dem Datensatz der IUCN Red List über GBIF (CC BY 4.0, DOI 10.15468/0qnb58) und erscheint immer als „laut IUCN Red List, über GBIF“. Rote Listen der Länder werden nicht abgefragt.

Begründung: Die Kategorie ist eine Bewertung der IUCN, keine von Feldblick. Die Quelle gehört deshalb zur Angabe. Nationale Rote Listen haben je Land eigene Lizenzen und Schnittstellen und sind ein eigenes Thema.

## E-085 Taxoninformationen als App-Aufgabe mit Namen, ohne Ort

01.12.2026. GBIF, GloBI und EoL werden je Taxon in der App-Aufgabe `taxon_info` abgefragt, nur mit dem wissenschaftlichen Namen oder dem GBIF-Schlüssel. Das Ergebnis liegt je Dienst in `taxon_source`, jede Antwort als Beleg in `evidence`. Fehlende Angaben am Taxon werden ergänzt, vorhandene Namen bleiben.

Begründung: Die Informationen hängen am Taxon, nicht am Foto, und gelten für alle Projekte. Ohne Ortsangabe entsteht kein Bezug zu einem Fundort. Die Aufgabe im App-Worker hält Wartezeiten externer Dienste aus der Anfrage der Oberfläche heraus.

## E-086 Dienst-Attrappen mit echten Aufzeichnungen

01.12.2026. `tools/dienst-attrappen` enthält am 01.12.2026 aufgezeichnete Antworten von GBIF, GloBI und EoL für zwei Arten, gekürzt und dokumentiert. Die Attrappe für das ortsbezogene Vorwissen ist aus der Anwendung in dieses Paket umgezogen.

Begründung: Echte Antworten prüfen die Auswertung gegen das tatsächliche Format, etwa fehlende Quellenangaben ohne einzelne Beobachtungen oder die Lizenzen der EoL-Texte. Die Attrappen gehören nicht in die Anwendung, die ohne sie ausgeliefert wird.

## E-087 Eigener Client für OpenAI-kompatible Endpunkte

01.12.2026. Feldblick spricht Sprachmodelle über einen eigenen, schmalen Client mit httpx an (`feldblick.llm.client`). Ein SDK eines Anbieters wird nicht eingebunden.
Begründung: Der Client braucht nur zwei Endpunkte, Zeitgrenzen, Begrenzung gleichzeitiger Aufrufe, strukturierte Ausgabe und Streaming. Das sind gut 300 Zeilen, die vollständig geprüft sind. Ein eigener Client hält die Abhängigkeiten klein und funktioniert mit llama.cpp, vLLM und anderen Servern gleich.

## E-088 Genau ein zweiter Versuch bei ungültiger Struktur

01.12.2026. Ist eine strukturierte Antwort kein gültiges JSON oder verletzt sie das Schema, sendet der Client die fehlerhafte Antwort mit einem kurzen Hinweis zurück und versucht es ein zweites Mal. Danach gilt `modell_struktur`.

Begründung: Lokale Modelle halten das Schema meist durch eine Grammatik ein, gelegentlich bricht eine Antwort an der Tokengrenze ab. Ein zweiter Versuch fängt das ab. Mehr Versuche kosten Zeit und Tokens, ohne die Ursache zu beheben.

## E-089 Simulator statt Modell in Tests und Demo

01.12.2026. `tools/llm-simulator` beantwortet Anfragen deterministisch aus dem Belegpaket und kennt Szenarien für Halluzination, falsche Belegmarken, eingeschleuste Anweisungen, Verzögerung, Fehler, ungültige Struktur und Abbruch.

Begründung: Die Belegprüfung muss gegen Fehler geprüft werden, die ein echtes Modell nur selten und nicht vorhersagbar macht. Tests mit Modell wären langsam und nicht reproduzierbar. Der Simulator ersetzt die Messung mit echtem Modell nicht, die in `docs/sprachmodell.md` steht.

## E-090 llama.cpp mit Qwen3-4B-Instruct-2507 auf der CPU

01.12.2026. Die lokale Laufzeit ist der llama.cpp-Server (MIT) mit Qwen3-4B-Instruct-2507 (Apache-2.0) als GGUF in Q4_K_M, beides mit Prüfsumme festgelegt.

Begründung: llama.cpp läuft ohne GPU, setzt JSON-Schemata über Grammatiken durch und bietet einen OpenAI-kompatiblen Endpunkt. Das Modell steht unter einer freien Lizenz, schreibt ordentliches Deutsch, ist als Datei 2,5 GB groß und hat keinen Denkmodus, der Antworten verlängert. Größere Modelle sind für die GPU vorgesehen und nicht geprüft.

## E-091 Belegpaket aus Sätzen, die Feldblick selbst bildet

01.12.2026. Das Sprachmodell erhält keine Rohdaten, sondern kurze Sätze in Deutsch und Englisch, die Feldblick aus gespeicherten Ergebnissen bildet. Jeder Satz führt die enthaltenen Namen und Zahlen mit.

Begründung: Die Prüfung braucht eine feste Grundlage, gegen die sie Zahlen, Namen und Wortlaut vergleicht. Vorformulierte Sätze legen die Form der Angaben fest, etwa „automatisch vorgeschlagen und nicht bestätigt“ oder „laut BfN“, und machen die Aufgabe des Modells klein genug für ein Modell mit 4 Milliarden Parametern auf der CPU.

## E-092 Prüfung jedes Satzes mit festen Regeln statt eines zweiten Modells

01.12.2026. Ob ein Satz belegt ist, entscheidet eine regelbasierte Prüfung (Marken, Wortüberdeckung, Zahlen, Namen, Vorschläge, Schutzangaben, Empfehlungen, verdächtige Belege). Ein zweites Modell als Prüfer wird nicht eingesetzt.

Begründung: Feste Regeln sind nachvollziehbar, reproduzierbar und für jeden Befund einzeln testbar. Ein Prüfmodell hätte dieselben Schwächen wie das erzeugende. Die Regeln sind bewusst streng, ein entfernter guter Satz kostet weniger als ein stehengebliebener falscher.

## E-093 Verdächtige Einträge bleiben im Paket und tragen keinen Satz

01.12.2026. Einträge mit anweisungsähnlichem Text werden markiert, aber nicht aus dem Paket entfernt. Ein Satz, der sich nur auf solche Einträge stützt, besteht die Prüfung nicht. Freitext steht immer als Zitat im Eintrag.

Begründung: Die Erkennung von Anweisungen ist unscharf. Ein harmloser Text mit dem Wort „schreibe“ soll nicht verschwinden, darf aber auch keinen Satz allein tragen. Zusammen mit dem Prompt und der Prüfung auf Schutzangaben fängt das eingeschleuste Anweisungen zweifach ab.

## E-094 Bearbeitung als neue Version, geprüft und markiert

01.12.2026. Eine Bearbeitung durch die Projektleitung legt eine neue Version an und wird gegen dasselbe Belegpaket geprüft. Nicht belegte Sätze bleiben in der bearbeiteten Fassung stehen und sind markiert. Freigegeben wird eine bestimmte Version.

Begründung: Fachleute dürfen Sätze ergänzen, die über die Belege hinausgehen, sollen aber sehen, welche das sind. Die frühere Version bleibt erhalten, damit nachvollziehbar ist, was automatisch entstand und was bearbeitet wurde.

## E-095 Status der Erhebung nur vorwärts

01.12.2026. Erhebungen gehen von geplant über laufend zu abgeschlossen. Ein Rückweg ist nicht vorgesehen. Abgeschlossene Erhebungen nehmen nur noch Begutachtungen an.

Begründung: Exporte, Beschreibungen und Dichteschätzungen beziehen sich auf den Stand einer abgeschlossenen Erhebung. Wäre sie wieder zu öffnen, wären freigegebene Ergebnisse nicht mehr reproduzierbar. Fachleute können Bestimmungen weiter prüfen, weil sich dabei der Datenbestand nicht ändert, nur seine Bewertung.

## E-096 Eigene Geometrie für Stichprobenpläne

01.12.2026. Raster und Zufallsplan rechnen mit einer kleinen eigenen Geometrie in UTM (Punkt im Polygon, Quadrat im Gebiet, Fläche, Schwerpunkt, Drehung). Gültigkeit von Eingaben und Flächen in der Datenbank prüft PostGIS. shapely wird nicht eingesetzt.

Begründung: shapely bringt GEOS unter LGPL-2.1 mit, das liegt außerhalb der erlaubten Lizenzen (E-014). Die benötigten Operationen sind wenige und mit Löchern und Einbuchtungen getestet. Die Pläne bleiben ohne Datenbank prüfbar und wiederholbar.

## E-097 Systematische Stichprobe mit zufälligem Start

01.12.2026. Das Raster wird mit dem Startwert um einen zufälligen Versatz bis zu einem Rasterabstand verschoben. Der Zufallsplan zieht gleichverteilt mit Ablehnung bei zu geringem Abstand.

Begründung: Ein Raster mit festem Ursprung wäre eine willkürliche Auswahl. Mit zufälligem Start ist jede Stelle des Gebiets mit gleicher Wahrscheinlichkeit erfasst, das ist die Annahme der Hochrechnung. Der Mindestabstand beim Zufallsplan verhindert überlappende Flächen und räumlich gehäufte Stichproben.

## E-098 Zuordnung mit Puffer aus der Ortsgenauigkeit

01.12.2026. Ein Foto außerhalb aller Probeflächen wird der nächsten Fläche im Puffer seiner Ortsgenauigkeit zugeordnet, höchstens 30 m. Mehrdeutige Fälle werden gemeldet, Zuordnungen von Hand nie überschrieben.

Begründung: Telefone geben Orte mit einigen Metern Abweichung an, Probeflächen sind oft nur einen Quadratmeter groß. Ohne Puffer fielen viele Fotos aus der Fläche, ohne Obergrenze würden ungenaue Orte beliebig weit zugeordnet. Fachleute vor Ort wissen es besser als das GPS, ihre Zuordnung gilt, die Abweichung bleibt sichtbar.

## E-099 Zufallsstichprobe als Prüfteil, Prüfliste als Kalibrierteil

01.12.2026. Begutachtungen aus der Zufallsstichprobe stehen im Prüfteil des Begutachtungs-Prüfsatzes, alle anderen im Kalibrierteil. Die Kennzahl im Betrieb rechnet nur auf der Stichprobe.

Begründung: Die Prüfliste ist nach Unsicherheit ausgewählt. Eine Genauigkeit auf ihr unterschätzt die Genauigkeit im Ganzen. Nur die Stichprobe ist unabhängig vom Ergebnis gezogen und erlaubt eine unverzerrte Schätzung. Für die Kalibrierung sind die unsicheren Fälle dagegen nützlich.

## E-100 Vier-Augen-Prüfung für Artbestimmungen

01.12.2026. Die einstellbare Vier-Augen-Prüfung gilt für Artbestimmungen. Markierungen, Cluster und Aufnahmeart wirken sofort.

Begründung: Bestätigte Bestimmungen gehen als menschliche Beobachtung in den Darwin-Core-Export, in Beschreibungen und Kennzahlen. Markierungen sind zahlreich und fein, eine Zweitprüfung jeder einzelnen würde die Begutachtung lähmen. Sie stehen trotzdem mit Person und Kommentar in Begutachtung und Audit.

## E-101 Wilson-Intervall für die Bestätigungsquote

01.12.2026. Das Intervall der Bestätigungsquote folgt Wilson.

Begründung: Die Stichprobe ist anfangs klein und die Quote liegt oft nahe eins. Das einfache Normalintervall wird dort zu schmal oder reicht über eins hinaus. Wilson bleibt im Bereich von null bis eins und hält die Überdeckung auch bei wenigen Fällen.

## E-102 Anzeigefassung statt Original im Export

01.12.2026. Exporte enthalten die Anzeigefassung der Fotos (WebP, höchstens 2560 Pixel, ohne Metadaten), nicht das Original.

Begründung: Originale tragen vollständige EXIF-Daten mit genauem Ort, Gerätekennungen und Zeit. Ein verallgemeinerter Export würde den Ort über die Bilddatei verraten. Die Anzeigefassung ist gedreht und frei von Metadaten. Orthofotos mit vielen Gigapixeln gehören ohnehin nicht in ein Austauscharchiv. Die Prüfsumme des Originals steht in `fotos.csv`, damit sich Original und Export zuordnen lassen.

## E-103 Fachleute im Export nur mit Kennung

01.12.2026. `identifiedBy` nennt bei bestätigten Bestimmungen eine Kennung je Person und Projekt („Fachperson 1a2b3c4d“), keinen Namen.

Begründung: Das System erfasst keine Einwilligung, Namen in veröffentlichte Datensätze zu schreiben. Die Kennung ist innerhalb des Projekts stabil, zwischen Projekten nicht verknüpfbar und lässt sich über das Audit der Person zuordnen. Wer Namen veröffentlichen will, ergänzt sie nach Einwilligung im Zielsystem.

## E-104 Drei Ebenen von Ereignissen im Darwin Core Archive

01.12.2026. Der Ereignis-Kern hat die Ebenen Erhebung, Probefläche und Foto. Fundmeldungen hängen am Foto, Deckung und Dichte an der Probefläche, Schätzung und Hochrechnung an der Erhebung.

Begründung: Das entspricht dem Stichprobenaufbau, wie ihn das GBIF-Modell für Stichprobenereignisse vorsieht, und hält Stichprobengröße und Aufwand an der Ebene, auf der sie gelten. Ein Foto ist das kleinste Ereignis mit eigenem Ort und eigener Zeit. Fotos ohne Probefläche hängen an der Erhebung.

## E-105 Sensible Taxa erzwingen die Verallgemeinerung des ganzen Exports

01.12.2026. Kommt ein als sensibel markiertes Taxon in einem Export vor, werden alle Orte des Exports verallgemeinert, nicht nur die Fundmeldung.

Begründung: Im Ereignis-Kern steht der Ort am Ereignis, nicht an der Fundmeldung. Foto, Probefläche und Erhebung verraten den Fundort gemeinsam. Eine Verallgemeinerung nur der betroffenen Ereignisse ließe sich über die Elternereignisse umgehen. Der Hinweis im Ergebnis macht den Grund sichtbar.

## E-106 Lizenz von Nachweis und Foto getrennt prüfen

01.12.2026. In Satz 1 müssen Nachweis und Foto jeweils CC0 1.0 oder CC BY 4.0 tragen. Der Filter der GBIF-Abfrage allein genügt nicht.

Begründung: Bei iNaturalist tragen Fotos eine eigene Lizenz. Schon die ersten Ergebnisse der Abfrage zeigten einen Nachweis unter CC BY 4.0 mit Fotos unter CC BY-NC 4.0. Der Filter der Abfrage wirkt nur auf den Nachweis.

## E-107 Fotos von iNaturalist in der Größe medium

01.12.2026. Satz 1 lädt die Fotos in der Größe `medium` (längste Kante 500 Pixel) statt im Original.

Begründung: Die Modelle der Artbestimmung rechnen auf 224 oder 448 Pixeln. Größere Fotos verbessern die Messung nicht, kosten aber ein Vielfaches an Übertragung und Speicher. Die Adresse im Manifest nennt die genutzte Größe, die Prüfsumme gilt für genau diese Datei.

## E-108 Kronenkacheln über HTTP-Range-Anfragen

01.12.2026. Satz 2 liest die RGB-Kacheln einzeln aus `evaluation.zip` über Range-Anfragen.

Begründung: Das Archiv ist 3,9 GB groß und enthält vor allem LiDAR, Hyperspektral- und Höhendaten. Gebraucht werden nur die RGB-Kacheln mit Annotation. Zenodo beantwortet Range-Anfragen, und das ZIP-Format erlaubt das Lesen einzelner Einträge über das Inhaltsverzeichnis am Ende.

## E-109 Blütenzählung mit dem Eindhoven Wildflower Dataset

01.12.2026. Satz 4 nutzt das Eindhoven Wildflower Dataset (CC BY 4.0) mit 60 Fotos aus Grünland, Acker und Straßenrand.

Begründung: Die Suche am 01.12.2026 fand diesen Datensatz als einzigen mit geprüfter offener Lizenz, Draufsichten auf etwa einen Quadratmeter und einem Rahmen je Blüte. Damit gilt die Blütenzählung als messbar. Die Rahmen sind für die Artbestimmung gezogen, kleine Blüten fehlen oft, das Datenblatt nennt das. Die Fotos sind groß (rund 15 MB), daher nur eine Stichprobe.

## E-110 Sichtprüfung der Aufnahmearten als Datei im Repository

01.12.2026. Die Entscheidungen der Sichtprüfung für Satz 3 stehen in `daten/pruefsaetze/aufnahmearten/sichtpruefung.json` mit Klasse und Grund je Kandidat.

Begründung: So ist nachvollziehbar, welches Label aus der Quelle kommt und welches nach Ansicht geändert wurde, und ein neuer Bau ergibt denselben Satz. Die Labels bleiben vorläufig, bis eine Fachperson sie prüft.

## E-111 Fotos bei Namensgleichheit mit einem Prüfbegriff auslassen

01.12.2026. Fotos von Personen, deren Name einen Bestandteil enthält, der mit einem Suchbegriff der Prüfung auf Werkzeugvermerke zusammenfällt, werden in Satz 1 nicht aufgenommen. Der Code vergleicht nur Prüfsummen der Namensbestandteile.

Begründung: Die Urheberangabe eines Fotos unter CC BY darf nicht verändert werden, und die Prüfung auf Vermerke soll ohne Ausnahmeliste auskommen. Betroffen sind die Nachweise einer Person. Ihre Zahl steht im Manifest unter `abgewiesen.name`, an ihre Stelle treten die nächsten passenden Nachweise derselben Art.

## E-112 Validierung über die Warteschlange des Betriebs

01.12.2026. Ein Validierungslauf legt je Prüfsatzeintrag einen gewöhnlichen Analyseauftrag mit den Parametern des Betriebs an. Der Worker holt das Bild über die signierte Eingabe aus dem Verzeichnis der Prüfsätze, die Anwendung übernimmt das Ergebnis als Zeile in `validation_result` statt in die Tabellen eines Fotos.

Begründung: So misst der Lauf genau den Weg, den Fotos nehmen, auf dem Simulator, der CPU oder der GPU nach Bedarf, mit Laufzeit, GPU-Sekunden und Kosten aus derselben Abrechnung. Ein eigener Prüfweg neben dem Betrieb würde andere Parameter oder andere Vorverarbeitung messen können. Metadaten gehen dabei nicht als Kontext mit, damit kein Label über Dateinamen oder Hinweise in die Analyse gelangt.

## E-113 Wahrheit für den Simulator nur in Simulatorläufen

01.12.2026. Ein Lauf mit `--simulator` gibt jedem Auftrag die Wahrheit als `sim_wahrheit` mit. Der Simulator trifft sie mit der Trefferquote der Konfiguration und weicht sonst deterministisch ab. Ohne `--simulator` fehlt die Angabe, und echte Worker werten sie nie aus.

Begründung: Ohne Wahrheit lieferte der Simulator zufällige Arten, und die Kennzahlen hätten keinen Rückschritt in Kalibrierung, Mengen, Zuordnung von Rahmen oder Bericht erkannt. Mit fester Trefferquote sind sie deterministisch und taugen als Regressionsschutz in `make check`. Der Bericht nennt solche Läufe ausdrücklich „gegen den Simulator geprüft“.

## E-114 Schwellen und Intervalle der Kennzahlen

01.12.2026. Die Schwelle der Bewertung für Kronen und Blüten ist die mit der besten F1 auf dem Kalibrierteil bei der größeren IoU der Konfiguration, aus 0,05 bis 0,95 in Schritten von 0,05. Das Gewicht des Vorwissens ist das mit der kleinsten negativen Log-Likelihood auf dem Kalibrierteil. Konfidenzintervalle sind Perzentilintervalle aus 1000 Bootstrap-Ziehungen über die Bilder des Prüfteils mit festem Startwert. Der ECE nutzt 15 gleich breite Klassen.

Begründung: Alles, was gewählt wird, stammt aus dem Kalibrierteil, berichtet wird nur der Prüfteil. Das Perzentilintervall braucht keine Verteilungsannahme und ist mit festem Startwert wiederholbar. 15 Klassen sind in der Literatur zur Kalibrierung verbreitet und lassen bei einigen hundert Bildern genug Bilder je Klasse.

## E-115 Fehlende Art als Konformitätswert 2

01.12.2026. Liegt die richtige Art nicht unter den gelieferten Kandidaten, ist ihr APS-Konformitätswert unendlich. Bei der Übernahme ins Modellregister wird stattdessen 2 gespeichert.

Begründung: JSON in PostgreSQL kennt kein Unendlich. Die kumulierte Wahrscheinlichkeit erreicht höchstens 1, eine Schwelle von 2 nimmt wie eine unendliche alle Kandidaten in die Menge. Die Wirkung bleibt also gleich.

## E-116 Strukturanalyse nur auf Stabilität geprüft

01.12.2026. Die Strukturanalyse wird je Bild mit mehreren Startwerten und gespiegelt ausgeführt und mit dem Adjusted Rand Index verglichen. Der Bericht nennt das ausdrücklich eine qualitative Prüfung.

Begründung: Für die Clusterkarten gibt es keine Wahrheit. Stabilität über Startwerte und Spiegelung zeigt, ob eine Zerlegung vom Bild oder vom Zufall abhängt. Eine Genauigkeit zu berichten würde mehr behaupten, als geprüft ist.

## E-117 Schrift Source Sans 3 und Source Code Pro

02.12.2026. Die Oberfläche nutzt Source Sans 3 für Text und Source Code Pro für Kennungen, Koordinaten und Werte in Festbreite. Beide stehen unter der SIL Open Font License 1.1 und werden als variable WOFF2-Dateien über die Pakete `@fontsource-variable/source-sans-3` und `@fontsource-variable/source-code-pro` mit der Anwendung ausgeliefert.

Begründung: Source Sans 3 hat tabellarische Ziffern, eine echte Kursive für wissenschaftliche Namen, deutsche Sonderzeichen und eine ruhige, offene Form, die in kleinen Größen in Tabellen lesbar bleibt. Die variable Datei deckt alle Schnitte mit zwei Dateien ab. Die Monospace-Schwester passt in Höhe und Strichstärke. Eine Systemschrift hätte je Rechner andere Ziffernbreiten, eine von fremden Servern geladene Schrift widerspricht dem Datenschutz.

## E-118 Akzentfarbe Tintenblau und Statusfarben

02.12.2026. Die voreingestellte Akzentfarbe ist ein Tintenblau (`#2a4d80`). Die Neutralskala ist grau mit leichtem Grünstich. Statusfarben (Erfolg, Warnung, Fehler, Hinweis, unsicher) sind dunkle Töne auf hellen Flächen und erscheinen nur zusammen mit Symbol und Text. Datenfarben folgen Okabe-Ito in fester Reihenfolge, stetige Werte viridis. Der Kontrast aller Text- und Statuspaare wird in `web/src/test/farben.test.ts` aus `tokens.css` berechnet und muss mindestens 4,5 zu 1 erreichen. Eine eingestellte Akzentfarbe bekommt automatisch die lesbarere Schriftfarbe.

Begründung: Grün läge nahe, würde aber mit den Pflanzen auf den Fotos, mit den Datenfarben und mit dem Erfolgsstatus konkurrieren. Tintenblau erinnert an Feldbuch und Etikett, bleibt neben Fotos zurückhaltend und ist von allen Okabe-Ito-Farben unterscheidbar.

## E-119 Bestimmungszettel und Lichttisch als Gestaltungsmotive

02.12.2026. Bestimmungen erscheinen als Bestimmungszettel nach dem Vorbild von Herbarbelegen mit den Marken det. (Bestimmung), conf. (Bestätigung) und rev. (Revision), Bearbeiter oder Modell und Datum. Automatische Zettel haben einen gestrichelten Rand und das Abzeichen „automatisch“, Zettel von Fachleuten einen durchgezogenen. Fotos liegen auf einer dunklen, neutralen Fläche (Lichttisch), damit Farben im Bild nicht von der Oberfläche verfälscht werden.

Begründung: Fachleute kennen die Zettelfolge vom Herbar. Sie zeigt ohne Erklärung, wer was wann bestimmt hat, und trennt Vorschläge des Modells sichtbar von geprüften Bestimmungen. Der dunkle Grund ist in Bildbearbeitung und Mikroskopie üblich und lässt Markierungen gut erkennen.

## E-120 Entwicklungsbetrieb in einem Prozess

02.12.2026. `make dev` startet `python -m feldblick.entwicklung`. Der Befehl legt bei Bedarf die Datenbank an, führt die Migrationen aus, legt je Rolle ein Konto `<rolle>@feldblick.test` an und startet Anwendung, App-Worker, Analyse-Simulator und Sprachmodell-Simulator in einem Prozess. GBIF, GloBI und EoL kommen aus den Dienst-Attrappen, die Grundkarte ist eine leere lokale Stildatei. Die End-to-End-Tests nutzen denselben Befehl mit eigener Datenbank und eigenem Port.

Begründung: Ein Prozess ohne Container startet in Sekunden, braucht kein Netz und keine Modelle und verhält sich über das Worker-Protokoll wie der Betrieb. Die Tests prüfen damit dieselben Wege wie die Anwendung, nicht eine Nachbildung im Browser.

## E-121 Deutsch als Startsprache, Sitzung ohne Fehlerantwort

02.12.2026. Die Oberfläche startet auf Deutsch, bis eine Sprache gewählt wird. Die Wahl liegt im Browser. Ob eine Sitzung besteht, fragt die Oberfläche über `GET /api/v1/interface/session` ab. Die Route ist öffentlich und liefert das Konto oder `null`.

Begründung: Eine Ableitung aus der Browsersprache führte auf Arbeitsplätzen mit englischem Betriebssystem zu einer englischen Oberfläche, obwohl die Fachsprache des Projekts Deutsch ist. Die Abfrage über `/api/v1/me` hätte vor jeder Anmeldung eine Antwort 401 erzeugt, die der Browser als Fehler in der Konsole meldet. So bleibt die Konsole leer, und echte Fehler fallen auf.

## E-122 Angaben für die Oberfläche unter /api/v1/interface

02.12.2026. Aussehen der Instanz (Name, Logo, Akzentfarbe, Hinweisband, Sprachen, Grundkarte mit Quellenangabe) ist öffentlich unter `/api/v1/interface/instance`, der Zustand der GPU für jedes angemeldete Konto unter `/api/v1/interface/gpu`. Die GPU-Anzeige nennt Zustand, wartende und laufende Aufträge und die erwartete Bereitschaft aus dem Median der letzten zehn Kaltstarts, ohne Kosten und Anbieter.

Begründung: Schon die Anmeldung zeigt Name und Farbe der Instanz. Wer auf ein Foto wartet, soll sehen, dass die GPU startet und wann sie bereit ist. Kosten und Anbieter bleiben in der Betriebsseite der Administration.

## E-123 Kartendaten einer Erhebung in einer Antwort

02.12.2026. `GET /api/v1/surveys/{id}/map` liefert Gebiet, Umfang der Probeflächen, Fotos mit Ort als GeoJSON, Fotos ohne Ort als Liste, Probeflächen, georeferenzierte Kronen (ohne verworfene) und die Landbedeckung aus dem aktuellen Lebensraumkontext mit Klassennamen und Quelle. Ein Foto gilt als unsicher, solange eine aktuelle Artbestimmung zur Prüfung ansteht. Schutzgebiete lädt die Karte getrennt für ihren Ausschnitt ab Zoomstufe 8.

Begründung: Eine Antwort statt einer Anfrage je Foto hält die Karte bei einigen hundert Fotos schnell, und Karte und Liste zeigen garantiert denselben Stand. Schutzgebiete sind groß und unabhängig von der Erhebung. Sie nach dem Ausschnitt zu laden begrenzt die Datenmenge.

## E-124 Bündel als Schaltflächen und Worker aus dem eigenen Paket

02.12.2026. Gebündelte Fotos erscheinen als HTML-Schaltflächen über der Karte mit der Zahl der Fotos, ein Klick zoomt hinein. MapLibre lädt seinen Worker als ES-Modul aus dem eigenen Paket der Anwendung (`setWorkerUrl`), Vite bündelt ihn.

Begründung: Beschriftete Symbolebenen bräuchten Schriftdateien (Glyphen) aus der Grundkarte oder von einem fremden Server. Mit Schaltflächen bleibt die Karte ohne Grundkarte und offline beschriftet, und Bündel sind mit der Tastatur erreichbar. Ohne eigenen Worker-Pfad findet MapLibre im gebauten Paket keinen Worker und zeichnet keine Fachebenen. Die CSP erlaubt Worker nur aus der eigenen Herkunft und aus `blob:`.

## E-125 Landbedeckung in den Datenfarben

02.12.2026. Die Klassen von ESA WorldCover erscheinen in den Datenfarben nach Okabe-Ito (Baumbestand bläulich grün, Gebüsch orange, Grünland gelb, Ackerland rötlich violett, bebaute Fläche zinnober, Gewässer blau, Feuchtgebiet himmelblau), alle anderen grau. Die Quelle steht in der Quellenangabe der Karte.

Begründung: Die Originalfarben von WorldCover sind bei Rot-Grün-Schwäche teils nicht unterscheidbar und kollidieren mit den Statusfarben der Fotos. Datenfarben sollen bei Farbfehlsichtigkeit unterscheidbar bleiben.

## E-126 Upload je Datei mit Fortschritt

02.12.2026. Der Upload sendet jede ausgewählte Datei einzeln mit `XMLHttpRequest` an `POST /api/v1/projects/{id}/photos`, nacheinander und mit dem CSRF-Token im Kopf. Ein ZIP ist eine Datei und liefert mehrere Ergebnisse.

Begründung: `fetch` meldet keinen Fortschritt beim Senden. Einzelne Anfragen zeigen Fortschritt und Ergebnis je Datei, und ein abgelehntes Bild hält den Rest nicht auf. Nacheinander statt gleichzeitig schont die Prüfung der Bilder auf dem Server.

## E-127 Status des Fotos folgt seinen Aufträgen

02.12.2026. Ein neuer Auftrag für ein ausgewertetes Foto setzt es zurück auf „in Auswertung“. Nach jedem abgeschlossenen, gescheiterten oder abgebrochenen Auftrag prüft die Warteschlange, ob für das Foto noch Aufträge warten oder laufen. Ist das nicht der Fall, gilt das Foto als ausgewertet. Scheitert die Bildzuordnung endgültig, gilt ein hochgeladenes Foto als fehlgeschlagen.

Begründung: Die Fotoansicht und die Liste der Erhebung zeigen den Status als Abzeichen. Ohne diese Regel blieb ein Foto nach der ersten Analyse dauerhaft „in Auswertung“, und eine neue Analyse war in der Liste nicht zu erkennen.

## E-128 Belege eines Fotos in einer Antwort

02.12.2026. `GET /api/v1/photos/{id}/evidence` liefert die Belege, die zum Foto gehören. Dazu zählen die Belege mit Bezug auf das Foto, die Belege des Vorwissens der aktuellen Artbestimmung und die Belege des aktuellen Lebensraumkontexts. Jede Zeile nennt, wofür der Beleg verwendet wurde (Foto, Vorwissen, Kontext).

Begründung: Der Reiter „Belege“ zeigt Zitierweise, Lizenz und Abrufzeit aller Quellen, auf die sich die Ergebnisse stützen. Belege des Vorwissens und des Kontexts tragen keinen Bezug zum Foto, weil sie für eine Rasterzelle oder einen Umkreis gelten und mehrfach genutzt werden.

## E-129 Ebenen über dem Foto als eigene Elemente

02.12.2026. OpenSeadragon zeigt nur das Foto. Strukturkarten, Erkennungen, Kronen und Ausschnitte liegen in einer Ebene, die OpenSeadragon als Overlay über die Bildfläche legt. Strukturkarten sind Bilder in Arbeitsgröße, Markierungen ein SVG mit den Bildpixeln als Koordinaten und Strichen in fester Bildschirmbreite. Der Vergleich beschneidet die gewählte Ebene mit `clip-path` an der Lage des Schiebereglers.

Begründung: Als eigene Kachelquellen bräuchten die Karten je Ebene eine Pyramide und verlören die scharfen Kanten der Clusterkarte. Overlays zoomen mit dem Foto, bleiben mit der Tastatur und für Hilfstechnik erreichbar und lassen sich ohne Neuladen ein und aus schalten.

## E-130 Stil von OpenSeadragon per Hash in der CSP

02.12.2026. OpenSeadragon fügt beim Start einen kurzen Stilblock für Touch-Geräte ein. Die Inhaltsrichtlinie erlaubt genau diesen Block über seinen SHA-256-Hash, nicht `unsafe-inline`. Ein Test vergleicht den Hash mit dem Text im installierten Paket.

Begründung: Ohne Erlaubnis meldet der Browser bei jedem Öffnen eines Fotos einen Verstoß gegen die Richtlinie. `unsafe-inline` würde jeden eingeschleusten Stil erlauben. Der Test fällt auf, sobald eine neue Version von OpenSeadragon den Block ändert.

## E-131 Entwicklungsbetrieb mit Attrappen für Geodaten

02.12.2026. `feldblick entwicklung` lädt die Kandidatenliste, schaltet alle externen Dienste ein und leitet sie an Attrappen um. Landbedeckung kommt aus einem synthetischen GeoTIFF im Format von WorldCover rund um die Beispielfotos, Schutzgebiete aus zwei erfundenen Flächen mit dem Zusatz „Attrappe“ im Namen. Ein Hinweisband nennt den Entwicklungsbetrieb.

Begründung: Ohne Kandidatenliste und Geodaten zeigt die lokale Anwendung leere Reiter, und Gestaltung und Prüfungen der Oberfläche liefen gegen Zustände, die im Betrieb kaum vorkommen. Die Attrappen verlassen den Rechner nicht und sind in Namen und Hinweisband als erfunden erkennbar.

## E-132 Erklärseite zur Unsicherheit mit Texten in der Seite

02.12.2026. `/hilfe/unsicherheit` erklärt Wahrscheinlichkeit, Vorhersagemenge, höheren Rang, Vorwissen, Prüfgründe, Intervalle, Strukturkarten und fremde Angaben. Die Texte stehen je Sprache in der Seite und nicht einzeln im Katalog. Die Beispiele nutzen dieselben Bausteine wie die Ergebnisse und sind als erfunden gekennzeichnet.

Begründung: Lesestoff in ganzen Absätzen ist im Zusammenhang leichter zu pflegen und zu übersetzen als in einzelnen Schlüsseln. Gleiche Bausteine sorgen dafür, dass die Erklärung genau so aussieht wie das, was sie erklärt.

## E-133 Fachliche Einstellungen beim ersten Start aus der Datei

02.12.2026. Der Server legt beim Start den Datensatz der fachlichen Einstellungen an, falls es ihn noch nicht gibt, mit den Startwerten aus `INSTANCE_CONFIG_FILE`. Danach gelten nur die Werte aus der Datenbank. `GET` und `PATCH /api/v1/admin/settings` lesen und ändern sie für die Administration. Abschnitte wie `review` werden zusammengeführt, das Audit hält nur die geänderten Werte vorher und nachher fest. Das Logo lässt sich über diesen Weg nicht ändern, weil SVG vor dem Speichern bereinigt werden muss.

Begründung: Bisher las niemand die Startwerte, das Hinweisband des Entwicklungsbetriebs fehlte und Schwellen der Prüfliste ließen sich nur in der Datenbank ändern. Die Begutachtung braucht einen Schalter für die Vier-Augen-Prüfung. Die vollständige Seite der Einstellungen folgt in der Verwaltung.

## E-134 Prüfliste mit Filtern auf dem Server

02.12.2026. Die Prüfliste filtert auf dem Server nach Gruppen von Prüfgründen und nach dem Namen des Vorschlags. Die Gruppen fassen große Menge und geringe Wahrscheinlichkeit zu „unsicher“ zusammen und führen Hinweis aus dem Vorwissen, Schutzhinweis und Stichprobe einzeln.

Begründung: Die Liste ist seitenweise und nach Priorität sortiert. Ein Filter in der Oberfläche sähe nur die geladene Seite. Die Gruppen entsprechen den Gründen, die Fachleute unterscheiden wollen. Die feinen Gründe bleiben als Abzeichen sichtbar.

## E-135 Arbeitsansicht mit Optionsfeldern und Tasten am Dokument

02.12.2026. Kandidaten, Markierungen und Aufnahmearten sind native Optionsfelder in Gruppen mit Beschriftung. Die Tasten der Arbeitsansicht hören am Dokument und gelten nicht in Eingabefeldern, im Bildbetrachter und in Dialogen. Nach einer Entscheidung öffnet sich der nächste Fall der Liste mit denselben Filtern, eine Ansage für Vorleseprogramme nennt Taxon und Aktion.

Begründung: Optionsfelder bringen Pfeiltasten, Fokus und Ansage ohne eigene Logik mit. Nach dem Wechsel zum nächsten Fall liegt der Fokus auf keinem Element der Seite. Tasten am Dokument wirken trotzdem, sodass sich eine Folge von Fällen ohne Maus und ohne zusätzliche Tabulatoren begutachten lässt.

## E-136 Stand der eigenen Sitzung im Browser

02.12.2026. Die Zahl der in dieser Sitzung begutachteten Fälle zählt der Browser im Sitzungsspeicher des Tabs. Ohne Speicher zählt sie bis zum Neuladen.

Begründung: Die Zahl dient der eigenen Orientierung während einer Sitzung und ist keine Kennzahl. Der Verlauf jeder Begutachtung steht ohnehin mit Person und Zeit in der Datenbank.

## E-137 Name des Taxons in jeder Artbegutachtung

02.12.2026. Jede Artbegutachtung speichert im Nachher den Namen des gewählten Taxons, auch beim Bestätigen, beim Wählen aus der Menge und bei einem anderen Taxon. Bisher stand er nur beim höheren Rang.

Begründung: Offene Zweitprüfungen, Verlauf und Bestimmungszettel zeigen den Namen, ohne das Taxon nachzuladen. Ohne ihn erschien eine wartende Bestätigung wie ein verworfener Fall.

## E-138 Diagramme mit ECharts als SVG

02.12.2026. Die Diagramme der Oberfläche zeichnet ECharts mit dem SVG-Renderer, nur mit den benötigten Bausteinen. Tooltips bestehen aus Text mit Klassen, ohne eingebettete Stile. Die Auswertung und damit ECharts werden erst beim Öffnen der Seite geladen.

Begründung: ECharts deckt alle Diagrammarten der Anwendung ab. SVG bleibt scharf in Bildschirmfotos und Druck. ECharts setzt Stile über das CSSOM, eingebettete Stilattribute aus Tooltips würden die Inhaltsrichtlinie verletzen. Das Nachladen hält den Startcode um etwa 600 KB kleiner.

## E-139 Artenliste aus den aktuellen Artbestimmungen

02.12.2026. Die Artenliste der Erhebung zählt dieselben Bestimmungen wie das Belegpaket der Beschreibung (`tally_taxa`). Ein irgendwo bestätigtes Taxon steht nur bei den bestätigten. Fundmeldungen, Gefährdung und Interaktionen kommen nur aus dem Zwischenspeicher und tragen ihre Quelle im Spaltentitel.

Begründung: Liste und Beschreibung dürfen sich nicht widersprechen. Die Seite soll keine Abfrage an externe Dienste auslösen.

## E-140 Intervall je Probefläche als Summe der Grenzen

02.12.2026. Das Intervall einer Probefläche mit mehreren Draufsichten ist die Summe der Grenzen je Foto. Die Oberfläche sagt dazu, dass es eher zu weit ist.

Begründung: Die Wahrscheinlichkeiten der einzelnen Markierungen liegen nach dem Zusammenfassen nicht mehr vor. Ein zu weites Intervall ist ehrlicher als ein zu enges. Bei einer Draufsicht je Probefläche, dem Regelfall, ist es genau.

## E-141 Belegmarken werden auf dem Server aufgelöst

02.12.2026. Ein Klick auf eine Belegmarke fragt `GET /api/v1/summaries/{id}/evidence/{marke}`. Der Server übersetzt die Verweise des Eintrags in Fotos, Probeflächen und Belege und prüft dabei den Projektzugang.

Begründung: Das Belegpaket verweist auf Artbestimmungen, Zählungen und Lebensraumkontext, nicht auf Fotos. Die Auflösung braucht die Datenbank, und die Rechte gelten wie für die Beschreibung selbst.

## E-142 Simulator hält die Höchstzahl der Sätze ein

02.12.2026. Der Simulator des Sprachmodells antwortet mit höchstens zwölf Sätzen, wie es das Schema der Beschreibung verlangt. Der Satz eines Prüfszenarios bleibt dabei erhalten. Die Liste der Beschreibungen meldet einen fehlgeschlagenen letzten Auftrag mit Fehlerklasse und kurzem Code.

Begründung: Bei Erhebungen mit vielen Taxa schrieb der Simulator einen Satz je Beleg und verletzte das Schema, die Erzeugung schlug still fehl. Die Oberfläche soll den Fehlschlag zeigen, ohne Texte aus dem Auftrag preiszugeben.

## E-143 Druckansicht als eigene Seite

02.12.2026. Der Bericht im Format A4 ist eine eigene Seite ohne Navigation. Er nimmt die freigegebene Beschreibung, sonst den neuesten Entwurf mit Hinweis, und zeigt Zusammensetzung und Dichte als Tabellen.

Begründung: Eine eigene Seite lässt sich ohne Druckstile für den Rahmen sauber setzen und auch als PDF speichern. Tabellen bleiben im Druck lesbar und tragen alle Zahlen.

## E-144 Einzahl und Mehrzahl im Belegpaket

02.12.2026. Die Sätze des Belegpakets setzen Einzahl und Mehrzahl nach der Zahl („1 Foto“, „2 Fotos“, „1 Taxon ist“).

Begründung: Das Sprachmodell übernimmt die Sätze oft wörtlich. Grammatikfehler im Beleg wandern sonst in die Beschreibung.

## E-145 Eigenes Anfragebudget für die Worker

02.12.2026. Die allgemeine Begrenzung von 600 Anfragen je Minute und Adresse zählt die Schnittstelle der Worker unter `/api/intern/` in einem eigenen Topf. Beide Töpfe haben dieselbe Grenze.

Begründung: Im Entwicklungsbetrieb und bei Workern im selben Netz teilen sich Menschen und Worker eine Adresse. Eine volle Warteschlange erzeugt viele Anfragen der Worker und sperrte dann die Oberfläche mit 429 aus. Die Worker melden sich mit eigenem Token an, eine Flut auf die interne Schnittstelle bleibt trotzdem begrenzt.

## E-146 Reihenfolge im Block Oberfläche

02.12.2026. Die Oberfläche für Qualität und Reifegrad entsteht erst nach der Bewertung des Reifegrads je Arbeitsablauf. Diese Bewertung braucht die Ergebnisse der laufenden Messung mit echten Modellen. Bis dahin entstehen Betrieb und Verwaltung sowie die Hilfe in der Anwendung.

Begründung: Die Messung auf der CPU läuft noch viele Stunden. Warten würde die übrige Entwicklung blockieren, die übrigen Arbeiten hängen nicht davon ab.

## E-147 Schalter der Dienste in den Einstellungen der Instanz

02.12.2026. `EXTERNAL_SERVICES` bleibt die harte Freigabe beim Start. Innerhalb dieser Freigabe schaltet die Administration Dienste und den Offline-Betrieb zur Laufzeit, gespeichert in den Einstellungen der Instanz (`services_off`, `offline`). `OFFLINE_MODE=true` lässt sich auf der Seite nicht aufheben.

Begründung: Ein Dienst, der falsche Daten liefert oder nicht erreichbar ist, muss sich ohne Neustart abschalten lassen. Was ein Betreiber per Umgebung ausschließt, darf die Oberfläche nicht wieder öffnen. Die Speicherung in der Datenbank wirkt sofort auf Server und Worker und steht im Protokoll.

## E-148 Budget der GPU in der Datenbank

02.12.2026. Die Administration kann das Monatsbudget der GPU überschreiben. Der Wert liegt in den Einstellungen der Instanz und hat Vorrang vor `GPU_BUDGET_EUR_MONTH`. Ohne eigenen Wert gilt die Umgebung.

Begründung: Ein erreichtes Budget soll sich in einer laufenden Erhebung ohne Neustart anheben lassen, und eine Sperre soll sich ebenso schnell setzen lassen. Die Umgebung bleibt die Vorgabe für frische Installationen.

## E-149 Prüfung der Verbindung nur von Hand

02.12.2026. Die Seite der Dienste prüft die Verbindung nur auf Knopfdruck mit einer HEAD-Anfrage an den Host ohne Pfad und ohne Angaben. Es gibt keine regelmäßige Prüfung im Hintergrund. Das Ergebnis hält der Serverprozess im Speicher.

Begründung: Regelmäßige Anfragen an fremde Dienste ohne Bedarf widersprächen dem Grundsatz, nur zu fragen, was eine Auswertung braucht. Eine leere Anfrage verrät nichts über Erhebungen. Ein Ergebnis je Prozess genügt für die Fehlersuche und braucht keine Tabelle.

## E-150 Ein Löschjob für alle Fristen

02.12.2026. Ein täglicher Löschjob im App-Worker löscht Anmeldungen, Anmeldeversuche, alte Worker, Zwischenspeicher, Exporte und auf Wunsch Fotos nach den Fristen der Instanz und schreibt jeden Lauf mit Mengen und Fristen ins Protokoll. Das Protokoll selbst bleibt unverändert, ein Auslöser in der Datenbank verhindert Änderungen. Die bisherige Löschung der Exporte geht in diesem Job auf. Die Fotofrist steht auf 0 für unbegrenzt.

Begründung: Fristen sind nur glaubwürdig, wenn ein Lauf sie nachweisbar durchsetzt. Ein einziger Job mit Eintrag im Protokoll ist einfacher zu prüfen als verstreute Takte. Das Protokoll muss Löschungen überdauern, sonst ließe sich nicht zeigen, was gelöscht wurde. Fotos sind Forschungsdaten, ihre Löschung muss die Administration bewusst einschalten.

## E-151 Startpasswort durch die Administration

02.12.2026. Neue Konten bekommen ein Startpasswort von der Administration, das sie selbst weitergibt. Die Anwendung versendet keine E-Mails, nennt das Passwort in keiner Antwort und schwärzt es im Protokoll. Sperre und neues Passwort beenden alle Sitzungen des Kontos. Das eigene Konto lässt sich weder sperren noch herabstufen.

Begründung: Ein Mailversand bräuchte einen weiteren externen Dienst mit Zugangsdaten. Für kleine Teams genügt die Weitergabe von Hand. Die Regeln zum eigenen Konto verhindern, dass sich die letzte Administration aussperrt.

## E-152 Kontrastregel für neue Akzentfarben

02.12.2026. Eine neue Akzentfarbe muss auf Weiß und auf `#f7f8f7` mindestens 4,5 zu 1 erreichen, und Weiß oder `#161a18` muss auf ihr mindestens 4,5 zu 1 erreichen. Die Regel gilt beim Speichern einer neuen Farbe. Eine schon gespeicherte Farbe bleibt gültig.

Begründung: Die Akzentfarbe färbt Verweise, Fokusringe und Hauptschaltflächen. Unter 4,5 zu 1 wären sie für viele Menschen schlecht lesbar. Eine ältere Instanz darf durch die neue Regel nicht unbedienbar werden, deshalb prüft der Server gespeicherte Werte nicht nach.

## E-153 Logo als bereinigtes SVG

02.12.2026. Logos sind SVG bis 100 KB. Der Server bereinigt sie mit einer Positivliste für Elemente, Attribute und Stileigenschaften und lässt Verweise nur innerhalb des Dokuments zu. DOCTYPE und Entitäten lehnt er ab. Das Protokoll hält nur fest, ob ein Logo gesetzt ist und was entfernt wurde.

Begründung: Das Logo erscheint auf jeder Seite und steht in der Antwort der Schnittstelle. Die Oberfläche bindet es als Bild ein, in dem der Browser keine Skripte ausführt. Wer die Datei aber direkt öffnet oder anders einbindet, wäre ohne Bereinigung ungeschützt. Eine Positivliste ist sicherer als eine Sperrliste, weil neue Angriffswege über unbekannte Elemente nicht durchkommen. Rastergrafiken bräuchten eine Bildverarbeitung im Server und skalieren schlecht. Das SVG im Protokoll würde es aufblähen und keinen Nutzen bringen.

## E-154 Referenz mit RapiDoc und eigener Richtlinie für Stile

02.12.2026. Die Referenz unter `/api/v1/docs` nutzt RapiDoc 15 (MIT) aus dem Bau der Oberfläche und nicht Redoc oder Swagger UI. Nur diese Seite erhält `style-src 'self' 'unsafe-inline'`, Skripte bleiben auf `'self'` begrenzt.

Begründung: Redoc 3 bringt eine Abhängigkeit für Nutzungsstatistik mit, das widerspricht dem Verbot von Telemetrie. Swagger UI lädt in der üblichen Form von einem CDN. RapiDoc ist ein einzelnes Web Component, enthält nur Bibliotheken mit MIT-, BSD- und ISC-Lizenz und spricht mit keinem fremden Host. Es setzt Stile zur Laufzeit in sein Shadow DOM, deshalb braucht es Inline-Stile. Die Ausnahme ist auf eine Seite ohne Daten der Erhebungen begrenzt.

## E-155 Abgeleitetes Geheimnis für Webhooks

02.12.2026. Das Geheimnis eines Webhooks ist ein HMAC aus `SESSION_SECRET` und der Kennung des Webhooks. Der Server speichert es nicht und zeigt es genau einmal beim Anlegen.

Begründung: Ein gespeichertes Geheimnis müsste verschlüsselt liegen und bräuchte einen weiteren Schlüssel. Die Ableitung liefert dasselbe ohne neue Tabelle für Geheimnisse, und ein Auszug der Datenbank verrät nichts. Der Preis ist, dass ein Wechsel von `SESSION_SECRET` alle Geheimnisse ändert. Das steht in `docs/schnittstelle.md`.

## E-156 Webhooks als externer Dienst mit freigegebenen Hosts

02.12.2026. Webhooks sind der Dienst `webhooks` in `EXTERNAL_SERVICES`, mit Zweck, gesendeten Daten und Schalter wie GBIF. Ziele müssen auf einem Host aus `WEBHOOK_HOSTS` liegen und HTTPS nutzen, HTTP nur für den eigenen Rechner. Die Nachricht nennt nur Kennungen, Art und Status.

Begründung: Ohne Freigabe der Hosts könnte jede Person mit Projektrechten den Server Anfragen an beliebige Adressen im internen Netz senden lassen. Jeder externe Dienst soll abschaltbar sein und im Systemstatus erscheinen. Orte und Fotos verlassen den Server ohnehin nie, deshalb holt ein Programm die Ergebnisse mit seinem Schlüssel.

## E-157 Idempotenz als Middleware mit Hash des Absenders

02.12.2026. Eine Middleware vor der Anwendung speichert je Hash des Absenders und Schlüssel die erste Antwort für 24 Stunden. Bei `multipart/form-data` zählen nur Methode und Pfad. Antworten ab 500 und abgewiesene Anfragen mit 401, 403 oder 429 werden nicht gespeichert.

Begründung: Eine Middleware gilt für jede schreibende Route, ohne dass jede Route daran denken muss. Der Hash des Schlüssels oder Cookies trennt Absender, ohne Zugangsdaten zu speichern. Das Trennzeichen von Multipart ändert sich bei jedem Versand, ein Vergleich des Inhalts würde jede Wiederholung als Konflikt werten. Eine abgewiesene Anfrage hat nichts verändert und muss sich mit gültigem Schlüssel wiederholen lassen. Die Middleware antwortet vor der Anmeldung. Eine gespeicherte Antwort bleibt deshalb nach dem Widerruf eines Schlüssels bis zu 24 Stunden mit genau diesem Schlüssel und demselben Inhalt abrufbar. Sie enthält nur, was der Absender schon erhalten hat.

## E-158 ETags aus dem Inhalt der Antwort

02.12.2026. Eine Middleware bildet das ETag aus dem SHA-256 jeder erfolgreichen JSON-Antwort unter `/api/v1/` und antwortet bei passendem `If-None-Match` mit 304. `Cache-Control: no-store` bleibt.

Begründung: Versionen je Tabelle würden jede Route einzeln anpassen und bei zusammengesetzten Antworten nicht stimmen. Der Hash stimmt immer. Er spart nur Übertragung, das genügt für Programme, die Aufträge abfragen. `no-store` verhindert, dass Browser Forschungsdaten auf der Platte ablegen.

## E-159 Vertragstests im Testprozess mit Schemathesis

02.12.2026. Schemathesis 4 (MIT) prüft alle Operationen mit Schlüsselrecht gegen die Anwendung im Testprozess, mit eigener Datenbank, Simulator und ohne Netz. Die Prüfung, ob schemagültige Eingaben angenommen werden, entfällt.

Begründung: Ein eigener Serverprozess für die Vertragstests würde `make check` um Minuten verlängern, ohne mehr zu prüfen, denn das Beispielskript läuft im End-to-End-Test bereits gegen den Entwicklungsbetrieb. Viele Eingaben sind nach dem Schema gültig und fachlich trotzdem falsch, etwa ein Webhook auf einem nicht freigegebenen Host oder ein Ausschnitt außerhalb des Bildes. Sie ergeben zu Recht 422. Die Abweisung ungültiger Eingaben prüft Schemathesis weiterhin.

## E-160 Reifegrad nach dem heutigen Stand der Nachweise

02.12.2026. Die Einstufung in `daten/validierung/reifegrad.yaml` nennt nur Nachweise, die im Repository vorliegen. Alle acht Arbeitsabläufe stehen damit auf TRL 3. Der fehlende abgelegte Lauf mit echtem Modell steht je Ablauf als erster fehlender Nachweis. Sobald die Messläufe auf der CPU abgelegt sind, steigt die Einstufung in einer neuen Fassung.

Begründung: Die Regel „kein Ablauf höher, als die Nachweise tragen“ gilt auch für Läufe, die gerade rechnen. Eine Einstufung auf TRL 4 mit Verweisen auf noch nicht abgelegte Läufe würde der Test der Verweise zu Recht abweisen. Die Fassungen in `trl_assessment` zeigen den Anstieg nachvollziehbar.

## E-161 Eigene Darstellung für Markdown im Qualitätsbereich

02.12.2026. Datenblätter, abgelegte Berichte und Regeln des Reifegrads erscheinen in der Oberfläche über einen kleinen eigenen Zerleger in `web/src/qualitaet/Markdown.tsx`. Er kennt Überschriften, Listen, Tabellen, Code, Zitate, Verweise und Bilder. Er erzeugt React-Elemente und nie rohes HTML. Verweise auf Markdown unter `docs/` öffnen die Dokumentansicht, Bilder werden nur als SVG unter `docs/` geladen.

Begründung: Die Dokumente stammen aus dem Repository und nutzen nur diese Formen. Eine Bibliothek für vollständiges Markdown brächte HTML-Durchreichung, die abgeschaltet und geprüft werden müsste, und mehr Code ins Bündel. Ohne rohes HTML gibt es keinen Weg für Skripte in die Seite.

## E-162 Dokumente aus docs/ nur lesend und nur Markdown oder SVG

02.12.2026. `GET /api/v1/quality/documents` liefert Markdown, `GET /api/v1/quality/documents/file` SVG, beide nur unter `docs/` nach Auflösung aller Pfadteile. SVG kommt mit `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'`. Das Abbild der Anwendung muss dafür `docs/` und `config/validierung/` enthalten.

Begründung: Nachweise des Reifegrads und Datenblätter sollen in der Anwendung lesbar sein, ohne das Repository zu öffnen. Die enge Auswahl an Endungen und Verzeichnissen schließt Quelltext, Konfiguration mit Geheimnissen und Sprünge aus dem Verzeichnis aus.

## E-163 Simulator erkannt an fehlender Modellangabe

02.12.2026. Der Dialog Lauf starten belegt den Haken Gegen den Simulator vor, wenn in den letzten fünf Minuten ein Worker ohne Modellangabe gemeldet war. Ein Lauf gilt im Bericht auch dann als Simulatorlauf, wenn er ohne Haken gestartet wurde und die Ergebnisse vom Modell des Simulators stammen.

Begründung: Nach dem Protokoll nimmt nur ein Worker ohne Modellangabe jeden Auftrag an, und so arbeitet der Simulator. Analyse-Worker melden ihre Modelle immer mit Revision. Die zweite Regel verhindert, dass Zahlen aus dem Simulator als Messung mit echtem Modell erscheinen, wenn der Haken vergessen wurde.

## E-164 Erzeugte Beispielsätze für den Entwicklungsbetrieb

02.12.2026. Der Entwicklungsbetrieb lädt zwei kleine Sätze aus Farbrauschen mit Lizenz `erzeugt`, einen für die Artbestimmung mit zwölf Arten aus der Kandidatenliste und einen für die Bildzuordnung. Die Aufteilung folgt dem Hash des Eintrags wie bei echten Sätzen.

Begründung: Die echten Prüfsätze sind zu groß für den Entwicklungsbetrieb und den End-to-End-Test und brauchen Netz zum Laden. Erzeugte Bilder haben keine Urheberrechte und zeigen trotzdem jeden Teil des Berichts. Der Name und die Lizenz machen klar, dass ihre Zahlen nichts über ein Modell sagen.

## E-165 Farbskalen der Vielfalt beginnen bei null

02.12.2026. Die Karte der Probeflächen in der Zusammensetzung spannt viridis von null bis zum möglichen Höchstwert des Index. Für Shannon ist das der natürliche Logarithmus der größten Artenzahl einer Fläche, für Simpson und Gleichmäßigkeit eins.

Begründung: Eine Skala zwischen kleinstem und größtem beobachtetem Wert macht aus 0,99 und 1,06 die beiden Enden der Farbskala und täuscht große Unterschiede vor. Mit festem Nullpunkt zeigen gleiche Farben gleiche Werte über Projekte hinweg.

## E-166 Cluster werden auch in der Fotoansicht benannt

02.12.2026. Fachleute mit Rolle Begutachtung benennen Cluster in der Strukturansicht des Fotos mit demselben Baustein wie in der Begutachtung. Die Clusterkarte ist die erste Vergleichsschicht im Betrachter und trägt die Namen als Legende.

Begründung: Die Benennung entsteht beim Blick auf Foto und Karte nebeneinander. Ein Wechsel in die Begutachtung trennt beides. Der gemeinsame Baustein hält Schreibrechte und Prüfprotokoll an einer Stelle.

## E-167 Der Simulator fasst vorgeschlagene Taxa zu Sätzen zusammen

02.12.2026. Im normalen Verlauf schreibt der Simulator für Sprachmodelle aufeinanderfolgende Vorschläge in Sätze mit bis zu vier Taxa. Die Belegprüfung trägt jeden Satz über alle Marken, die er enthält.

Begründung: Ein Satz je Taxon ergab zehn gleich gebaute Sätze, die keine Fachperson so schreiben würde. Die Zusammenfassung zeigt, dass die Prüfung auch Sätze mit mehreren Belegen trägt, wie sie ein echtes Modell schreibt.

## E-168 Unsichere Fälle beginnen ohne Auswahl

02.12.2026. In der Begutachtung ist der erste Kandidat nur vorgewählt, wenn der Fall nicht wegen einer großen Menge oder eines geringen Werts in der Prüfliste steht. Bei unsicheren Fällen ist nichts gewählt, „Übernehmen“ bleibt bis zur Wahl gesperrt. Die Taste 1 wählt den ersten Kandidaten.

Begründung: Bei einem Fall, der gerade wegen seiner Unsicherheit geprüft wird, lädt eine Vorauswahl dazu ein, den Vorschlag mit einem Tastendruck ungeprüft zu übernehmen. Eine Bestätigung zählt im Validierungslauf als Urteil einer Fachperson, sie soll eine bewusste Wahl sein. Bei Fällen aus Hinweis oder Stichprobe bleibt die Vorauswahl, dort spricht der Wert nicht gegen den Vorschlag.

## E-169 Ohne Kalibrierung heißt die Menge Kandidatenmenge

02.12.2026. Ohne Kalibrierung trägt die Menge der Kandidaten kein Niveau im Namen. Sie hieß zunächst „Kandidatenmenge mit n Arten, Modellwerte zusammen höchstens 90 %“, seit E-191 „… mindestens 90 %“. Erst nach der Kalibrierung heißt sie „90 %-Vorhersagemenge“ mit dem Zusatz „kalibriert“.

Begründung: Eine Vorhersagemenge zu 90 Prozent verspricht, die richtige Art in neun von zehn Fällen zu enthalten. Ohne Kalibrierung gilt diese Zusage nicht, die Menge sammelt nur Modellwerte bis zu dieser Summe. Der Name sagt, was sie ist, und die Erläuterung darunter nennt die Regel.

## E-170 GPU nach Bedarf im End-to-End-Test

02.12.2026. Mit `SIM_GPU_NACH_BEDARF=1` arbeiten im Entwicklungsbetrieb zwei Simulator-Worker. Der Worker für die CPU-Warteschlange läuft immer, der für die GPU-Warteschlange nur, solange die simulierte Instanz läuft. Hat er gearbeitet und ist danach `SIM_LEERLAUF_SEKUNDEN` ohne Auftrag, meldet er Leerlauf. Die End-to-End-Tests setzen beides, der übrige Entwicklungsbetrieb nicht.

Begründung: Ein Worker, der beide Warteschlangen immer bedient, nimmt GPU-Aufträge sofort an. Dann entsteht nie Bedarf, und der Hauptweg kann Start nach Bedarf und Stopp nach Leerlauf nicht zeigen. So verhält sich der Test wie der Betrieb mit einer GPU-Instanz, die erst startet, wenn Aufträge warten.

## E-171 Aufzeichnung im Entwicklungsbetrieb für Köder- und Netztest

02.12.2026. Mit `ENTWICKLUNG_AUFZEICHNUNG=<verzeichnis>` schreibt der Entwicklungsbetrieb jede aufgebaute Verbindung (über einen Audit-Hook auf `socket.connect`), jede Anfrage an Attrappen und Webhook-Empfänger und das vollständige Betriebsprotokoll in dieses Verzeichnis. Der Hauptweg durchsucht sie nach Köderwerten für Passwort, API-Schlüssel, Worker-Token und einen genauen Ort, dazu einen Abzug der Datenbank als JSON je Zeile. In diesem Abzug erscheinen Geometrien als GeoJSON mit Dezimalzahlen, im Format von `pg_dump` stünden sie binär und blieben unsichtbar. Als Gegenprobe muss der Ort in der Tabelle der Fotos gefunden werden.

Begründung: Der Audit-Hook sieht jede Verbindung des Prozesses, auch solche an der gemeinsamen Schnittstelle für externe Dienste vorbei. Die Aufzeichnung ist nur im Entwicklungsbetrieb vorhanden und nur mit der Variablen aktiv.

## E-172 Messung der Abdeckung mit Greenlets

02.12.2026. coverage misst mit `concurrency = ["greenlet", "thread"]`.

Begründung: SQLAlchemy führt Datenbankaufrufe in Greenlets aus. Ohne diese Angabe fehlen die Zeilen nach jedem Datenbankaufruf in der Messung, die Abdeckung der Warteschlange erschien mit 78 statt rund 90 Prozent.

## E-173 Lizenzprüfung mit gleichwertigen Lizenzen und eng begrenzten Ausnahmen

02.12.2026. `tools/lizenzen/lizenzen.py --pruefen` läuft in `make lint` und scheitert, sobald eine Abhängigkeit eine Lizenz außerhalb der erlaubten Liste trägt oder `THIRD_PARTY_LICENSES.md` und die SBOM unter `deploy/sbom/` nicht zum Stand der Sperrdateien passen. Neben der Liste aus Abschnitt 0 gelten wie in E-026 MIT-0, MIT-CMU, Zlib, CC0-1.0, BSL-1.0, CNRI-Python und BlueOak-1.0.0 als gleichwertig. Schriften unter OFL-1.1 sind nur für die Pakete von Fontsource zugelassen, CC BY 4.0 nur für die Browserdaten von caniuse-lite. `make audit` prüft die Pakete auf bekannte Schwachstellen und legt das Ergebnis in `docs/sicherheit-audit.md` ab.

Begründung: Die gleichwertigen Lizenzen verlangen nicht mehr als einen Lizenzhinweis. OFL und CC BY sind für Schriften und Daten vorgesehen, als Lizenz eines Programmpakets wären sie ungewöhnlich. Die Bindung an benannte Pakete verhindert, dass ein neues Paket unter dieser Lizenz unbemerkt durchrutscht. Eine veraltete Liste fällt so in jedem Prüflauf auf und nicht erst bei einem Release.

## E-174 Geheimnisse der Container als Dateien

02.12.2026. Jede Variable der Konfiguration kann statt in der Umgebung in einer Datei stehen, deren Pfad `NAME_FILE` nennt. Der Analyse-Worker liest `WORKER_TOKEN_FILE` ebenso. In Compose legt der einmalige Dienst `geheimnisse` Datenbankpasswort, Adresse der Datenbank, Sitzungsgeheimnis, Worker-Token und dessen Hash im Volume `geheim` an, mit Rechten nur für Eigentümer und Gruppe. Vorhandene Dateien bleiben unverändert.

Begründung: Werte in der Umgebung stehen in `docker inspect`, in Fehlerberichten mancher Werkzeuge und in den Umgebungen aller Kindprozesse. Dateien in einem eigenen Volume erreichen nur die Dienste, die es einbinden. Ein Dienst im Stapel statt eines Skripts auf dem Rechner hält den Start bei einem Befehl und braucht kein Werkzeug außer Docker.

## E-175 Passwörter der Demo nur auf der Konsole von make demo

02.12.2026. Die Einrichtung der Demo schreibt die Passwörter der drei Demokonten in eine Datei im Volume `geheim`. `make demo` zeigt sie am Ende einmal mit `docker compose exec` an. Die Befehlszeile gibt Fehler ohne lokale Variablen aus.

Begründung: Im Container ist die Konsole eines Dienstes sein Protokoll, `docker compose logs` zeigt es jedem mit Zugriff auf Docker, auch Wochen später. Passwörter gehören nicht ins Protokoll. Die Ausgabe über `exec` erreicht nur das Terminal, das die Demo gestartet hat.

## E-176 Demo als Ergänzung zu compose.yml

02.12.2026. `compose.demo.yml` ergänzt `compose.yml` um den Dienst `demo` und ein Volume für die Fotos. `make demo` startet beide Dateien mit den Profilen für Analyse und Sprachmodell unter dem Projektnamen `feldblick-demo`.

Begründung: Eine eigene vollständige Datei hätte Datenbank, Anwendung, Worker und Sprachmodell doppelt beschrieben, und jede Änderung am Betrieb müsste zweimal gepflegt werden. Mit der Ergänzung läuft die Demo genau so wie der Betrieb, nur mit Fotos und Konten. Der eigene Projektname trennt ihre Volumes von denen eines Betriebs auf demselben Rechner.

## E-177 Ohne GPU bedient der CPU-Worker auch die GPU-Warteschlange

02.12.2026. In Compose bedient der Analyse-Worker auf der CPU die Warteschlangen `CPU,GPU`, einstellbar über `ANALYSE_QUEUES`. Mit einer GPU nach Bedarf setzt der Betrieb `ANALYSE_QUEUES=CPU`.

Begründung: Artbestimmung, Zählung und Strukturanalyse stehen in der GPU-Warteschlange. Ohne GPU-Anbieter blieben sie für immer liegen, und die Demo zeigte keine Ergebnisse. Auf der CPU dauern diese Aufträge länger, laufen aber mit denselben Modellen.

## E-178 Modelle laden mit Python im Abbild

02.12.2026. `python -m feldblick_analyse laden` lädt fehlende Modellgewichte nach `deploy/modelle.lock` wie `deploy/modelle-laden.sh`, mit Teildatei, Prüfsumme und Schlüssel nur an die Modellquelle. Der Dienst `modelle` in Compose nutzt ihn.

Begründung: Das schlanke Abbild des Workers bringt weder curl noch sha256sum mit. Eine zweite Umsetzung in Python vermeidet zusätzliche Pakete im Abbild. Beide Wege prüfen dieselbe Sperre, ein Test prüft den Python-Weg mit derselben Anordnung wie das Skript.

## E-179 Weitergeleitete Adresse aus dem Proxy

02.12.2026. Compose setzt `FORWARDED_ALLOW_IPS=*`. Die Anwendung übernimmt die Adresse aus `X-Forwarded-For`, etwa für die Grenze der Anmeldeversuche. Die Beispiele für Caddy und nginx überschreiben den Kopf mit der Adresse des Browsers statt anzuhängen.

Begründung: Der Port ist nur an localhost gebunden, Anfragen kommen also vom Proxy auf demselben Rechner, aus Sicht des Containers aber über die Brücke von Docker mit wechselnder Adresse. Ohne diese Einstellung sähe die Anwendung alle Nutzer unter einer Adresse, und eine Sperre nach Fehlversuchen träfe alle.

## E-180 LZW-komprimierte GeoTIFFs mit imagecodecs

02.12.2026. Die Anwendung hängt von `imagecodecs` (BSD-3-Clause) ab. Ein Test lädt ein GeoTIFF mit LZW-Kompression hoch.

Begründung: Beim ersten Start der Demo in Containern lehnte die Aufnahme alle Luftbilder aus NeonTreeEvaluation ab. `tifffile` liest LZW nur mit `imagecodecs`, und offene Luftbilder sind meist so komprimiert. Die bisherigen Tests nutzten nur unkomprimierte Dateien.

## E-181 Orte der Demofotos laut Quelle

02.12.2026. Die Demofotos stehen am Ort, den ihre Quelle nennt. Für iNaturalist ist das die Mitte der Rasterzelle von 0,1 Grad aus dem Prüfsatz mit 6 km Genauigkeit, für das Eindhoven Wildflower Dataset die Mitte des Raums Eindhoven mit 10 km Genauigkeit, für NeonTreeEvaluation die Georeferenz der Kachel.

Begründung: Genaue Fundorte gibt es für die ersten beiden Quellen in den Prüfsätzen nicht, und ein erfundener Punkt wäre eine falsche Angabe. Die Genauigkeit macht die Verallgemeinerung in Karte und Export sichtbar.

## E-182 Skripte für Google Cloud laufen ohne Schalter als Trockenlauf

02.12.2026. Jedes Skript in `deploy/gcp` gibt ohne Schalter nur die Befehle aus, die es ausführen würde, und ruft weder `gcloud` noch `docker` auf. Erst `--ausfuehren` führt sie aus und verlangt dann eine eigene `einstellungen.env`. Ein Test prüft mit Attrappen für beide Werkzeuge, dass der Trockenlauf nichts aufruft.

Begründung: Die Skripte legen Instanzen mit GPU an, die Geld kosten. Ein versehentlicher Aufruf soll nichts anlegen. Die Ausgabe des Trockenlaufs ist zugleich die vollständige Befehlsfolge zum Nachlesen und lässt sich Zeile für Zeile kopieren.

## E-183 Nur Geheimnisse, die zwischen Instanzen wandern, liegen im Secret Manager

02.12.2026. Datenbankpasswort, Sitzungsgeheimnis und Worker-Token entstehen auf der Web-Instanz im Volume `geheim` wie in jedem Betrieb nach Compose. In den Secret Manager kommen nur das Worker-Token für die GPU-Instanz und ein optionaler Schlüssel für Modelle mit eingeschränktem Zugang. Die GPU-Instanz legt beide als Dateien ab und bindet sie schreibgeschützt in den Container ein.

Begründung: Die Web-Instanz braucht ihre Geheimnisse nur lokal, ein zweiter Ort wäre ein zweiter Angriffspunkt. Die GPU-Instanz entsteht dagegen ohne Zutun und braucht das Token beim Hochfahren. Als Datei steht es weder in der Umgebung des Containers noch in `docker inspect`.

## E-184 Die Anwendung steuert die GPU ohne Schlüsseldatei

02.12.2026. Die Web-Instanz läuft mit dem Dienstkonto `feldblick-app`. Die Anwendung holt ihr Zugangstoken beim Metadatendienst der Instanz. Die eigene Rolle `feldblickGpuSteuerung` enthält nur `compute.instances.get`, `start` und `stop` und ist an die GPU-Instanz gebunden, nicht an das Projekt.

Begründung: Eine Schlüsseldatei für ein Dienstkonto kann kopiert werden und läuft nicht ab. Über den Metadatendienst gibt es kurzlebige Token ohne Datei. Die Bindung an die eine Instanz verhindert, dass ein entwendetes Token andere Instanzen startet.

## E-185 Eigenes Netz, GPU-Instanz ohne eingehende Verbindungen

02.12.2026. Die Skripte legen ein eigenes Netz `feldblick` an, statt das Netz `default` zu nutzen. Eingehend erlaubt sind nur 80 und 443 an der Web-Instanz und SSH aus dem Bereich des Identity-Aware Proxy. Der Worker der GPU-Instanz verbindet sich von innen über HTTPS mit der Web-Instanz.

Begründung: Das Netz `default` öffnet SSH, RDP und ICMP für alle Adressen. Der Worker braucht keine eingehende Verbindung, weil er Aufträge selbst holt.

## E-186 Kostenübersicht ohne eingetragene Preise

02.12.2026. `feldblick kosten` rechnet die Kosten im Monat für 100, 1.000 und 10.000 Fotos nach Bedarf gegen Dauerbetrieb nur aus Werten einer TOML-Datei. Die Vorlage enthält keine Preise und keine Laufzeiten. Fehlt ein Wert, nennt das Werkzeug ihn und rechnet nicht. Quelle und Stand der Preise stehen im Bericht.

Begründung: Preise ändern sich und hängen von Region, Maschinentyp und Vertrag ab. Ein Preis im Repository wäre bald falsch und sähe trotzdem belastbar aus. Die Rechenzeit je Foto auf der GPU ist erst nach dem Messpaket bekannt.

## E-187 Web-Instanz mit 16 GB Speicher

02.12.2026. Die Vorlage nennt `e2-standard-4` für die Web-Instanz statt einer Maschine mit 8 GB.

Begründung: Auf der Web-Instanz laufen Datenbank, Anwendung, App-Worker, Analyse-Worker auf der CPU und das Sprachmodell. Das Sprachmodell belegt in der Demo etwa 3,6 GB, der Analyse-Worker knapp 3 GB. Mit 8 GB bliebe für die Datenbank und den Zwischenspeicher des Systems zu wenig.

## E-188 Grauer Auszug der Grundkarte für Entwicklung und Bildschirmfotos

02.12.2026. `tools/grundkarte/auszug.py` lädt einmalig die Vektorkacheln von basemap.de rund um die Beispielorte und legt sie als PMTiles-Archiv mit dem grauen Stil `bm_web_gry` ohne Beschriftungen und Symbole unter `web/public/karten` ab. Der Entwicklungsbetrieb nutzt diesen Auszug, wenn er vorliegt, sonst die leere Karte. Beide Dateien sind von git ausgenommen, `make bilder` erzeugt sie bei Bedarf.

Begründung: Der Entwicklungsbetrieb schickt keine Anfrage ins Netz, Bildschirmfotos auf leerem Grund zeigen aber nicht, wie die Karten im Betrieb wirken. Der graue Stil tritt hinter Gebiet, Probeflächen und Fotos zurück, die Daten tragen die Farbe. Ohne Beschriftungen braucht der Stil weder Schriften noch Symbolgrafiken vom Server. Die Kacheln stehen unter CC BY 4.0 und tragen die Namensnennung mit Datum.

## E-189 Kalibrierung aus einem Validierungslauf über die Oberfläche übernehmen

02.12.2026. Im Bericht eines erfolgreichen Laufs der Artbestimmung kann die Administration den Lauf mit Begründung als Kalibrierung übernehmen (`POST /api/v1/quality/runs/{id}/calibration`). Es gilt dieselbe Prüfung wie beim Befehl `feldblick validierung aktivieren`. Der Kalibrierteil muss von genau einem Modell stammen. Ein Lauf gegen den Simulator lässt sich nur im Entwicklungsbetrieb mit simulierter GPU übernehmen. Jede Übernahme steht im Prüfprotokoll.

Begründung: Die Entscheidung, einer Kalibrierung zu vertrauen, fällt beim Lesen des Berichts. Ein Wechsel auf die Kommandozeile trennt beides. Die Sperre für Simulatorläufe verhindert, dass erfundene Werte im Betrieb als Zusicherung erscheinen.

## E-190 Echte Fotos mit offener Lizenz in den Bildschirmfotos

02.12.2026. Die Bildschirmfotos der Dokumentation zeigen drei Draufsichten aus dem Eindhoven Wildflower Dataset (CC BY 4.0) und zwei Nahaufnahmen aus iNaturalist (CC0). `tools/testdaten/bildschirmfotos.py` verkleinert sie, setzt Ort und Aufnahmezeit für das erfundene Beispiel am Blühstreifen und schreibt Urheber und Lizenz in EXIF und `web/bildschirmfotos/fotos/quellen.json`. Beim Hochladen gehen Lizenz und Urheber mit. Ort, Gebiet und Probeflächen liegen in offener Ackerlandschaft in Sachsen-Anhalt, verschoben gegenüber den Orten der End-to-End-Daten. Die End-to-End-Tests bleiben bei synthetischen Bildern und ihren Orten.

Begründung: Auf Rauschbildern lassen sich Markierungen, Strukturkarten und Artvorschläge nicht beurteilen, die Bildschirmfotos brauchen echte Bildinhalte. Ein Blühstreifen am Feldrand zwischen Wohnblöcken hätte der Grundkarte widersprochen. Ort und Zeit sind gesetzt, weil das Beispiel ein erfundener Blühstreifen ist. Die Quellendatei hält fest, was am Original geändert wurde.

## E-191 Ohne Kalibrierung reicht die Menge bis zum Niveau

02.12.2026. Ohne Kalibrierung enthält die Kandidatenmenge die wahrscheinlichsten Kandidaten, bis ihre Modellwerte zusammen mindestens das Niveau erreichen (`uncertainty.mass_set`). Zuvor endete sie vor dem Kandidaten, der die Summe über das Niveau hob. Die kalibrierte Vorhersagemenge folgt unverändert der konformen Schwelle. Der Text sagt „zusammen mindestens 90 Prozent“ und „Eine Abdeckung ist nicht zugesichert“.

Begründung: Eine Menge, deren Werte zusammen weniger als das Niveau ergeben, widerspricht dem Satz darunter. Mit der neuen Regel stimmen Menge und Erläuterung überein, und die Menge ist nie leer. Die Zusage einer Abdeckung bleibt der kalibrierten Menge vorbehalten.

## E-192 Bildschirmfotos mit GPU nach Bedarf

02.12.2026. Der eigene Entwicklungsbetrieb der Bildschirmfotos läuft mit `SIM_GPU_NACH_BEDARF=1`. GPU-Aufträge warten wie im Betrieb, bis die Steuerung die simulierte Instanz gestartet hat.

Begründung: Ohne den Schalter bediente ein Worker beide Warteschlangen auch ohne Sitzung. Aufträge außerhalb einer Sitzung trugen keine Kosten, und die Kostenübersicht zeigte für ein Projekt mit GPU-Zeit „0,00 €“. Mit Sitzungen wie im Betrieb trägt jeder GPU-Auftrag seinen Anteil.

## E-193 Insekten auf Blüten in Himmelblau

02.12.2026. Rahmen für Insekten auf Blüten tragen Himmelblau aus Okabe-Ito statt Zinnoberrot. Blüten bleiben orange, Baumkronen blaugrün, unbekannte Gruppen rötliches Purpur.

Begründung: Orange und Zinnoberrot liegen bei Rot-Grün-Schwäche nah beieinander, gerade dort, wo Insekten auf orange markierten Blüten sitzen. Die Prüfung der Palette ergibt für Orange und Himmelblau einen Abstand von über 20 bei allen drei Formen der Farbsehschwäche, alle drei Rahmenfarben sind paarweise unterscheidbar.

## E-194 Menge und Kennzeichnung folgen der angezeigten Liste

02.12.2026. Zeigt die Artenliste die Werte ohne Vorwissen, kommen Menge, Kennzeichnung der Kalibrierung und Satz zur Menge aus dem Ergebnis ohne Vorwissen. Die Legende nennt die Größe der ganzen Menge. Die Liste zeigt mindestens acht und höchstens zwölf Zeilen, gehören mehr Arten zur Menge, nennt die Legende, wie viele fehlen. Werte knapp unter 100 Prozent erscheinen als „> 99 %“, Werte knapp über 0 als „< 1 %“, in Beschreibungen als „über 99 Prozent“.

Begründung: Die Liste zeigte Werte ohne Vorwissen, aber die Kennzeichnung des Vorwissens und nur die Zahl der sichtbaren Arten der Menge. So standen „98 %“, „nicht kalibriert“ und eine Menge von acht Arten nebeneinander, obwohl die Menge kalibriert war und zehn Arten umfasste. Gerundete 100 Prozent sähen bei einem Modellwert wie Gewissheit aus.

## E-195 Startwerte der Instanz auch im Entwicklungsbetrieb

02.12.2026. Der Entwicklungsbetrieb legt die Einstellungen der Instanz aus `config/entwicklung/instanz.yaml` an wie der Server im Betrieb. Damit steht über jeder Seite das Hinweisband, dass Ergebnisse aus dem Simulator und externe Dienste aus Aufzeichnungen und Attrappen stammen, auch in den Bildschirmfotos.

Begründung: Der Entwicklungsbetrieb richtet die Datenbank selbst ein und übersprang dabei die Startwerte. Ohne Band ließen sich Simulatorwerte in Arten und Begutachtung für echte Bestimmungen halten.

## E-196 Volksnamen mit Umlauten

02.12.2026. Die Namenswahl aus GBIF zählt Schreibweisen mit und ohne Umlaute als einen Namen und nimmt die Schreibweise mit Umlauten und ß. Varianten mit ß nach kurzem Vokal wie „Walnuß“ gelten als alte Rechtschreibung und bleiben unberücksichtigt. Gibt es nur eine Umschrift, setzt eine Regel ae, oe und ue außer nach q und nach Vokalen in Umlaute um, Eigennamen wie „Carmichael“ ausgenommen. Die Kandidatenliste ist mit dieser Regel nachgezogen.

Begründung: Ein Teil der Quellen in GBIF liefert deutsche Namen nur in Umschrift, etwa „Gebraeuchlicher Loewenzahn“. In Prüfliste und Beschreibung wirkt das wie ein Fehler der Anwendung. Die Regel ändert nur Namen ohne Umlaute und lässt bestehende Schreibweisen unberührt.

## E-197 Einstellungen aus .env erreichen die Container

02.12.2026. `compose.yml` reicht jede Variable der Anwendung an Anwendung und App-Worker weiter, wenn sie in `.env` steht, sonst gilt die Voreinstellung der Anwendung. Schlüssel wie `SCALEWAY_SECRET_KEY` und `LLM_API_KEY` kommen nur als Datei über `NAME_FILE` an. `.env.example` nennt den Dienst `sprachmodell` als Endpunkt und die Variablen für Compose.

Begründung: Bisher reichte Compose nur zwölf Variablen weiter. Budget, Dienste, Grenzen und Sitzungsdauer aus `.env` blieben ohne Wirkung, und eine Kopie der Vorlage hätte das Sprachmodell unter einem falschen Namen gesucht. Schlüssel als Datei stehen nicht in der Umgebung der Container.

## E-198 Prüfung einer laufenden Instanz

02.12.2026. `feldblick pruefen` meldet für Datenbank, Schema, Konto der Administration, Kandidatenliste, App-Worker, Worker je Warteschlange und Sprachmodell „in Ordnung“, „Hinweis“ oder „fehlt“ mit dem nächsten Schritt und endet mit Code 1, solange etwas fehlt. Den App-Worker erkennt die Prüfung an liegengebliebenen Aufträgen, weil er keinen Herzschlag meldet. Ohne Sprachmodell gibt es nur einen Hinweis.

Begründung: `/health/ready` sagt nur, dass die Datenbank erreichbar ist. Eine Installation kann trotzdem unbrauchbar sein, etwa ohne Kandidatenliste oder ohne Worker für die GPU-Warteschlange. Der Befehl macht das Ende jeder Installationsvariante prüfbar und eignet sich für eine regelmäßige Überwachung.

## E-199 Modellgewichte aus einem Ordner

02.12.2026. `deploy/modelle-ordner.yml` bindet das Volume `modelle` an einen Ordner des Rechners. Der Dienst `modelle` prüft die vorhandenen Dateien gegen die Sperre und lädt nur, was fehlt.

Begründung: Modellgewichte umfassen fast 8 GB. Für Instanzen ohne Netz, mit eigenem Datenträger für Modelle oder für eine zweite Installation auf demselben Rechner ist ein erneutes Laden unnötig. Die Prüfsummen sichern auch kopierte Gewichte ab.

## E-200 Schwellen für ein Modell-Update

02.12.2026. Ein neues Modell oder eine neue Revision kommt nur in ein Release, wenn ein Validierungslauf auf denselben Prüfsätzen keine Kennzahl über die Schwellen in `docs/wartung-und-releases.md` hinaus verschlechtert, etwa 2 Prozentpunkte bei Top-1 oder 0,02 beim Kalibrierungsfehler. Ausnahmen brauchen eine eigene Entscheidung mit dem Vergleich als Beleg.

Begründung: Ohne feste Schwelle entschiede der Eindruck. Die Werte sind gesetzt, nicht gemessen. Sie sollen zufällige Schwankungen zwischen zwei Läufen zulassen und spürbare Verschlechterungen aufhalten. Nach den ersten Vergleichen mit echten Modellen werden sie an den Konfidenzintervallen der Prüfsätze überprüft.

## E-201 Soll im Mengendiagramm als Ring

02.12.2026. Das Diagramm „Abdeckung gegen Mengengröße“ zeigt das Niveau als hohlen Ring auf seiner Höhe, ohne Linie zum gemessenen Punkt. Fast gleich gerichtete Pfeile der Ordination werden zu einem Pfeil mit beiden Namen.

Begründung: Strich und gestrichelte Verbindung sahen wie Fehlerbalken oder Intervalle aus. Zwei Pfeilspitzen am selben Ort ließen sich ihren Namen nicht zuordnen.

## E-202 Start auf dem Schema einer neueren Version

02.12.2026. Findet die Anwendung beim Start in `alembic_version` eine Revision, die ihr Codestand nicht kennt, migriert sie nicht, meldet das und startet trotzdem. Eine bekannte Revision oder eine leere Datenbank migriert sie wie bisher bis zum neuesten Stand.

Begründung: Der Rückfall auf die vorige Version setzt voraus, dass sie auf dem erweiterten Schema der neuen läuft. Ohne diese Regel bräche Alembic den Start mit einer unbekannten Revision ab, und der Rückfall führte immer über die Sicherung. Dass die vorige Version tatsächlich auf dem neuen Schema arbeiten kann, sichert das Muster erweitern und zusammenziehen aus `docs/wartung-und-releases.md`.

## E-203 Beispielsatz der Arten mit Fundort

02.12.2026. Die erzeugten Einträge des Beispielsatzes `beispiel-arten` tragen eine Rasterzelle von 0,1 Grad und ein Funddatum, wie die Einträge echter Prüfsätze. Ein Validierungslauf im Entwicklungsbetrieb misst damit auch die Wirkung des Vorwissens, und eine übernommene Kalibrierung gilt für Mengen mit Vorwissen.

Begründung: Ohne Fundort blieb das Vorwissen im Entwicklungsbetrieb immer unkalibriert. Jede Fotoansicht mit Vorwissen zeigte deshalb „noch nicht kalibriert“, und weder Tests noch Bildschirmfotos zeigten den Zustand, in dem eine Instanz nach einem Validierungslauf arbeitet. Die Zelle liegt beim Gebiet der Beispielerhebung, die Bilder bleiben erzeugte Farbflächen.

## E-204 Worker warten bei Drosselung

02.12.2026. Antwortet die Anwendung einem Worker beim Laden einer Eingabe, beim Lebenszeichen, beim Liefern oder beim Melden eines Fehlers mit 429 oder 503, wartet der Worker die Zeit aus `Retry-After`, höchstens 60 Sekunden, und versucht es bis zu fünfmal. Die Begrenzung je Adresse für `/api/intern/` bleibt.

Begründung: Im Messbetrieb liefen Analyse-Worker und App-Worker von derselben Adresse. Sie teilten sich den Topf der Begrenzung, und ein Worker verwarf einen frisch abgeholten Auftrag, weil das Laden des Bildes mit 429 endete. Der Auftrag lag dann bis zum Ablauf seiner Frist. Die Begrenzung ganz aufzuheben, ließe die interne Schnittstelle ohne Schutz gegen Fluten vor der Prüfung des Tokens.

## E-205 Schweizer Schreibung in Volksnamen

02.12.2026. Deutsche Volksnamen aus den Checklisten erhalten ß in den Wortstämmen weiß, groß, Fuß, süß, Geiß und Strauß, wenn eine Quelle sie in Schweizer Schreibung mit ss führt, etwa „Weisse Zaunrübe“. Andere Doppel-s bleiben, wie in „Haselnuss“ oder „Russischer Beinwell“. Die Kandidatenliste ist mit dieser Regel neu geschrieben, ihre Prüfsumme im Manifest erneuert.

Begründung: Die Oberfläche richtet sich an Fachleute in Deutschland. Gemischte Schreibungen in einer Liste wirken nachlässig. Eine feste Liste von Stämmen trifft die häufigen Fälle, ohne richtige Doppel-s zu verändern. Die englischen Namen, die in die Texte der Artbestimmung eingehen, ändern sich nicht, Ergebnisse und abgelegte Läufe bleiben gültig.

## E-206 Ein Bau je Abbild, Version in jedem Tag

02.12.2026. In `compose.yml` baut jedes Abbild genau ein Dienst, `geheimnisse` die Anwendung und `modelle` den Analyse-Worker. Alle anderen Dienste nutzen das Abbild mit `pull_policy: never`. Alle eigenen Abbilder tragen die Version im Tag, `feldblick-app:<Version>`, `feldblick-analyse:<Version>-cpu` und `feldblick-db:16-<Version>`, auch in den Ergänzungen für Google Cloud und den eigenen Server. Das Abbild der GPU-Instanz in der Cloud trägt zusätzlich den Tag `gpu`, den die Instanz beim Start holt.

Begründung: Bei einer Installation zeigte sich, dass zwei Dienste dasselbe Analyse-Abbild gleichzeitig bauten und entpackten. Das verdoppelte Zeit und Platz und ließ eine knappe Platte volllaufen. Ohne Version im Tag überschrieb ein Update die Abbilder von Analyse und Datenbank, und ein Rückfall lief dann mit den neuen weiter, entgegen dem Handbuch.

## E-207 Zertifikat für den Bau als eigene Ergänzung

02.12.2026. Hinter einem Proxy mit eigener Zertifizierungsstelle reicht `deploy/ca-bundle.yml` die Datei aus `CA_BUNDLE` als Build-Geheimnis an die beiden bauenden Dienste weiter. `compose.yml` selbst nennt kein Geheimnis für den Bau.

Begründung: Ein fester Eintrag in `compose.yml` bräuchte für alle anderen Installationen einen Ersatzwert wie `/dev/null`, den nicht jede Version von Compose als Geheimnis annimmt. Als Ergänzung in `COMPOSE_FILE` wirkt das Zertifikat bei jedem Befehl, und `CA_BUNDLE` ist dort Pflicht, sodass ein Tippfehler sofort auffällt. Das Zertifikat gelangt nur in die Bauschritte, nicht in die Abbilder.

## E-208 Gesundheit der Datenbank erst nach der Einrichtung

02.12.2026. Die Prüfung der Gesundheit von `db` fragt PostgreSQL über TCP auf `127.0.0.1` und nicht über den Unix-Socket.

Begründung: Auf einem neuen Volume betreibt das Abbild von PostgreSQL für die Einrichtung zuerst einen Server nur am Socket und startet danach neu. Die Prüfung über den Socket meldete schon diesen ersten Server als gesund. Bei der Wiederherstellung traf `pg_restore` dann genau dessen Herunterfahren. Über TCP antwortet erst der eigentliche Server.

## E-209 Warteschlange statt GPU ohne GPU-Anbieter

02.12.2026. Ohne GPU-Anbieter (`GPU_PROVIDER=none`) und mit einem Worker, der die Warteschlange GPU bedient, meldet die Schnittstelle für wartende Aufträge dieser Warteschlange den Zustand `ungesteuert`. Die Fotoansicht zeigt dann die Position in der Warteschlange wie bei jedem anderen Auftrag und nicht „Wartet auf die GPU“.

Begründung: In der Variante ohne GPU rechnet der Worker auf der CPU auch die Aufträge der Warteschlange GPU. Der Text „Wartet auf die GPU“ ließ eine Betreiberin eine fehlende GPU vermuten, und das Handbuch führte ihn als Störung. Fehlt ein Worker für die Warteschlange, bleibt der Hinweis mit Grund wie bisher.

## E-210 Sicherung mit Pause der schreibenden Dienste

02.12.2026. Das Handbuch hält für eine Sicherung Anwendung, App-Worker und Analyse-Worker an, bevor Datenbank und Dateien gesichert werden, und legt jede Sicherung mit `umask 077` in einem eigenen Verzeichnis mit Datum ab.

Begründung: Eine Sicherung der Datenbank im Betrieb und der Dateien danach ergibt zwei Zeitpunkte, ein Upload dazwischen hinterlässt einen Datensatz ohne Datei. Die Pause dauert wenige Minuten und unterbricht laufende Analysen, die danach neu beginnen. Ohne `umask` wären Datenbank und Geheimnisse für alle Kennungen des Rechners lesbar, und jede Sicherung überschrieb die vorige.

## E-211 Artvorschlag je Cluster erst ab der Hälfte

02.12.2026. Die Strukturanalyse zeigt für einen Cluster einen Artvorschlag nur, wenn der beste Kandidat mindestens 50 Prozent erreicht. Darunter steht „Kein belastbarer Artvorschlag“.

Begründung: Ein Cluster fasst Bildteile mit ähnlichen Merkmalen zusammen, oft mehrere Arten. Ein Vorschlag mit einem Drittel wirkt in der Liste wie eine Bestimmung und widersprach in der Oberfläche dem Namen des Clusters. Die Grenze ist bewusst einfach und gilt bis zu einer Messung der Vorschläge je Cluster.

## E-212 Hochladen mit CC BY nur mit Namen

02.12.2026. Ist für einen Stapel eine Lizenz mit Namensnennung gewählt, sperrt die Oberfläche das Hochladen, bis ein Name für Urheberin oder Urheber eingetragen ist. Die Schnittstelle nimmt Fotos weiter ohne Namen an, etwa für Werkzeuge, die den Namen aus den Metadaten der Kamera nachtragen.

Begründung: Ohne Namen lässt sich ein Foto unter CC BY nicht korrekt weitergeben, auch nicht im Darwin-Core-Export. Ein Hinweis allein ging in der Oberfläche leicht unter. Wer keinen Namen nennen will, wählt CC0 oder interne Nutzung.

## E-213 Nummern an den Pfeilen der Ordination

02.12.2026. Die Pfeile der Ordination tragen an der Spitze eine Nummer, die Namen der Klassen stehen in einer Legende unter dem Diagramm.

Begründung: Namen an den Spitzen überlagerten sich bei Pfeilen in ähnlicher Richtung und mussten abrücken. Dann ließ sich nicht mehr erkennen, welcher Name zu welchem Pfeil gehört. Eine Nummer braucht wenig Platz und bleibt an ihrer Spitze.

## E-214 Höhe des Betrachters nach dem Seitenverhältnis

02.12.2026. Auf Bildschirmen ab 520 Pixeln Breite folgt die Höhe des Bildbetrachters dem Seitenverhältnis des Fotos, höchstens der Höhe der Spalte. Querformate füllen so die Breite ohne schwarze Bänder, Hochformate behalten seitliche Ränder. Der Kopf der Fotoansicht hat eine eigene Zeile für Art, Wert und Zustand, nichts darin wird gekürzt.

Begründung: Bei fester Höhe blieben bei Querformaten oben und unten breite schwarze Flächen, und das Foto wirkte klein. Die gekürzte Kopfzeile schnitt ausgerechnet den Hinweis ab, ob der Wert mit Vorwissen gilt.

## E-215 Widerspruch zwischen Bild und Vorwissen als Prüfgrund

02.12.2026. Verdrängt das Vorwissen aus Fundmeldungen den ersten Kandidaten des Bildes, entsteht der Hinweis `vorwissen_verdraengt_bild`. Er erhöht die Prüfpriorität, und die Fotoansicht nennt im Kopf neben dem Ergebnis mit Vorwissen auch das Ergebnis nach dem Bild allein. Das Gewicht des Vorwissens bleibt so, wie es der Kalibrierteil bestimmt.

Begründung: Ohne Meldungen im Umkreis stützt sich das Vorwissen auf die Häufigkeit im Bundesland und in Deutschland und kann eine seltene Art mit hohem Bildwert verdrängen. Auf dem Prüfsatz hebt es die Top-1-Genauigkeit trotzdem deutlich. Ein von Hand gesenktes Gewicht ohne lokale Meldungen wäre eine ungemessene Regel. Der Widerspruch gehört deshalb zu Fachleuten und steht offen in der Ansicht.

## E-216 Fotoansicht mit einer Rollebene

02.12.2026. Ab 1100 Pixeln Breite rollt in Foto- und Fallansicht nur die Seite. Die Bildspalte bleibt unter dem Kopf stehen, das Foto folgt seinem Seitenverhältnis, und der freie Platz darunter zeigt Rasterzelle, Umkreis und Fundort des Vorwissens. Bleiben dort höchstens 200 Pixel frei, etwa bei Hochformaten, steht die Karte stattdessen im Reiter Arten. Sie erscheint nie an beiden Stellen. Die Reiterleiste bleibt beim Rollen oben.

Begründung: Eine eigene Rollleiste im Seitenfeld neben der Rollleiste der Seite schnitt Inhalte mitten in der Zeile ab, und unter Querformaten blieb eine leere Fläche. Mit einer Rollebene bleibt das Foto beim Lesen der Ergebnisse sichtbar, und die Minikarte mit dem Umkreis der Fundmeldungen steht neben den Artkandidaten.

## E-217 Wiesenarten im Analyse-Simulator

02.12.2026. Stehen typische Arten von Wiesen und Blühstreifen in der Kandidatenliste, wählt der Simulator die richtige Art unter ihnen passend zur vorherrschenden Blütenfarbe des Fotos und hebt die übrigen Wiesenarten leicht an. Sonst zieht er wie bisher aus der ganzen Liste.

Begründung: Bei gleichverteilter Wahl standen in Beispielen und Bildschirmfotos Fichten und Moorgräser auf Wiesenfotos. Das untergrub die Ansichten, die überzeugen sollen, obwohl die Werte ohnehin als simuliert gekennzeichnet sind.

## E-218 Prüfliste auf dem Telefon

02.12.2026. Unter 640 Pixeln Breite zeigt die Prüfliste eine kurze Einleitung, die Filter liegen in einer Klappe, und Foto und Vorschlag eines Falls stehen ohne eigene Beschriftung.

Begründung: Einleitung und Filter füllten den ersten Bildschirm, der erste Fall begann darunter. Auf dem Telefon zählt der schnelle Blick auf die Fälle. Auf größeren Bildschirmen bleibt alles sichtbar.

## E-219 Gleichnamige Arten der Kandidatenliste zusammengeführt

02.12.2026. GBIF führt manche Arten unter zwei oder drei Schlüsseln mit gleichem Namen und anderer Autorschaft, etwa *Taraxacum officinale* Weber ex F.H.Wigg. und *Taraxacum officinale* Weber. Die Liste „Gefäßpflanzen Deutschland“ enthielt so 56 Namen mehrfach. Bauen und Laden der Liste führen gleichnamige Einträge zum Schlüssel mit den meisten Nachweisen zusammen. Er übernimmt die Nachweise und fehlende Volksnamen der übrigen, deren Schlüssel stehen in `merged_keys`. Die mitgelieferte Liste hat damit 3.942 statt 4.000 Arten.

Begründung: Die Artbestimmung bildet ihre Textmerkmale aus Klassifikation und Namen. Gleichnamige Einträge bekamen dieselben Merkmale und teilten sich die Wahrscheinlichkeit, und die Begutachtung zeigte dieselbe Art zweimal, einmal ohne Volksnamen. Die Kalibrierung hängt am Modell und nicht an der Liste und bleibt gültig. Die Messung auf der CPU lief noch mit der alten Liste. Dort zählten mindestens 7 Fotos als Fehler, deren Name stimmte, ihr Bericht nennt die Auswirkung.

## E-220 Hinweise je Art nennen die Art und prüfen den weiten Umkreis

02.12.2026. Die Hinweise „keine Fundmeldung im Umkreis von 50 km“ und „wenige Beobachtungen in diesem Monat“ nennen die betroffenen Arten und stehen je Art in einer Zeile. Der Satz zum Prüfgrund nennt höchstens drei Namen und sonst zwei mit der Zahl der weiteren Arten. Der Hinweis zum weiten Umkreis entsteht nur, wenn die Art auch im engen Umkreis fehlt. Hat die Antwort für 50 km weniger Meldungen als die für 10 km, gilt sie als widersprüchlich und fehlt, ein Hinweis entsteht dann nicht.

Begründung: Ohne Namen bezog sich ein Hinweis scheinbar auf den ersten Kandidaten, auch wenn er eine andere Art der Menge betraf, und gleich lautende Zeilen standen untereinander. Der weite Umkreis enthält den engen. Weniger Meldungen dort zeigen Antworten aus verschiedenen Ständen oder eine unvollständige Antwort. Ein Hinweis auf fehlende Meldungen wäre dann eine Behauptung ohne Grundlage.

## E-221 Fundmeldungen als Punkte in der Minikarte

02.12.2026. Nach dem Vorwissen fragt Feldblick für die drei wahrscheinlichsten Arten einzelne Fundmeldungen im Umkreis der Zellmitte ab, höchstens 100 je Art, nur Beobachtungen mit Koordinate und ohne räumlichen Mangel und nur aus Datensätzen unter CC0 1.0 oder CC BY 4.0. Die Antworten liegen im Zwischenspeicher, jede Abfrage wird ein Beleg mit den Schlüsseln der Datensätze. Die Minikarte zeigt die Punkte in drei Farben aus Okabe-Ito (Blau, Zinnober, Blaugrün, geprüft gegen Farbfehlsichtigkeit mit einem Abstand von mindestens 11), die Legende nennt Art und Zahl der Treffer, und die Tabelle der Fundmeldungen trägt dieselbe Farbe vor dem Namen. Umkreis, Rasterzelle und Prüfkreis sind grau gezeichnet. Fehlen die Punkte, etwa weil GBIF nicht antwortet, bleibt das Vorwissen unverändert.

Begründung: Eine Minikarte zeigt die Fundmeldungen am Ort. Die Umkreissuche liefert nur Zählungen je Art. Punkte zeigen, ob Meldungen nahe am Foto oder am Rand des Umkreises liegen. Einzelne Meldungen erscheinen in der Oberfläche, deshalb gilt der Lizenzfilter, auch wenn er die Punkte etwa halbiert. Die Abfrage sendet wie alle anderen nur die Zellmitte. Farbe trägt auf der Karte nur die Art, damit niemand Umkreis und Art verwechselt.

## E-222 Validierungsläufe und Entwicklungsbetrieb nutzen den kontrollierten Client

02.12.2026. Das Vorwissen der Validierungsläufe baute einen eigenen HTTP-Client und umging damit Abschaltung, Offline-Betrieb, Kennung und die Attrappen des Entwicklungsbetriebs. Es nutzt jetzt `external.client()` wie der Betrieb. Der Entwicklungsbetrieb setzt die Attrappen vor dem Einrichten und liefert ein stimmiges Vorwissen für die Beispielfotos bei Magdeburg, mit Sachsen-Anhalt als Bundesland, häufigen Wiesenarten im Umkreis und einem weiten Umkreis, der den engen enthält. Der Hauptweg im End-to-End-Test wertet eine Verbindung zum Proxy des Rechners als fremd.

Begründung: In den Bildschirmfotos standen echte Zählungen aus Sachsen-Anhalt neben einer leeren Antwort der Attrappe für 50 km. Ein Validierungslauf hatte sie über den Proxy geholt, und die Fotoansicht las sie aus dem gemeinsamen Zwischenspeicher. Die Prüfung der Verbindungen sah nur eine Adresse auf dem eigenen Rechner und schlug nicht an.

## E-223 Feinschliff von Foto- und Begutachtungsansicht

02.12.2026. Foto- und Begutachtungsansicht klappen die Navigation ein, solange niemand selbst gewählt hat, und das Seitenfeld ist mit 480 bis 560 Pixeln etwas schmaler. Karten sagen, solange Kacheln laden, „Grundkarte lädt“ und bieten bei fehlenden Kacheln „Erneut versuchen“ an. Die Zählung erklärt die erwartete Anzahl als Summe der Wahrscheinlichkeiten, Markierungen unter 50 % sind gestrichelt. Der Hinweis zum eingeschränkten Vorwissen nennt die fehlenden Angaben, und ein Satz unter der Tabelle nennt die Bezugsgröße der Anteile im Vorwissen. Sätze der Beschreibung zu vorgeschlagenen Taxa zählen Artbestimmungen und Fotos, nehmen den höchsten Wert eines ganzen Fotos, sagen „in einem Ausschnitt“, wenn es nur Ausschnitte gibt, und nennen die vorgemerkten Bestimmungen. Probeflächen tragen auf der Karte ihre Kennung mit einem Quadrat an der oberen rechten Ecke. Ebenen ohne Inhalt heißen „Keine Baumkronen erkannt“ und lassen sich nicht bedienen. Die Prüfliste zeigt beim Laden Skelette in der Form von Kennzahlen und Zeilen und im Fehlerfall keine Kennzahlen.

Begründung: Ein großes Foto ist der Kern einer bildzentrierten Ansicht, die Navigation wird dort selten gebraucht. Eine leere Karte ohne Hinweis wirkt kaputt. Die Zahl der Markierungen lag außerhalb des Intervalls der erwarteten Anzahl, ohne dass ein Satz den Unterschied erklärte. „Über 99 Prozent“ stammte aus Ausschnitten und stand neben einem unsicheren Ergebnis für das ganze Foto. Kleine Probeflächen lagen unter den Fotopunkten und waren nicht zu sehen.


## E-224 Artseiten im Entwicklungsbetrieb aus der Kandidatenliste

02.12.2026. Die Aufzeichnungen von GBIF enthalten nur die Artseiten zweier Arten. Für jede weitere Art der Kandidatenliste beantwortet die Attrappe des Entwicklungsbetriebs die Artseite und die Volksnamen mit Rang, Autor, Klassifikation und den deutschen und englischen Namen aus der Liste. Arten außerhalb der Liste bleiben unbekannt.

Begründung: Der Steckbrief der Wiesenarten auf den Beispielfotos meldete GBIF als nicht erreichbar, obwohl der Dienst im Entwicklungsbetrieb gar nicht angefragt wird. Das sah wie ein Fehler aus. Die Angaben stammen ohnehin aus GBIF, denn die Kandidatenliste wurde aus dem GBIF Backbone gebaut (`docs/datenlizenzen.md`).

## E-225 Der Simulator kennt die Beispielfotos

02.12.2026. Der Analyse-Simulator erkennt die Fotos der Bildschirmfotos und der Demonstration an einem Abdruck aus Helligkeitsunterschieden. Für sie führt die Art aus der Quelle die Artbestimmung mit einem Abstand, der je Foto schwankt. Ein Ausschnitt einer Draufsicht ohne annotierte Blüte erhält ein Gras der Wiesenliste. Die Blütenerkennung nimmt die Rahmen aus den Annotationen des Eindhoven Wildflower Dataset, lässt einige aus, streut die Rahmen leicht und fügt wenige Fehlalarme mit kleinen Werten hinzu. Unbekannte Fotos erhalten Rahmen auf farbigen Flecken in Blütengröße statt an zufälligen Stellen, bei Nahaufnahmen um die große Blüte. Die Strukturanalyse des Simulators glättet die Merkmalskarte und die Clusterkarte, damit Cluster zusammenhängende Flächen bilden. Die Tabelle erzeugt `tools/testdaten/simulator_beispiele.py`. Sammelnamen des Datensatzes ordnet das Werkzeug einer Art der Kandidatenliste zu, etwa „Buttercup aggregate“ dem Scharfen Hahnenfuß.

Begründung: Die Bildschirmfotos zeigten Wilde Möhre mit über 99 Prozent auf einem Foto voller Löwenzahn, Blütenrahmen auf Gras und eine Clusterkarte wie Rauschen. Sie zeigten damit keinen der drei Kernmomente glaubwürdig. Die Werte bleiben simuliert und sind als Simulatorwerte gekennzeichnet, sie passen nur zum Foto. Validierungsläufe mit `sim_wahrheit` sind davon nicht berührt.

## E-226 Clusterfarben ohne die Farben der Rahmen

02.12.2026. Die Clusterpalette beginnt mit Blau, Rosa, Gelb, Weinrot und Zinnober. Orange, Himmelblau und Blaugrün stehen am Ende. Rahmen behalten deshalb auch über der Clusterkarte ihre Farbe und werden nicht mehr weiß. Farbfelder und Balkensegmente tragen einen dunklen Saum, der Hof der Fotopunkte auf der Erhebungskarte einen grauen Rand.

Begründung: Orange stand in Arten und Zählung für Blüten und in der Struktur für ein Cluster, Himmelblau für Insekten und für ein Cluster. Die ersten fünf Clusterfarben bleiben nach dem Prüfskript paarweise auch bei Farbfehlsichtigkeit unterscheidbar, mindestens ΔE 9,6. Gelb und das Gelb des Grünlands erreichen vor hellem Grund keinen Kontrast von 3 zu 1, der Saum gleicht das aus, und Namen stehen immer daneben.

## E-227 Feinschliff von Karten, Diagrammen und Hinweisen

02.12.2026. Die Minikarte der Fundmeldungen legt einen hellen Schleier mit 55 Prozent Deckkraft über die Grundkarte. Die Fachebenen liegen darüber und bleiben unverändert. Die Fundpunkte der wahrscheinlichsten Art sind größer und liegen oben. Die Quellenangabe aller Karten steht auf einem deckenden Plättchen mit Linie. Anteile der Cluster werden nach dem Verfahren der größten Reste auf ganze Prozent gerundet, damit sie zusammen 100 ergeben. Der Analyse-Simulator rechnet K-Means mit sechs Starts und behält den mit der kleinsten Streuung.

Begründung: Die Oberfläche zeigte die dichten schwarzen Linien der Grundkarte vor den Fundpunkten, die Punkte der vorgeschlagenen Art unter 91 anderen und Anteile mit der Summe 101 Prozent. Die Glättung im Simulator machte die Clusterzuordnung zwischen Startwerten instabiler, die Stabilität fiel unter den Mindestwert. Mehrere Starts sind bei K-Means üblich und heben sie wieder darüber.

Arten einer Vorhersagemenge mit Werten unter 1 % stehen ab der vierten Zeile gesammelt in einer Zeile, sobald es mindestens drei sind. Ein Klick zeigt sie einzeln, in der Begutachtung bleiben sie offen, wenn eine davon gewählt ist. Eine gestrichelte Linie „Ende der Menge“ trennt die Menge von den übrigen Arten. Die Ziffern 1 bis 9 wählen die Arten auf den Rängen 1 bis 9. Die Ziffer ist der Rang und bleibt beim Aufklappen gleich. Der Vergleichsregler liegt in eigener Zeile über die volle Breite des Bildes.

Begründung: Bei zwölf Arten in der Menge waren alle sichtbaren Zeilen hervorgehoben, die Grenze der Menge lag außerhalb des Bildschirms, und die Hervorhebung unterschied nichts. Gesammelt bleibt jede Art der Menge erreichbar, und die Grenze ist zu sehen.

Jede Farbe steht auf einer Seite des Laufberichts für genau eine Bedeutung. Vorhersagemengen ohne Vorwissen erscheinen in Rotpurpur mit runden Punkten, mit Vorwissen in Blaugrün mit Rauten, das Soll als beschrifteter grauer Strich. Die Achse eines Intervalls umschließt das Intervall mit je einer Intervallbreite Luft auf runden Werten statt bei null zu beginnen, der Schätzwert ist ein Punkt.

Begründung: Die Oberfläche zeigte Blau und hohle Kreise in zwei benachbarten Diagrammen mit verschiedener Bedeutung und ein Intervall von 45 bis 55 als kaum sichtbaren Strich auf einer Achse bis 100. Die Ränder der Achse stehen als Zahl darunter, so bleibt der Ausschnitt erkennbar. Rotpurpur und Blaugrün liegen bei Grünschwäche nah beieinander, deshalb trennt zusätzlich die Form der Punkte.

Auf den Satz „Mit 90 Prozent Abdeckung liegt die Art in dieser Menge“ folgt ein zweiter Satz. Er sagt, dass die Abdeckung ein Anteil über viele Fotos ist und für ein einzelnes Foto keine Gewissheit bedeutet. Unter der letzten Art der Menge steht immer „Ende der Vorhersagemenge mit … Arten“, darunter mindestens eine Art außerhalb.

Begründung: Allein gelesen wirkte der Satz wie eine Zusage für das einzelne Foto. Der Satz bleibt, die Ergänzung stellt die Bedeutung richtig. Ohne eine Art außerhalb war das Ende der Menge bei großen Mengen nicht zu sehen.

Die Abzeichen einer unsicheren Bestimmung nennen ihren Grund mit denselben Worten wie der Filter der Prüfliste, etwa „unsicher, Menge über der Grenze“ oder „unsicher, geringer Wert“. Der Wert der wahrscheinlichsten Art steht im Kopf nicht fett. Legenden stehen über dem Diagramm. Haben Top-1, Gattung und Familie denselben Anteil, sagt die Kachel, dass keine falsche Art in der richtigen Gattung oder Familie lag. Die GPU-Kennzahl heißt „Worker an der GPU-Warteschlange“ und nennt einen Worker ohne laufende Instanz eigens.

Begründung: Die Oberfläche zeigte für denselben Sachverhalt drei Bezeichnungen, ein fettes „91 %“ neben einer Menge von fünfzehn Arten, Legenden unter dem sichtbaren Bereich, drei gleiche Kacheln ohne Erklärung und eine GPU-Karte „Aus“ neben einem verbundenen GPU-Worker. Der Worker des Entwicklungsbetriebs arbeitet die GPU-Warteschlange auf der CPU ab, das ist gewollt und steht nun so da.

Die Erklärung einer Vorhersagemenge sagt in Alltagssprache, dass die Menge so viele Arten aufnimmt, wie die Fotos der Kalibrierung für das Niveau verlangen. Hat die erste Art einen hohen Wert, sagt sie, dass die Menge trotzdem vorsichtig bleibt, weil das Modell bei den Fotos der Kalibrierung die richtige Art manchmal erst weit hinten hatte. Die Herleitung mit Zahlen steht eingeklappt darunter. Sie nennt die Summe der Werte der Menge, sagt, dass die Grenze für alle Fotos gleich gilt, und dass bei den Fotos der Kalibrierung die Werte bis zur richtigen Art in etwa 10 von 100 Fällen mindestens so viel ergaben. Der Kopf der Fotoansicht nennt die Zahl der Arten der Menge ohne Summe und verweist auf die Erklärung. Der Laufbericht hat außer der Kalibrierung keinen eigenen Hinweiskasten mehr, die Grenze der Prüfart steht als Satz unter ihrem Abzeichen.

Begründung: 91 % neben „unsicher“ und einer Menge mit zwölf Arten wirkt widersprüchlich. Nach APS ist das kein Widerspruch. Die Menge nimmt Arten auf, bis ihre Werte zusammen die Schwelle aus der Kalibrierung erreichen, und diese Schwelle liegt hoch, wenn die richtige Art dort in jedem zehnten Fall weit hinten lag. Die Schwelle selbst ist nicht gespeichert. Die Summe der Menge ist aber eine untere Grenze für sie, deshalb nennt der Text die Summe. Eine Menge, die sich dem einzelnen Wert anpasst, wäre ein anderes Verfahren mit einer anderen Zusage.

Die Prüfliste nennt bei „unsicher, Menge über der Grenze“ die eingestellte Grenze, etwa „Grenze 3“, und die Schnittstelle der Prüfliste liefert die Grenzen mit. Die Einleitung der Prüfliste nennt die eingestellte Grenze statt „viele Arten“. Der Kasten der Gründe in der Begutachtung erklärt nur Hinweise, Schutz und Stichprobe, denn unsichere Gründe nennt schon das Abzeichen. Ein Verlauf über der festen Entscheidungsleiste zeigt, dass die Liste darunter weitergeht. Über den Kacheln des Laufberichts steht, dass sie für das Bild allein ohne Vorwissen gelten, wenn der Lauf beide Varianten enthält.

Begründung: Die rechnende Erklärung war für Fachleute ohne Statistikkenntnisse schwer verständlich. Die Oberfläche zeigte „zusammen über 99,9 %“ im Kopf als scheinbare Gewissheit, einen Fall mit 99 % und vier Arten als „Menge über der Grenze“ ohne sichtbare Grenze, Kacheln ohne Angabe der Variante und bei 1280 px fünf Zeilen Text vor den Kandidaten der Begutachtung. Die Summe ist eine Summe von Modellwerten und keine Wahrscheinlichkeit für das Foto, deshalb steht sie nur noch in der Herleitung. Der Satz zur Abdeckung bleibt am Anfang des Hinweises, der zweite Satz schränkt ihn ein.

Diagrammtafeln zeigen unter dem Titel den ersten Satz ihrer Erklärung, die Lesehilfe steht aufklappbar darunter. Die Prüfliste beginnt mit einem Satz, die Erklärung zu unsicheren Bestimmungen ist aufklappbar. Bei unsicheren Bestimmungen steht der Wert der ersten Art grau. Hinweiskästen im Laufbericht stehen in der Größe der Erklärtexte. Die erwartete Bereitschaft der GPU steht als Dauer, wenn sie weniger als zehn Minuten voraus liegt. Die Karte der Probeflächen beschriftet jeden Punkt mit Kennung und Wert.

Begründung: Die Oberfläche zeigte Erklärtexte, die Filter und Diagramme nach unten schieben, Hinweiskästen, die lauter sind als die Diagramme, eine Bereitschaft „gegen 19:39“ in der Minute des Starts und eine Karte, deren Werte sich nur über nah beieinander liegende Farben ablesen ließen. Ein Verlauf über der Entscheidungsleiste senkte den Kontrast des Textes darüber und ist deshalb entfernt. Ein grauer Wert bleibt lesbar und nimmt der hohen Zahl die Betonung, solange die Menge über der Grenze liegt.

Die Legende des Zuverlässigkeitsdiagramms erklärt hohle Punkte und die Größe der Punkte. Unter einer Minute nennt die erwartete Bereitschaft der GPU keine Sekundenzahl. Der Knopf „Warum N Arten?“ behält im Kopf der Fotoansicht in allen Reitern seinen Platz.

Begründung: Die Oberfläche zeigte unerklärte Punktformen, zwei verschiedene Sekundenzahlen für denselben Start und ein Foto, das beim Wechsel der Reiter springt. Kopf und Betriebsseite rechnen mit verschiedenen Bezugszeiten, eine gröbere Angabe ist deshalb ehrlicher als zwei genaue.

## E-228 Bildbeschreibung durch ein offenes Bild-Sprach-Modell

02.12.2026. Kurze Bildbeschreibungen schreibt Qwen3-VL 2B Instruct (Apache-2.0) im Analyse-Worker auf der GPU-Warteschlange. Das Modell wird nur geladen, wenn es mit `modelle-laden.sh --nur qwen3-vl-2b-instruct` ausgewählt ist, und die Analyse läuft nur auf Wegen, die `image_description` nennen. Das Foto geht auf höchstens 896 Pixel Kantenlänge verkleinert an das Modell. Die Beschreibung ist ein Beleg der Art „Bildbeschreibung durch Modell, ungeprüft“ mit Modell, Revision und Version des Prompts. Die Fotoansicht zeigt sie in der Übersicht als ungeprüft. In der ökologischen Beschreibung darf sie nur Aufbau und Struktur stützen, die Belegprüfung verwirft Arten und Zahlen, die nur aus ihr stammen, und Sätze, die sie nicht als ungeprüft kennzeichnen.

Begründung: Die Gewichte umfassen 4,3 GB, das Modell steht unter Apache-2.0 und beschreibt Fotos auf Englisch und Deutsch. Eine Bildbeschreibung kann Arten verwechseln und Dinge erfinden, deshalb trägt sie nie allein eine Aussage. Gegen den Simulator geprüft, mit dem echten Modell nicht geprüft.

## E-229 Modellvergleich nach Bildbeschreibung und Vorlagen

02.12.2026. Der Vergleich der Modelle für die Artbestimmung auf der CPU wartet auf die Messläufe mit SigLIP 2 und BioCLIP 2.5, die auf der CPU viele Stunden rechnen. Die Bildbeschreibung durch ein Bild-Sprach-Modell, die Vorlagen nach Beispielen und die öffentliche Freigabe mit dem Schutz sensibler Daten werden vorher abgeschlossen. Der Vergleich folgt, sobald die Läufe abgelegt sind.

Begründung: Der Vergleich darf nur Zahlen aus abgelegten Läufen nennen. Warten würde die übrige Entwicklung blockieren, die drei anderen Arbeiten hängen nicht vom Vergleich ab.

Stand am Abend des 02.12.2026: Der Lauf mit SigLIP 2 und die Messung von Speicher und Laufzeit für BioCLIP 2 und SigLIP 2 sind unter `docs/validierung/laeufe/` abgelegt. Der Lauf mit BioCLIP 2.5 rechnet noch. Laut seiner Modellkarte stammen die Trainingsdaten von BioCLIP 2.5 aus einer erweiterten Fassung von TreeOfLife-200M ohne genannten Stichtag. Ob der Prüfsatz `pflanzen-de-2026` für dieses Modell zeitlich getrennt ist, steht deshalb nicht fest und muss im Bericht des Vergleichs stehen.

## E-230 Vorlagen nach Beispielen

02.12.2026. Fachleute markieren Beispiele im Foto, das sie gerade ansehen. Eine Vorlage speichert zwei bis fünf Rahmen mit dem Foto, aus dem sie stammen. Die Schnittstelle nimmt auch Beispiele aus mehreren Fotos des Projekts an, die Oberfläche bietet das Markieren über mehrere Fotos nicht an. Beispiele aus demselben Foto teilen sich im Auftrag eine Eingabe, damit der Worker das Foto nur einmal lädt. Der Objektsatz einer Vorlage heißt `vorlage:` mit der Kennung ohne Bindestriche und passt so in die vorhandenen Spalten mit 40 Zeichen. Die Zählung bleibt unkalibriert und nennt das. Eine Anwendung erfasst höchstens 500 Fotos.

Begründung: Das Markieren im selben Foto ist der häufige Fall und braucht keinen Zustand über Seitenwechsel hinweg. Eine Migration der Spalten für längere Namen hätte jede Zählung berührt. Die Kalibrierung der Erkennung beruht auf Abfragen mit Text und gilt für Bildabfragen nicht.

## E-231 Öffentliche Freigabe mit unkenntlichen Personen und verallgemeinerten Orten

02.12.2026. Eine Erhebung wird über eine Adresse mit zufälligem Zugang von 192 Bit freigegeben. Gespeichert ist nur der Hash, die Adresse erscheint einmal beim Anlegen. Die Leseansicht wird wie alle Antworten der Schnittstelle nicht zwischengespeichert, damit ein Widerruf sofort gilt. Mehrere Freigaben je Erhebung sind möglich und einzeln widerrufbar.

Begründung: Ein Zugang als Teil der Adresse lässt sich ohne Konto weitergeben, wie es für Lesende außerhalb des Projekts gebraucht wird. Wie bei Sitzungen und Schlüsseln genügt der Hash zum Prüfen, ein Datenbankauszug verrät keinen Zugang.

Personen, Gesichter und Kennzeichen erkennt dieselbe offene Objekterkennung wie bei der Zählung, mit einem eigenen Objektsatz `privatsphaere` und einer niedrigen Mindestwahrscheinlichkeit von 0,05. Die Erkennung läuft beim Anlegen der Freigabe für jedes Foto ohne fertige Erkennung. Ausgeliefert wird ein neu geschriebenes WebP aus dem mittleren Vorschaubild, in dem jede Stelle mit 15 Prozent Rand auf etwa acht Zellen vergröbert und verwischt ist. Fehlt die Erkennung oder schlug sie fehl, bleibt das Foto verborgen.

Begründung: Ein eigenes Modell für Gesichter oder Kennzeichen hätte eine weitere Abhängigkeit mit eigener Lizenz gebracht, OWLv2 ist schon im Betrieb und kennt beide Begriffe. Vergröbern vor dem Verwischen verhindert, dass sich ein Gesicht aus einer leichten Unschärfe zurückrechnen lässt. Lieber verwischt die Ansicht einen Grashalm zu viel als eine Person zu wenig, deshalb die niedrige Schwelle und der Rand. Die Erkennung prüft der Analyse-Simulator mit Flächen in festen Markierungsfarben. Mit dem echten Modell ist sie nicht gemessen, `docs/datenschutz.md` nennt diese Grenze.

Die Liste sensibler Taxa wird von Hand oder aus JSON oder CSV mit Quelle und offener Datenlizenz (CC0, CC BY, Datenlizenz Deutschland, ODC-PDDL) übernommen. Namen werden nur unter den Taxa der Instanz gesucht. Die Spalte `taxon.sensitive` folgt der Liste, damit Export und Leseansicht dieselbe Angabe lesen. Kommt ein sensibles Taxon in der Erhebung vor, verallgemeinert die Leseansicht alle Orte und lässt das Gebiet weg, genau wie der Export.

Begründung: Eine Abfrage bei GBIF nach Namen aus einer Liste würde Namen nach außen tragen und das Ergebnis von der Erreichbarkeit des Dienstes abhängig machen. Werden nur die Orte der sensiblen Art verallgemeinert, ließen sich ihre Fundorte aus den genauen Orten der übrigen Fotos derselben Probefläche ablesen. Fotos mit der Lizenz „nur intern“ fehlen im Export und erscheinen in der Leseansicht deshalb ohne Bild.

## E-232 Eigene Inhaltsrichtlinie einer Antwort bleibt erhalten

03.12.2026. Die Kopfzeilen für Sicherheit ersetzen eine Inhaltsrichtlinie nicht mehr, die eine Route selbst setzt. Das betrifft die SVG-Grafiken unter `docs/`, die mit `default-src 'none'` ausgeliefert werden.

Begründung: Eine Grafik braucht weder Skripte noch fremde Inhalte. Die allgemeine Richtlinie der Oberfläche ist für sie zu weit, die strengere der Route ging bisher verloren.

## E-233 Mengengröße und Prüfgrund neben jedem Wert eines Vorschlags

03.12.2026. Das Belegpaket nennt für jedes nur vorgeschlagene Taxon die Größe der Vorhersagemengen und die Gründe, aus denen Bestimmungen zur Prüfung vorgemerkt sind, etwa „Die Vorhersagemenge umfasst 12 Arten. Zur Prüfung vorgemerkt ist 1 dieser Artbestimmungen, weil die Vorhersagemenge mehr Arten enthält als die eingestellte Grenze.“ Version 3 des Prompts verlangt beides im selben Satz wie den Wert. Die Belegprüfung verwirft einen Satz, der einen Prozentwert eines Vorschlags ohne Mengengröße aus dem Beleg nennt (`wert_ohne_menge`), und einen Satz, der eine Prüfung ohne einen der Gründe nennt (`pruefung_ohne_grund`). Belegpakete ohne diese Angaben, etwa die gespeicherten Pakete des Prüfsatzes, prüft die Regel nicht.

Begründung: „99 Prozent, zur Prüfung vorgemerkt“ liest sich wie ein Widerspruch oder wie Gewissheit. Erst die Menge von zwölf Arten erklärt, warum die Bestimmung trotz des hohen Werts unsicher ist. Eine Regel nur im Prompt hält ein kleines Modell nicht verlässlich ein, deshalb prüft die Belegprüfung sie.

## E-234 Intervalle im Zuverlässigkeitsdiagramm

03.12.2026. Jede Klasse des Zuverlässigkeitsdiagramms trägt ein 95-%-Intervall nach Wilson für ihre Trefferquote. Die Kennzahlen eines Laufs speichern es je Klasse, der Bericht zeichnet es als Fehlerbalken in die SVG-Grafik, die Oberfläche als Fehlerbalken für Klassen mit mindestens fünf Bildern und als Spalte der Tabelle für alle. Die Oberfläche rechnet das Intervall aus Zahl der Bilder und Trefferquote selbst, so zeigen auch Läufe aus der Zeit vor dieser Änderung Intervalle.

Begründung: Hinter einem Punkt stehen oft nur wenige Dutzend Bilder. Ohne Intervall sieht eine Abweichung von der Diagonale aus wie ein Befund, auch wenn sie im Rahmen des Zufalls liegt. Wilson bleibt bei 0 oder allen Treffern sinnvoll, anders als die Normalnäherung.

## E-235 CI auf GitHub Actions mit festen Hashes und Dependabot

03.12.2026. Die Prüfung läuft auf GitHub Actions in vier parallelen Aufgaben (`.github/workflows/ci.yml`). Die Datenbank kommt aus demselben Abbild `deploy/db` wie im Betrieb, gebaut im Ablauf, weil ein Dienstcontainer kein Dockerfile bauen kann. Die End-to-End-Tests laufen wie lokal mit `make e2e-container`. Ein neues Ziel `make aktuell` prüft, dass erzeugte Dateien zum Stand passen. Releases baut `release.yml` bei einem Tag mit SBOM und Herkunftsnachweis von BuildKit. Aktualisierungen schlägt Dependabot vor, für uv, npm, Actions und Docker.

Begründung: Das Repository liegt auf GitHub, die Registry ghcr.io braucht dort kein weiteres Konto. Dependabot kennt seit 2025 uv und braucht anders als Renovate keine eigene App. Feste Hashes schützen davor, dass ein verschobener Tag einer Action fremden Code ausführt. Das bisher nicht aktualisierte ER-Diagramm in `docs/architektur.md` fand `make aktuell` beim ersten Lauf, es ist erneuert. Der Ablauf ist mit actionlint und einem Test geprüft, auf GitHub selbst lief er vor der ersten Veröffentlichung nicht.

## E-236 Lernen aus der Begutachtung ohne neues Training

03.12.2026. Die Fehleranalyse liest Fehler aus den Kennzahlen abgeschlossener Läufe (`fehler_alle`, ab dieser Fassung alle Fehler des Prüfteils) und aus den Begutachtungen, deren Vorschlag Fachleute geändert haben. Sie rechnet keine Bildmerkmale neu. Die Beobachtung fasst die gespeicherten Artbestimmungen je Woche zusammen und warnt mit festen Schwellen (Median 10 Prozentpunkte unter dem Bezug, Mengen anderthalbmal so groß, mindestens 20 Fotos je Woche). Den Nachtest legt der Takt des App-Workers an, wenn sich der Fingerabdruck der Modellkonfiguration ändert. Er braucht mindestens fünf begutachtete Bestimmungen der Zufallsstichprobe mit Taxon. Begutachtungen nennen dafür im Prüfsatz den Schlüssel des Taxons bei GBIF, und die Eingabe eines Laufs kann ein Foto der Anwendung sein. Der Anlass eines Laufs steht in der neuen Spalte `validation_run.context`.

Begründung: Ein Nachtest nur als Befehl wird vergessen. Der Takt erkennt jede Änderung, gleich ob sie über die Oberfläche, die Kommandozeile oder ein Update kommt. Die Zufallsstichprobe der Begutachtung ist nicht nach Unsicherheit ausgewählt und taugt deshalb als Prüfteil. Feste Schwellen der Beobachtung sind einfach zu erklären, ein statistischer Test auf Verschiebung bräuchte mehr Daten, als ein Projekt in einer Woche liefert. Eine neue Kalibrierung allein ändert die Kennzahlen eines Nachtests nicht, weil jeder Lauf auf seinem Kalibrierteil neu kalibriert. Das steht in `docs/qualitaet.md`.

## E-237 Überwachung aus der Datenbank, Benachrichtigung mit Zustand

03.12.2026. `/metrics` liefert Kennzahlen im Textformat von Prometheus, die zum Zeitpunkt der Abfrage aus Datenbank und Dateisystem entstehen. Abfragen darf ein API-Schlüssel der Administration mit dem Recht `lesen`. Sechs Regeln laufen im Takt des App-Workers einmal je Minute, ihr Zustand steht in der Tabelle `alert_state`. Jede Störung wird einmal gemeldet, nach 24 Stunden erneut und einmal als behoben, per E-Mail über SMTP mit der Standardbibliothek und per Webhook mit derselben Signatur wie die Webhooks der Schnittstelle. Ob ein Dienst ausgefallen ist, liest die Regel aus den letzten drei Aufträgen, die ihn brauchen. Sicherungen zählen, wenn `feldblick sicherung vermerken` sie im Protokoll vermerkt hat.

Begründung: Zähler im Speicher eines Prozesses wären je Prozess verschieden und gingen beim Neustart verloren, die Datenbank kennt alle Aufträge. Eine aktive Prüfung externer Dienste würde ohne Anlass Anfragen nach außen schicken, die Fehlschläge echter Aufträge zeigen einen Ausfall ohne zusätzliche Anfrage. Ohne gespeicherten Zustand käme jede Minute dieselbe Meldung. Für den SMTP-Versand genügt `smtplib`, eine weitere Abhängigkeit wäre nur für Tests nötig gewesen, dort zeichnet ein kleiner Server im Test selbst auf.

## E-238 Sicherung ohne abgeleitete Dateien

03.12.2026. `deploy/backup.sh` sichert aus dem Volume `daten` alles außer `abgeleitet/`, `exporte/`, `zwischenspeicher/` und `tmp/`. Vorschaubilder und Kachelpyramiden schreibt `deploy/restore.sh` nach dem Zurückspielen mit dem neuen Befehl `feldblick ableitungen erneuern` aus den Originalen neu. Der Befehl liest jedes Original so, wie die Aufnahme es nach der Bereinigung liest, und nutzt dieselben Funktionen wie die Aufnahme. Er schreibt nur für Fotos, deren Vorschaubilder oder Pyramidenbeschreibung fehlen, und endet mit Code 1, wenn ein Original fehlt. Ergebnisdateien unter `ergebnisse/`, Validierung und Kandidatenlisten bleiben in der Sicherung, weil sie aus Aufträgen der Worker stammen und sich nicht ohne neue Analyse erzeugen lassen.

Begründung: Ein Foto belegt mit Ableitungen etwa das Dreifache seiner Größe, die Sicherung schrumpft also auf rund ein Drittel. Die Ableitungen sind vollständig durch Original und Code bestimmt. `app/tests/test_bildaufnahme.py::test_ableitungen_aus_den_originalen_erneuern` und die Probe zeigen, dass sie Byte für Byte gleich entstehen, die Probe vergleicht dazu SHA-256 aller 66 abgeleiteten Dateien vor und nach der Wiederherstellung. Exporte laufen nach 30 Tagen ab und lassen sich neu anstoßen, der Zwischenspeicher füllt sich von selbst.

## E-239 Wiederherstellung ersetzt die Datenbank vollständig

03.12.2026. `deploy/restore.sh` prüft zuerst alle Prüfsummen, spielt das Volume `geheim` vor dem ersten Start der Datenbank zurück, löscht dann die Datenbank mit `dropdb --force`, legt sie mit `createdb` neu an und spielt den Abzug mit `pg_restore --single-transaction --exit-on-error` ein. Danach setzt es das Passwort der Rolle `feldblick` auf den Wert aus dem zurückgespielten Volume `geheim`, psql liest ihn dabei selbst aus der Datei. Das Volume `daten` wird vor dem Zurückspielen geleert.

Begründung: `pg_restore --clean` entfernt nur Objekte, die im Abzug stehen. Nach einem gescheiterten Update blieben Tabellen der neueren Version stehen, und das nächste Update auf diese Version scheiterte an ihnen. Eine leere Datenbank macht das Ergebnis unabhängig vom Zustand davor. Das Setzen des Passworts deckt den Fall ab, dass auf einem neuen Rechner die Datenbank schon mit eigenen Geheimnissen gestartet wurde. Der Wert erscheint dabei weder in Argumenten noch in der Ausgabe.

## E-240 Update mit Bereitschaftsprüfung und Rückfall aus geladenem Code

03.12.2026. `deploy/update.sh REF [VERSION]` verlangt einen Quellstand ohne lokale Änderungen, eine laufende Anwendung und keinen laufenden Auftrag, sichert, schreibt `sicherungen/rueckfall.env`, checkt aus, setzt `FELDBLICK_VERSION` und `FELDBLICK_COMMIT` und startet mit `up -d --build --wait`. Bereit ist die Instanz, wenn alle Dienste innerhalb von `FELDBLICK_WARTEZEIT` (600 s) gesund sind und `feldblick pruefen` keine Lücke meldet, die vor dem Update nicht bestand. Sonst fällt das Skript mit der Sicherung zurück und endet mit Code 1. Die Logik des Rückfalls steht in `deploy/gemeinsam.sh` und ist geladen, bevor git den Quellstand wechselt. `deploy/rollback.sh` nutzt dieselbe Funktion, ohne Schalter ohne Wiederherstellung, mit `--mit-sicherung` mit.

Begründung: Eine fehlschlagende Migration lässt die Anwendung nicht gesund werden, das erkennt `--wait` ohne eigenen Mechanismus. `feldblick pruefen` endet auf manchen Instanzen schon vorher mit Code 1, etwa ohne Analyse-Worker. Nur eine neue Lücke darf deshalb einen Rückfall auslösen. Würde der Rückfall nach dem Checkout aus der neuen Fassung der Skripte laufen, entschiede der Code der gescheiterten Version über den Rückfall. Der automatische Rückfall spielt die Sicherung zurück, weil eine teilweise gelaufene Migration oder ein kurzer Betrieb der neuen Version Daten hinterlassen kann, die die vorige Version nicht kennt. Der Rückfall von Hand bleibt ohne Sicherung, damit nach einem gelungenen Update erfasste Daten erhalten bleiben.

## E-241 Probe mit eigenen Testfotos über die Schnittstelle

03.12.2026. `deploy/probe.sh` lädt neun selbst erzeugte Testfotos, eines davon 4400 px breit für die Kachelpyramide, über `POST /api/v1/projects/{id}/photos` hoch, statt die Demo mit `feldblick demo einrichten` einzurichten. Die Instanz läuft mit `OFFLINE_MODE=true`, Konto und Kandidatenliste entstehen über die Befehlszeile, die Auswertung übernimmt der Analyse-Simulator vom Rechner aus. Die Probe nutzt das Compose-Projekt `feldblick-probe`, prüft vor jedem Bau den freien Platz und entfernt die Abbilder von B und C direkt nach ihrem Schritt.

Begründung: Die Demo lädt rund 30 Fotos aus dem Netz und braucht dafür im Container das Vertrauen in die Zertifizierungsstelle des Netzes. Die Probe soll dagegen in jeder Umgebung mit Docker laufen, auch in der CI, und nur der Bau braucht Netz. Der Weg über die Schnittstelle prüft zusätzlich Anmeldung, CSRF-Schutz und Upload. Ein eigener Projektname und ein eigener Port verhindern, dass die Probe eine Instanz auf demselben Rechner berührt.

## E-242 Unkomprimierte Sicherung und Kopie außer Haus mit restic

03.12.2026. `daten.tar` und `geheim.tar` sind nicht komprimiert, der Datenbankabzug nutzt das komprimierte eigene Format von PostgreSQL. Sicherungen liegen unter `sicherungen/`, wie `.gitignore` es schon vorsah. Für die Kopie außer Haus beschreibt das Betriebshandbuch restic (BSD-2-Clause) mit verschlüsseltem Repository, `--group-by host,tags` für die Aufbewahrungsregel und `restic check --read-data-subset`. restic ist beschrieben, aber nicht mit Feldblick erprobt.

Begründung: Fotos sind schon komprimiert, gzip kostet nur Rechenzeit. Vor allem zerstört gzip die Erkennung gleicher Teile, restic müsste dann jede tägliche Sicherung ganz übertragen. restic verschlüsselt auf dem Rechner, bevor Daten ihn verlassen, das ist für `geheim.tar` und die Konten in der Datenbank nötig, und es ist ein einzelnes Programm ohne Dienst.

## E-243 Abbild der Anwendung mit stabilen Schichten

03.12.2026. Im Dockerfile der Anwendung stehen `ARG VERSION`, `ARG COMMIT` und das `LABEL` am Ende, der Code der Anwendung wird als letzte Schicht kopiert, und der Bau entfernt `uv_cache.json` mit seiner Zeile in `RECORD` aus `.venv`.

Begründung: Vorher hing jede Schicht der letzten Stufe von der Version ab, und uv schrieb bei jedem Bau einen Zeitstempel in `.venv`. Jede Version brachte so rund 590 MB eigene Schichten mit, obwohl sich nur der Code änderte. Für Update und Rückfall bleiben die Abbilder zweier Versionen nebeneinander stehen, auf einem knappen Datenträger zählt das. Die Datei `uv_cache.json` dient nur uv zum Erkennen geänderter Quellen und wird im Abbild nicht gebraucht.

## E-244 Bilder der Handbücher aus eigenem Test mit Hinweisband der Demonstration

03.12.2026. Die zwölf Bilder der Handbücher entstehen im Test „Bilder der Handbücher“ in `web/bildschirmfotos/aufnahmen.spec.ts` und liegen in `docs/bilder/handbuch/`. Der Test setzt für die Dauer der Aufnahme das Hinweisband der Instanz über `PATCH /api/v1/admin/settings` auf den Text der Demonstration aus `app/src/feldblick/demo.py` und stellt danach das vorige Band wieder her. Vor jedem Bild prüft er, dass das Band sichtbar ist und dass weder das Passwort des Kontos noch ein Wert mit den Präfixen `fbk_` oder `fbw_` im Text der Seite oder in einem Eingabefeld steht. Die Bilder haben 1440 × 900 Pixel in einfacher Pixeldichte (`scale: "css"`) und bleiben verlustfreie PNG.

Begründung: Die vorhandenen Bilder in `docs/bilder/` tragen das Band des Entwicklungsbetriebs, nicht den Demohinweis. Ein Band als Einstellung der Instanz lässt sich ohne Änderung der Anwendung setzen, und der Lauf bleibt mit einem Befehl wiederholbar. Die Prüfung im Test macht die Bedingungen an die Bilder bei jeder neuen Aufnahme nachprüfbar, statt sich auf eine Sichtprüfung zu verlassen. Einfache Pixeldichte halbiert die Kantenlänge gegenüber den früheren Bildschirmfotos und hält die zwölf Dateien bei zusammen rund 8 MB. Eine verlustbehaftete Verkleinerung auf 256 Farben brächte etwa den Faktor drei, bräuchte aber einen zusätzlichen Schritt nach der Aufnahme.

## E-245 Datumsfelder der Bildschirmfotos in deutscher Schreibweise

03.12.2026. `web/playwright.screenshots.config.ts` startet den Browser mit `LANG=de_DE.UTF-8` in der Umgebung des Prozesses.

Begründung: Chromium formatiert Datumsfelder unter Linux nach der Sprache des Prozesses und nicht nach der Einstellung `locale` von Playwright. Ohne diese Angabe zeigte der Assistent „Neue Erhebung“ im Handbuch Daten in amerikanischer Schreibweise. Die übrigen Bildschirmfotos enthalten keine Datumsfelder und ändern sich dadurch nicht.

## E-246 Handbücher beschreiben Rahmen und Bodenauflösung über die Schnittstelle

03.12.2026. Das Anwenderhandbuch nennt für den Rahmen bekannter Größe (`PUT /api/v1/photos/{id}/scale`) und die Bodenauflösung von Luftbildern ohne Georeferenz (`PUT /api/v1/photos/{id}/ground-resolution`) die Schnittstelle und sagt, dass die Oberfläche dafür noch kein Werkzeug bietet. Ein Werkzeug in der Oberfläche entsteht mit dieser Überarbeitung der Handbücher nicht.

Begründung: Die Handbücher beschreiben nur, was die Anwendung kann. Beide Angaben gibt es bisher nur über die Schnittstelle. Ein Werkzeug zum Setzen der vier Ecken im Bildbetrachter wäre eine eigene Oberflächenarbeit mit Tests und gehört nicht in eine Überarbeitung der Dokumentation.

## E-247 Vier-Augen-Prüfung im Handbuch ohne Bild der Zweitprüfung

03.12.2026. Das Begutachtungshandbuch zeigt für Stichprobe und Vier-Augen-Prüfung den Abschnitt „Schwellen der Begutachtung“ und beschreibt den Ablauf der Zweitprüfung mit den Beschriftungen der Oberfläche, ohne eigenes Bild.

Begründung: Ein Bild der offenen Zweitprüfung verlangt eine wirksame Entscheidung mit eingeschalteter Vier-Augen-Prüfung und ein zweites Konto im Projekt. Das veränderte den Stand der Prüfliste dauerhaft und damit auch die Bildschirmfotos bei jedem weiteren Lauf gegen dieselbe Instanz. Die Zahl der Bilder bleibt so bei zwölf.

## E-248 Prüfung der Verweise in der Dokumentation

03.12.2026. `app/tests/test_lieferung.py` prüft zwei Dinge. Jeder lokale Verweis und jedes lokale Bild in `docs/**/*.md` zeigt auf eine vorhandene Datei (`test_verweise_der_dokumentation_zeigen_auf_vorhandene_dateien`). Jedes Bild der Handbücher liegt in `docs/bilder/handbuch/`, hat einen Alternativtext, ist ein PNG unter 2 MB, und jedes Bild des Ordners kommt in einem Handbuch vor (`test_handbuecher_nutzen_vorhandene_bilder_ihres_ordners`).

Begründung: Eine Prüfung interner Verweise gab es noch nicht. Alle 49 lokalen Verweise der Dokumentation lösten sich bereits auf, die allgemeine Prüfung kostet deshalb nichts und schützt auch die übrigen Dokumente. Die Prüfung auf ungenutzte Bilder hält den Ordner der Handbücher klein.

## E-249 Abgrenzung und Größe der weiteren Artengruppen

03.12.2026. Neben den Gefäßpflanzen gibt es Kandidatenlisten für Bestäuber, Großpilze und Moose. Sie entstehen mit demselben Verfahren wie die Liste der Gefäßpflanzen (Beobachtungen in Deutschland seit 2000, Facette speciesKey, Klassifikation und Volksnamen aus GBIF, Zusammenführung gleichnamiger Arten nach E-219) und unterscheiden sich nur in den Wurzeltaxa der Abfrage. Bestäuber sind die Wildbienen als die sechs europäischen Familien der Anthophila (Andrenidae, Apidae, Colletidae, Halictidae, Megachilidae, Melittidae) samt Honigbiene, die Schwebfliegen (Syrphidae) und die Tagfalter als die sechs Familien der Papilionoidea einschließlich der Dickkopffalter (Hesperiidae, Papilionidae, Pieridae, Lycaenidae, Riodinidae, Nymphalidae), zusammen 798 Arten. Großpilze sind die Klassen Agaricomycetes, Dacrymycetes, Tremellomycetes und Pezizomycetes ohne Flechten, 1.495 Arten. Moose sind Bryophyta, Marchantiophyta und Anthocerotophyta, 499 Arten. Angestrebt waren rund 800, 1.500 und 500 Arten. Abgerufen am 03.12.2026 über api.gbif.org, die Listen liegen mit Manifest in `daten/kandidaten/`.

Begründung: Eine Liste je Gruppe hält die Kandidaten fachlich zusammen und lässt die Bestimmung unverändert. Die Familien der Anthophila und Papilionoidea sind die übliche Abgrenzung von Wildbienen und Tagfaltern, der Namensabgleich von GBIF kennt die Superfamilie Papilionoidea nicht, deshalb stehen ihre Familien in der Abfrage. Die Honigbiene steht an vierter Stelle der Beobachtungen und würde ohne eigenen Eintrag einer Wildbiene zugeschlagen. Großpilze im Sinne der Kartierung sind die Fruchtkörper bildenden Ständer- und Schlauchpilze, Flechten haben eigene Merkmale und eigene Kartierungen. Nach der Facette am 03.12.2026 decken die Listen 99,98 Prozent der Beobachtungen der Bestäuber, 99,1 Prozent der Großpilze und 99,1 Prozent der Moose ab. Die übrigen Arten haben jeweils höchstens neun Beobachtungen und würden vor allem die Verwechslungsgefahr erhöhen.

## E-250 Wahl der Kandidatenliste nach Markierung, Projekt und Motiv der Bildzuordnung

03.12.2026. Jede Artbestimmung erhält ihre Liste nach den Regeln `species_lists` in `config/analysewege.yaml`. Es gilt die erste zutreffende Regel: die Gruppe der Markierung, aus der ein Ausschnitt stammt (Insekt auf Blüte ergibt Bestäuber, Blüte ergibt Gefäßpflanzen), dann die Liste, die ein Projekt festlegt, dann bei Nahaufnahmen das Motiv der Bildzuordnung (Pflanze, Bestäuber, Pilz, Moos) ab 60 Prozent Wahrscheinlichkeit, sonst die Gefäßpflanzen. Das Motiv berechnet der Auftrag der Bildzuordnung mit SigLIP 2 aus Beschreibungen in Deutsch und Englisch zusätzlich zur Aufnahmeart. Es gilt nur für das ganze Foto, nicht für frei gezogene Ausschnitte und nicht für Ausschnitte je Cluster. Ist die gewählte Liste nicht geladen, gilt die Standardliste und der Auftrag nennt den Grund. Die Liste eines Projekts steht in der vorhandenen Spalte `project.candidate_list_id`, eine Migration ist nicht nötig. Die Liste steht nicht mehr in den Parametern der Analyse `species`, `candidate_list` ist dort reserviert.

Begründung: Die Aufnahmeart allein trennt die Nahaufnahme eines Pilzes nicht von der einer Blüte. Ein zweiter Satz Beschreibungen im selben Modell kostet je Foto nur eine weitere Textabfrage, die Bildmerkmale entstehen ohnehin. Die Markierung ist die genaueste Angabe und geht deshalb auch der Liste des Projekts vor, ein Insekt in einer Erhebung von Moosen bleibt ein Insekt. Ein Projekt, das nur eine Gruppe erhebt, soll nicht von einem unsicheren Motiv abhängen und geht deshalb dem Motiv vor. Draufsichten und Schrägaufnahmen zeigen Vegetation, dort bleibt es bei den Gefäßpflanzen. Eine einzige Stelle für die Liste vermeidet, dass Parameter der Analyse und Regeln einander widersprechen.

## E-251 Kalibrierung und Vorwissen je Artengruppe

03.12.2026. Eine Kalibrierung gilt nur für die Artengruppe der Kandidatenliste, mit der ihr Validierungslauf rechnete. Die Übernahme schreibt die Gruppe als `artengruppe` in die Angaben zum Prüfsatz, ältere Fassungen gelten als Kalibrierung der Gefäßpflanzen. Bestimmungen gegen eine Liste einer anderen Gruppe rechnen mit der Temperatur 1, tragen den Hinweis `nicht_kalibriert` und bilden die Menge ohne Zusage. Das Vorwissen fragt Umkreis und Bundesland mit den Wurzeltaxa der Liste ab statt immer mit den Tracheophyta und nutzt das Gewicht der Kalibrierung nur, wenn sie für die Gruppe gilt. Die Oberfläche nennt die Liste und weist bei Gruppen ohne Prüfsatz darauf hin, dass sie nicht gemessen sind.

Begründung: Temperatur und Konformitätswerte aus Fotos von Gefäßpflanzen sagen nichts über Insekten oder Pilze. Mit ihnen stünde unter einer Bestäuberbestimmung der Satz mit 90 Prozent Abdeckung, ohne dass das je gemessen wurde. Zählungen der Tracheophyta im Umkreis hätten jedem Insekt den Hinweis „kein Nachweis im Umkreis von 50 km“ gegeben.

## E-252 Markierung als Ausschnitt bestimmen

03.12.2026. `POST /api/v1/photos/{photo_id}/species` nimmt statt eines Rahmens die Kennung einer Markierung. Der Ausschnitt ist ihr Rahmen mit 10 Prozent Rand je Seite, mindestens 32 Pixel breit und hoch und auf das Foto beschnitten. Verworfene Markierungen und Markierungen anderer Fotos werden abgewiesen. Die Fotoansicht zeigt in der Tabelle der Markierungen neben dem Objekt einen Knopf „Art bestimmen“ für jede Gruppe, deren Liste nicht die Standardliste ist, also für Insekten auf Blüten, und wechselt danach in den Reiter Arten wie beim frei gezogenen Ausschnitt. Über die Schnittstelle lässt sich jede Markierung bestimmen, Blüten erhalten dabei die Gefäßpflanzen. `GET /api/v1/candidate-lists` nennt die geladenen Listen mit den Gruppen, die sie wählen.

Begründung: Die Rahmen der Objekterkennung liegen eng am Insekt, etwas Umgebung hilft dem Modell und dem Blick der Fachleute. 32 Pixel sind die kleinste Größe, die die Schnittstelle für Ausschnitte annimmt. Der Knopf an der Markierung nutzt den vorhandenen Weg der Ausschnitte, Ergebnis, Ebene und Auswahl im Reiter Arten bleiben dieselben. Er steht als Symbol beim Objekt statt in einer eigenen Spalte, weil die Tabelle im Seitenfeld der Fotoansicht keinen Platz für eine weitere Spalte hat. Blüten erhalten ihn nicht, weil eine Zählung oft Dutzende Blüten zeigt und der Knopf in jeder Zeile die Tabelle unruhig machen würde. Für sie bleibt der frei gezogene Ausschnitt mit derselben Liste.

## E-253 Eigene Verarbeitung von Berichten

03.12.2026. Textgewinnung, Abschnitte, Einbettungen und hybride Suche für Berichte sind in `feldblick.reports` eigenständig umgesetzt. Der vorhandene Client für OpenAI-kompatible Endpunkte (`feldblick.llm.client.embed`), die Belegprüfung und der Sprachmodell-Simulator wurden ergänzt statt ersetzt.

Begründung: Eine eigene, kleine Umsetzung kommt ohne weitere Abhängigkeit aus und lässt sich später gegen eine Bibliothek tauschen. Bisherige Einträge (E-087) halten fest, dass auch der Client eigenständig entstand.

## E-254 Textgewinnung mit pypdf in einem begrenzten Kindprozess

03.12.2026. Der Text je Seite kommt aus pypdf 7.2.0 (BSD-3-Clause, reines Python ohne Pflichtabhängigkeiten). Der App-Worker startet dafür `python -m feldblick.reports.extract` als Kindprozess ohne seine Umgebungsvariablen, mit 1,5 GB Adressraum, 240 Sekunden Rechenzeit und 300 Sekunden Dauer. Grenzen für Upload (50 MB und höchstens `UPLOAD_MAX_BYTES`), Seiten (1000) und Text (20 000 Zeichen je Seite, vier Millionen insgesamt) sind Konstanten im Code und keine neuen Umgebungsvariablen. Die Anfrage prüft nur Größe und die ersten Bytes `%PDF-`, alles Weitere läuft im Auftrag `report_index`. Verschlüsselte PDF-Dateien werden abgewiesen. Die Datei wird nur als Anhang ausgeliefert, nie zur Anzeige im Browser.

Begründung: Parser für PDF sind eine häufige Angriffsfläche, und präparierte Dateien können Speicher und Rechenzeit sprengen. Ein Kindprozess mit Grenzen schützt den Worker und sieht keine Geheimnisse wie die Datenbankadresse. pypdf liest nur Inhalte und führt JavaScript, Aktionen und eingebettete Dateien nicht aus. Alternativen wie pdfminer.six (MIT) oder pdfplumber bringen mehr Abhängigkeiten, PyMuPDF steht unter AGPL. Eine Texterkennung für Scans würde ein Modell brauchen und ist nicht Teil dieses Schritts.

## E-255 Einbettungen ohne feste Länge und ohne Vektorindex

03.12.2026. Die Spalte `report_section.embedding` ist `vector` von pgvector ohne Länge. Jeder Bericht speichert das Modell seiner Einbettungen. Die Suche vergleicht nur Abschnitte desselben Modells und derselben Länge (`vector_dims`) und rechnet den Kosinusabstand ohne Index über alle Abschnitte des Projekts. Ohne `LLM_EMBEDDING_MODEL` entstehen Abschnitte ohne Einbettung, und die Suche nutzt nur den Volltext.

Begründung: Das Modell ist einstellbar, seine Länge ist erst zur Laufzeit bekannt. Ein HNSW- oder IVFFlat-Index verlangt eine feste Länge. Ein Projekt hat wenige Berichte mit einigen hundert bis tausend Abschnitten, dafür reicht eine exakte Suche. Wächst die Zahl stark, ist ein Index mit fester Länge je Modell der nächste Schritt.

## E-256 Hybride Suche mit Reciprocal Rank Fusion

03.12.2026. Volltext und Vektorähnlichkeit liefern je bis zu 50 Abschnitte. Der Volltext nutzt `to_tsvector('simple', content)` als berechnete Spalte mit GIN-Index und `websearch_to_tsquery('simple', …)` mit `ts_rank_cd`. Beide Listen verknüpft Reciprocal Rank Fusion mit K = 60. Jeder Treffer nennt beide Ränge und den Wert, Zitate in Beschreibungen speichern sie im Beleg.

Begründung: RRF braucht keine Gewichte und keine Normierung zweier unvergleichbarer Werte, und jeder Rang lässt sich nachrechnen. K = 60 ist der Wert der ursprünglichen Arbeit (Cormack, Clarke und Büttcher 2009). Die Konfiguration `simple` stemmt nicht. Eine deutsche Konfiguration würde lateinische Namen verstümmeln, und die Anfragen der Beschreibung sind wissenschaftliche Namen.

## E-257 Zitate nur mit wörtlichem Namen und nur als Aussage des Berichts

03.12.2026. Ein Abschnitt passt zu einem bestätigten Taxon nur, wenn er dessen wissenschaftlichen Namen wörtlich enthält. Zitiert wird der Satz mit dem Namen, höchstens 240 Zeichen, höchstens vier Zitate je Beschreibung, nur für bestätigte Taxa. Der Eintrag beginnt mit „Laut dem Bericht „Titel“, Seite …“ und trägt den Titel als Quelle. Die Belegprüfung verlangt in jedem Satz, der sich auf einen Bericht stützt, „laut“ oder „according to“ und ein Wort des Titels (`bericht_ohne_quelle`). Alle übrigen Regeln gelten unverändert. Zitate zählen nicht zu den tragenden Einträgen. Prompt Version 4 nennt die Regel.

Begründung: Vektorähnlichkeit allein findet auch Abschnitte über verwandte Arten, ein Beleg muss aber über das Taxon sprechen. Die Messung mit echtem Modell (`docs/sprachmodell.md`) zeigte, dass aus „laut BfN“ leicht „wie vom BfN bestätigt“ wird. Ohne Prüfung der Form würde aus einer Aussage des Berichts eine Feststellung der Anwendung. Weil Zitate nicht tragen, entsteht keine Beschreibung nur aus Berichten.

## E-258 Abschnitte enden an der Seite

03.12.2026. Ein Abschnitt fasst Sätze einer Seite zu rund 700 und höchstens 1400 Zeichen zusammen und endet spätestens am Seitenende. Trennstriche am Zeilenende vor einem Kleinbuchstaben werden entfernt. Kurze Zeilen ohne Satzzeichen nach einem abgeschlossenen Satz gelten als Überschrift und bleiben eine eigene Zeile.

Begründung: So nennt jedes Zitat genau eine Seite, und die Seitenangabe stimmt immer. Ein Absatz über einen Seitenwechsel wird geteilt, das ist für die Suche unschädlich. Ohne Erkennung der Überschriften verschmolz im Test eine Überschrift mit dem ersten Satz und stand im Zitat.

## E-259 Einbettungen des Simulators als Wortbeutel

03.12.2026. Der Sprachmodell-Simulator bildet Einbettungen als Wortbeutel mit 256 Stellen über SHA-256 der ersten sechs Buchstaben jedes Worts, mit Vorzeichen, normiert auf Länge 1. Bisher lieferte er zufällige Vektoren mit 64 Stellen aus der Prüfsumme des ganzen Texts.

Begründung: Mit zufälligen Vektoren hätte die Vektorsuche im Test nichts Prüfbares geliefert. Wortbeutel sind deterministisch und machen Abschnitte mit gemeinsamen Wörtern ähnlich. Sie sagen nichts darüber, wie gut ein echtes Modell sucht, das steht in `docs/sprachmodell.md` als nicht geprüft.

## E-260 Zustandsmatrix der Barrierefreiheit in vier Darstellungen

03.12.2026. `web/e2e/barrierefreiheit.spec.ts` prüft jeden Zustand der Matrix mit axe-core in vier Darstellungen, am Arbeitsplatz mit 1440 mal 900 Pixeln, bei 320 mal 256 CSS-Pixeln für den Umbruch, bei 640 mal 400 CSS-Pixeln für 200 Prozent Zoom und in erzwungenen Farben. In den beiden schmalen Darstellungen darf die Seite nicht seitlich rollen, und die Prüfung läuft am Ende der Seite, weil dort der Abstand des Inhalts die feste Navigation am unteren Rand freihält. Die Befunde eines Zustands werden gesammelt und zusammen gemeldet. Die Testdaten legt ein `beforeAll` über die Schnittstelle an und findet sie nach einem Neustart des Workers wieder.

Begründung: Der Zoom des Browsers verkleinert das Fenster in CSS-Pixeln, eine Nachbildung über die Größe des Fensters entspricht deshalb dem echten Zoom von Chromium. 320 mal 256 Pixel nennt WCAG 1.4.10 selbst. Gesammelte Befunde zeigen bei einer Änderung alle betroffenen Darstellungen auf einmal statt nur die erste. Am Seitenanfang hing die Prüfung der Zielgrößen davon ab, welches Feld zufällig unter der festen Navigation lag. `web/e2e/begutachtung.spec.ts` prüft die schmale Arbeitsansicht aus demselben Grund am Ende der Seite.

## E-261 In erzwungenen Farben ohne die Regel color-contrast

03.12.2026. In der Darstellung mit erzwungenen Farben läuft axe-core ohne die Regel `color-contrast`. Stattdessen prüft die Matrix dort, dass sich gewählte Elemente von nicht gewählten Geschwistern in einer Eigenschaft unterscheiden, die das System stehen lässt, und der Tastaturdurchgang verlangt einen Umriss als Fokusmarkierung. In den drei anderen Darstellungen läuft `color-contrast` vollständig.

Begründung: Chromium meldet in erzwungenen Farben über `-webkit-text-fill-color` weiter die Farbe der Gestaltung, zeichnet den Text aber in der Systemfarbe. axe-core liest diesen Wert und meldete auf der Anmeldung hellgrauen Text auf Weiß, der im Bildschirmfoto schwarz auf Weiß steht. Die Farben in diesem Modus wählt die Person über das System, ihr Kontrast ist keine Eigenschaft der Gestaltung. Die eigenen Prüfungen decken ab, was erzwungene Farben an der Oberfläche tatsächlich brechen können.

## E-262 Systemfarben für Fokus und gewählte Zustände

03.12.2026. In `@media (forced-colors: active)` erhält jedes Element mit `:focus-visible` außer Zielen mit `tabindex="-1"` einen Umriss in `CanvasText`. Elemente mit `aria-pressed="true"`, `aria-selected="true"` oder `aria-current` nehmen `Highlight` und `HighlightText` an. Beide Regeln stehen in `web/src/styles/base.css` mit `!important`.

Begründung: Erzwungene Farben entfernen Schatten und ersetzen Hintergründe. Fokusringe aus `box-shadow` und gewählte Zustände, die nur Hintergrund und Schriftfarbe tragen, waren dann unsichtbar. Eine Regel an einer Stelle deckt alle Bausteine ab, auch künftige. `!important` ist nötig, weil die Regeln der Bausteine spezifischer sind, und gilt nur in diesem Modus.

## E-263 Kontrastregel für Datenfarben

03.12.2026. Datenfarben, die als Linie oder Punkt in Diagrammen stehen, müssen 3 zu 1 gegen die Tafel erreichen. Der Test liest diese Farben aus `qualitaet/diagramme.ts`, `Vergleich.tsx` und `Beobachtung.tsx`. Die hellen Okabe-Ito-Farben daten-2, daten-5 und daten-7 liegen darunter und stehen nur flächig, als Kartensymbol mit eigener Form oder als Markierung auf dem Foto, jeweils mit Legende und gleichwertiger Tabelle oder Liste. Der Test hält diese Liste fest. viridis muss von Stufe zu Stufe heller werden.

Begründung: Die Gestaltung setzt auf Okabe-Ito, eine Palette, die bei Farbfehlsichtigkeit unterscheidbar bleibt. Sie enthält bewusst helle Töne. WCAG 1.4.11 verlangt 3 zu 1 nur für grafische Elemente, die zum Verständnis nötig sind. Wo Tabelle, Liste und Legende dieselbe Aussage tragen, ist die Farbe nicht allein nötig. Für Linien und Punkte gibt es diese Entlastung im Diagramm selbst nicht, dort gilt die Grenze deshalb ohne Ausnahme.

## E-264 Eigene Statusmeldung für den Stand der Analysen

03.12.2026. Die Fotoansicht hat eine unsichtbare Statusmeldung (`role="status"`), die jeden Wechsel der Phase eines Auftrags zum Foto ansagt und am Ende meldet, dass alle Analysen abgeschlossen sind. Aufträge, die beim Öffnen schon bekannt sind, werden nicht angesagt. Die sichtbare Zeile mit der Zahl offener Analysen ist keine Live-Region mehr.

Begründung: Die Zahl allein sagte nicht, welche Analyse gerade wartet, läuft oder fertig ist, und das Ende fiel als leere Zeile stumm aus. Zustände im Reiter sind zwar als Status ausgezeichnet, werden aber neu eingefügt und erscheinen nur im gewählten Reiter, Vorleseprogramme sagen solche Meldungen erfahrungsgemäß nicht verlässlich an. Eine Meldung an fester Stelle mit ganzen Sätzen ist verlässlicher. Zwei Live-Regionen mit derselben Aussage würden doppelt ansagen.

## E-265 Abstand beim Rollen für feste Leisten

03.12.2026. Das Dokument hält beim Rollen oben den Abstand von Band und Kopf ein (`scroll-padding-top`), in der Fotoansicht ab 1100 Pixeln zusätzlich die Höhe der Reiterleiste. Unter 720 Pixeln gilt unten der Abstand der Navigation.

Begründung: Der Tastaturdurchgang fand Schaltflächen, die nach Umschalt und Tab unter der festen Reiterleiste lagen (WCAG 2.4.11). Der Browser rollt ein Ziel mit Fokus nur knapp ins Fenster und kennt feste Leisten nicht. Der Abstand beim Rollen behebt das für alle Ziele, ohne Code in den Bausteinen.

## E-266 Service Worker nur für den Feldmodus

03.12.2026. Ein einziger Service Worker `web/public/feld-sw.js` wird nur von den Seiten des Feldmodus registriert, mit dem Geltungsbereich `/feld/`. Er beantwortet zwei Arten von Anfragen. Navigationen unter `/feld/` gehen zuerst ins Netz, die Antwort ersetzt die gespeicherte Startseite. Nur ohne Antwort oder nach fünf Sekunden ohne Antwort kommt die gespeicherte Startseite. GET-Anfragen an `/assets/` kommen aus dem Speicher, sonst aus dem Netz und werden dann gespeichert. Die Seite meldet dem Service Worker nach der Registrierung die schon geladenen Dateien unter `/assets/`, damit er sie vorhält. Ändert sich die Startseite, leert er den Speicher der Dateien. Alles andere, vor allem jede Anfrage an `/api/`, reicht er nicht an einen Zwischenspeicher weiter. Die Namen der Speicher tragen eine Version, ältere löscht die Aktivierung. Kein Background Sync, keine Push-Nachrichten, kein Vorabladen nach einer Liste aus dem Bau. Manifest und Service Worker liefert der Server mit `Cache-Control: no-cache`. Die Inhaltsrichtlinie bleibt unverändert, sie erlaubte schon `manifest-src 'self'`, `worker-src 'self' blob:` und in der Permissions-Policy Kamera und Ortung nur für die eigene Herkunft. Ein Test prüft, dass Manifest, Service Worker, Dateien und Seiten genau diese Richtlinie tragen.

Begründung: Ohne Service Worker öffnet der Feldmodus nach dem Schließen ohne Verbindung nicht, die Warteschlange im Gerät hilft dann nur, solange der Tab offen bleibt. Der enge Geltungsbereich hält alle übrigen Seiten und ihre End-to-End-Tests frei von jedem Zwischenspeicher. Dateien unter `/assets/` tragen eine Prüfsumme im Namen und können nicht veralten, die Startseite kommt mit Verbindung immer frisch. So kann keine veraltete Fassung der Oberfläche stehen bleiben, auch nicht, wenn ein Dokument des Feldmodus per Verweis zu anderen Seiten wechselt und dabei vom Service Worker kontrolliert bleibt. Antworten der Schnittstelle enthalten Forschungsdaten und tragen `no-store`, sie gehören in keinen Zwischenspeicher des Service Workers. Die Angaben, die der Feldmodus ohne Verbindung braucht, legt die Seite selbst gezielt in IndexedDB ab. Eine Liste der Dateien aus dem Bau hätte ein Plugin oder einen eigenen Bauschritt verlangt, die Meldung der geladenen Dateien kommt ohne aus.

## E-267 Ort des Geräts als Feld des Uploads mit Vorrang für EXIF

03.12.2026. `POST /api/v1/projects/{project_id}/photos` nimmt die optionalen Formularfelder `lat`, `lon` und `location_accuracy_m`. Der Ort gilt für jede Datei der Anfrage, die keinen eigenen Ort aus EXIF oder GeoTIFF mitbringt, mit der Herkunft `DEVICE` und der angegebenen Genauigkeit. Die Zuordnung zur Probefläche läuft danach wie für jeden Ort mit dem Puffer aus der Genauigkeit. `lat` und `lon` gelten nur zusammen, die Genauigkeit nur mit ihnen, sonst antwortet der Server mit 422.

Begründung: Mit einem zweiten Aufruf `PATCH /api/v1/photos/{id}` bestünde eine Aufnahme aus zwei Anfragen. Bricht die Verbindung dazwischen ab, entstünde ein Foto ohne Ort, und die Warteschlange müsste zwei Schritte mit eigenen Idempotenzschlüsseln führen. Als Teil des Uploads ist eine Aufnahme eine einzige idempotente Anfrage. Ein Ort aus EXIF entstand mit der Aufnahme selbst, die Ortung des Browsers dagegen beim Speichern in die Warteschlange. Bei einer Datei aus der Galerie kann das an einem anderen Ort sein, deshalb hat EXIF Vorrang. Browser entfernen den Ort beim Aufnehmen über eine Webseite häufig aus der Datei, dann greift der Ort des Geräts.

## E-268 Kamera über die Dateiauswahl mit capture

03.12.2026. Der Feldmodus öffnet die Kamera über `<input type="file" accept="image/jpeg,image/png,image/webp" capture="environment">` und nicht über `getUserMedia` mit eigener Vorschau.

Begründung: Die Kamera-App des Geräts liefert die volle Auflösung, Fokus, Belichtung und HDR des Geräts und eine JPEG-Datei mit EXIF, wie sie die Bildaufnahme und die Analysen erwarten. Eine eigene Vorschau mit `getUserMedia` liefert nur Einzelbilder des Videostroms in geringerer Auflösung ohne EXIF, braucht eine eigene Bedienung für Fokus und Blitz und eine dauerhafte Freigabe der Kamera. Auf Geräten ohne Kamera erscheint mit derselben Schaltfläche die Dateiauswahl.

## E-269 Warteschlange in IndexedDB im Seitenkontext

03.12.2026. Jede Aufnahme kommt mit Datei in IndexedDB (`feldblick-feld`, Ablage `auftraege`). Ihre Kennung aus `crypto.randomUUID()` ist zugleich der Idempotenzschlüssel ihres Uploads. Die geöffnete Seite lädt die Aufnahmen einzeln hoch, wenn das Gerät online ist und der Server die Sitzung des Kontos bestätigt, mit dem die Aufnahme entstand. Nach einem Fehlversuch ohne Antwort, mit 408, 429, ab 500 oder mit `idempotenz_laeuft` wartet die Aufnahme 2 Sekunden und dann jeweils doppelt so lange, höchstens 120 Sekunden. Kommt die Verbindung zurück, entfallen die Wartezeiten. 401 hält die Warteschlange an und bittet um die Anmeldung, andere Antworten ab 400 lassen die Aufnahme mit der Meldung des Servers stehen. Ein Upload ohne Fortschritt über 45 Sekunden gilt als abgebrochen. Hochgeladen wird nur bei geöffneter Seite, Background Sync nutzt der Feldmodus nicht.

Begründung: Der Idempotenzschlüssel macht jede Wiederholung sicher, auch wenn die Antwort des Servers verloren ging oder zwei Fenster dieselbe Aufnahme senden. Die verdoppelte Wartezeit schont Akku und Server bei schlechter Verbindung, die Rückkehr der Verbindung löst den Upload ohne Wartezeit aus. Background Sync gibt es nur in Chromium. Der Service Worker kennt außerdem das CSRF-Token der Sitzung nicht, das nur die Seite im Speicher hält, und müsste dafür eine eigene Anmeldung bekommen. Die Bindung an das Konto verhindert, dass nach einem Wechsel des Kontos auf einem gemeinsam genutzten Gerät Fotos unter fremdem Namen hochgeladen werden.

## E-270 Eigener Rahmen und letzter Stand im Gerät für den Feldmodus

03.12.2026. Der Feldmodus unter `/feld/` hat einen eigenen Rahmen mit Kopfzeile, einer Spalte und einem Auslöser am unteren Rand, ohne die Navigation der Anwendung. Erhebung, Projekt und Probeflächen legt er nach jedem Laden in IndexedDB ab (Ablage `vorrat`) und öffnet ohne Verbindung mit diesem Stand. Ohne Verbindung lässt er die Seite trotz unbekannter Sitzung zu. Kennung und Anzeigename des zuletzt angemeldeten Kontos stehen dafür im lokalen Speicher des Browsers. Bedienflächen sind im Feldmodus mindestens 48 px hoch, der Auslöser 64 px.

Begründung: Auf dem Telefon im Gelände zählen eine Hand, Sonnenlicht und Handschuhe. Die Navigation der Arbeitsplätze, die Anzeige der GPU und die Karten mit Grundkarte brauchen Platz und Verbindung und helfen beim Aufnehmen nicht. Ohne den letzten Stand müsste der Feldmodus ohne Verbindung auf die Prüfung der Sitzung warten und zur Anmeldung umleiten, die ohne Verbindung nicht gelingt. Das Hochladen selbst verlangt weiter eine bestätigte Sitzung (E-269).

## E-271 Version und Commit aus den Variablen des Abbilds

05.12.2026. Die Anwendung nimmt die Version aus `FELDBLICK_VERSION` und den Commit aus `FELDBLICK_COMMIT`. Beide setzt der Bau der Abbilder aus `.env`. Fehlt die Version, gilt die des Pakets. Fehlt der Commit oder steht dort die Voreinstellung `unbekannt`, folgen `COMMIT_SHA` und das Git-Verzeichnis des Quellbaums. Als Commit zählen 7 bis 40 Hexadezimalzeichen, als Version nur Buchstaben, Ziffern und `.+_-`.

Begründung: Die zweite Probeinstallation nach dem Betriebshandbuch sah nach einem Update auf 0.1.1 weiter Version 0.1.0 und keinen Commit, obwohl Labels und Umgebung des Abbilds stimmten. Die Anwendung las nur `COMMIT_SHA`, das kein Abbild setzt, und die Version des Pakets, die sich mit einem Update ohne neue Paketfassung nicht ändert. Nach einem Update muss die Seite Betrieb zeigen, welche Fassung läuft. Die Kurzform des Commits kommt aus `git rev-parse --short`, so schreiben ihn `deploy/update.sh` und `deploy/rollback.sh`. Die Prüfung der Zeichen hält fremde Werte aus Kennzahlen und Oberfläche fern.

## E-272 Zertifizierungsstelle des Proxys auch im Betrieb

05.12.2026. `deploy/ca-bundle.yml` bindet die Datei aus `CA_BUNDLE` zusätzlich schreibgeschützt in `modelle`, `app` und `app-worker` ein und setzt dort `SSL_CERT_FILE`. Die Datei soll alle nötigen Wurzelzertifikate enthalten, am einfachsten die Sammlung des Systems mit dem Zertifikat des Proxys. Der Analyse-Worker und das Sprachmodell bekommen sie nicht, weil sie im Betrieb nichts aus dem Netz holen.

Begründung: In der zweiten Probeinstallation nach dem Betriebshandbuch scheiterten das Nachladen der Modelle und alle Informationsdienste mit `CERTIFICATE_VERIFY_FAILED`, weil das Zertifikat nur im Bau ankam. httpx liest `SSL_CERT_FILE` und ersetzt damit die mitgelieferte Sammlung. Geprüft mit dem gebauten Abbild der Anwendung: Mit einer fremden Zertifizierungsstelle in `SSL_CERT_FILE` scheitert der Abruf bei GBIF, mit der Sammlung des Rechners gelingt er. Eine Datei nur mit dem Zertifikat des Proxys hätte Verbindungen ohne Proxy gebrochen, die Sammlung des Systems deckt beide Wege ab. Ein eigenes Abbild mit eingebautem Zertifikat hätte jede Installation an eine Zertifizierungsstelle gebunden.

## E-273 Leserechte in den Abbildern unabhängig von der Umask

05.12.2026. Die Baustufen setzen nach dem Kopieren aus dem Quellstand `chmod -R a+rX`. Dateien, die direkt in die letzte Stufe kommen, tragen `COPY --chmod=0644`. Die übrigen Dateien der Anwendung laufen über eine eigene Stufe `dateien`. Ein Test in `test_lieferung.py` prüft die Regel für jedes Dockerfile außer dem Prüfcontainer.

Begründung: Die zweite Probeinstallation klonte nach der Sicherung in derselben Shell mit `umask 077`. Das Abbild enthielt den Code mit Modus 700 für root, und die Anwendung als Nutzer 10001 fand ihre Module nicht. Ein Hinweis im Handbuch allein schützt nicht vor dem nächsten Fall, etwa einem Archiv, das mit restriktiven Rechten ausgepackt wurde. `chmod` in den Baustufen erzeugt keine zusätzliche große Schicht im fertigen Abbild, anders als ein `chmod` in der letzten Stufe über `.venv`. Geprüft mit einem echten Bau aus einer Kopie mit Modus 600 und 700: Die Anwendung startet als Nutzer 10001, außerhalb von `.venv` gibt es keine Datei ohne Leserecht für andere. Im Handbuch steht die Umask der Sicherung von Hand jetzt in einer Unterschale.

## E-274 Fortschritt langer Schritte im Protokoll, Protokollformat des Analyse-Workers bleibt Text

05.12.2026. Der Analyse-Worker schreibt bei den Textmerkmalen einer Kandidatenliste alle 30 Sekunden eine Zeile mit Modell, erledigter Zahl, Gesamtzahl und Sekunden, und am Ende eine Schlusszeile, wenn er vorher gemeldet hat. Kürzere Schritte bleiben stumm. Eine Fortschrittsanzeige in der Fotoansicht gibt es dafür nicht. Das Protokoll des Analyse-Workers bleibt Text, das Handbuch beschreibt die Formate je Dienst.

Begründung: In der zweiten Probeinstallation lief die erste Artbestimmung auf einem stark belasteten Rechner über zwei Stunden, und weder Oberfläche noch Protokoll ließen erkennen, ob sie hing. Die Zeile im Protokoll beantwortet genau diese Frage für den Betrieb, ohne Protokoll und Schnittstelle des Workers zu ändern. Eine Anzeige in der Oberfläche bräuchte Zwischenstände über das Protokoll zwischen Worker und Anwendung und lohnt sich nur für diesen einmaligen Schritt nach dem Start nicht. Ein JSON-Format für den Analyse-Worker würde die Schwärzung der Anwendung in das Paket des Workers ziehen. Der Worker schreibt keine Koordinaten und keine Geheimnisse, der Nutzen wäre gering.

## E-275 Zeiten der Artbestimmung aus einer eigenen Messung auf ruhigem Rechner

05.12.2026. Die Zeiten je Bild der Artbestimmung im Modellvergleich stammen nicht aus den Validierungsläufen, sondern aus einer eigenen Messung mit `tools/messungen/speicher.py`. Je Modell rechnet ein eigener Prozess mit 4 Threads die Textmerkmale der ganzen Kandidatenliste mit 3942 Namen und danach die ersten 30 Bilder von Satz 1 einzeln. Die Analyse-Worker der Messumgebung sind dafür angehalten, die Leases ihrer Aufträge verlängert. Die Validierungsläufe nennen ihre Zeiten weiter, mit dem Hinweis auf die Last.

Begründung: Während der Validierungsläufe rechneten auf denselben 4 Kernen zeitweise Tests, Prüfungen und andere Läufe, die Zeiten je Bild sind darin um ein Vielfaches überhöht und zwischen den Modellen nicht vergleichbar. Die Kennzahlen der Qualität hängen davon nicht ab. Eine eigene kurze Messung unter gleichen Bedingungen ist günstiger als die Läufe auf ruhigem Rechner zu wiederholen, die zusammen über einen Tag rechnen würden. 30 Bilder genügen für einen stabilen Median, die ganze Liste zeigt die Wartezeit beim ersten Auftrag mit einer neuen Liste.

## E-276 BioCLIP 2.5 als wählbares Modell der Artbestimmung je Worker

05.12.2026. BioCLIP 2 bleibt der Standard der Artbestimmung. Ein Worker nutzt BioCLIP 2.5 stattdessen, wenn der Betreiber `ANALYSE_BEVORZUGT=bioclip-2.5-vith14` setzt und die Gewichte mit `--nur bioclip-2.5-vith14` geladen hat. Die Einstellung gilt allgemein für Modelle, die eine Analyseart sonst nur auf Verlangen rechnet. Die Kalibrierung ist je Modell getrennt, ein Lauf mit BioCLIP 2.5 wird wie jeder andere als Kalibrierung übernommen. Die Empfehlung je Einsatz steht in der Modellwahl.

Begründung: BioCLIP 2.5 bestimmt auf Satz 1 ohne Vorwissen deutlich besser (Top-1 0,960 statt 0,920, gepaarter Test p < 0,001) und ist besser kalibriert. Auf 1620 Bildern, die nach dem Stand der Gewichte vom 10.02.2026 beobachtet wurden, bleibt der Abstand gleich. Der Vorsprung stammt also nicht aus Fotos im Training. Dagegen stehen mehr als doppelt so große Gewichte, mehr Arbeitsspeicher und längere Rechenzeit auf der CPU. Mit Vorwissen schrumpft der Abstand auf 0,6 Prozentpunkte innerhalb der Intervalle. Für die Demo und Installationen ohne GPU auf kleinen Rechnern ist BioCLIP 2 deshalb weiter die bessere Wahl, mit GPU lohnt BioCLIP 2.5. Eine Einstellung je Worker passt dazu, weil ein Worker mit GPU anders ausgestattet ist als einer auf der CPU, ohne die Aufträge oder die Anwendung zu ändern. Gemischte Ergebnisse in einem Projekt bleiben unterscheidbar, weil jedes Ergebnis Modell, Revision und Fassung der Kalibrierung nennt.

## E-277 Vorwissen der Validierung nur aus den Jahren vor der Beobachtung

05.12.2026. Das Vorwissen eines Testbildes zählt die Fundmeldungen im Umkreis aus den `prior_years` Jahren vor dem Jahr seiner Beobachtung, für eine Beobachtung von 2026 also 2016 bis 2025. Bisher reichte der Zeitraum bis einschließlich des Beobachtungsjahrs. Die Läufe mit Vorwissen sind neu ausgewertet oder neu gerechnet, `feldblick validierung auswerten --lauf` wertet einen abgeschlossenen Lauf dafür neu aus, ohne die Aufträge zu wiederholen.

Begründung: Die Testbilder von Satz 1 sind selbst Beobachtungen aus GBIF. Mit dem Beobachtungsjahr im Zeitraum zählte jede Testbeobachtung in ihr eigenes Vorwissen mit, ein Datenleck. Nur die Vorjahre zu nehmen schließt das sicher aus und entspricht dem Betrieb, in dem das Vorwissen vor der Aufnahme feststeht. Einzelne Beobachtungen nach Kennung herauszunehmen wäre genauer, verlangte aber Abfragen je Bild statt je Zelle. Die Wirkung des Lecks war klein. Für BioCLIP 2.5 sank Top-1 mit Vorwissen von 0,9761 auf 0,9755, das beste Gewicht des Vorwissens liegt jetzt bei 0,75 im Inneren des Gitters statt an seinem Rand bei 1,0.

## E-278 Weitergeleitete Adresse nur vom Gateway der Brücke

05.12.2026. Compose setzt `FORWARDED_ALLOW_IPS=gateway` statt `*`. Beim Start liest die Anwendung mit diesem Wert das Gateway der Standardroute aus `/proc/net/route` und übernimmt `X-Forwarded-For` nur von dieser Adresse und von localhost. Jeder andere Wert geht unverändert an uvicorn, etwa die Adresse eines Proxys, der als Container im selben Netz läuft. Das ersetzt die Einstellung aus E-179.

Begründung: Der Proxy auf dem Rechner erreicht den Container über die Portfreigabe von Docker und kommt damit vom Gateway der Brücke. Nur dieser Proxy soll die Adresse der Anfragenden setzen können, andere Container im selben Netz wie die Worker nicht. Die Grenze der Anmeldeversuche zählt je Adresse. Ein festes Teilnetz in Compose hätte das ebenfalls gelöst, kann aber mit Netzen des Betreibers kollidieren. Das Gateway ändert sich mit dem Netz von selbst.

## E-279 Größe jeder Anfrage in der Anwendung begrenzt

05.12.2026. Eine Middleware weist Anfragen über `UPLOAD_MAX_BYTES` plus 1 MiB mit 413 und dem Code `anfrage_zu_gross` ab, bevor der Server sie zwischenspeichert. Ohne Content-Length zählt sie beim Lesen mit. `/tmp` der Anwendung ist als tmpfs auf 1 GB begrenzt. Die Grenze je Datei bleibt.

Begründung: Starlette puffert mehrteilige Uploads in `/tmp`, bevor die Grenze je Datei greift, und `/tmp` lag ohne Größe im Arbeitsspeicher. Die Gesamtgrenze gab es nur im Proxy, eine Instanz ohne Proxy oder mit anderem Proxy hatte keine. Die Grenze je Anfrage entspricht der des Proxys von 200 MB, ein Upload mit vielen Fotos teilt die Oberfläche ohnehin in einzelne Anfragen.

## E-280 Verwaiste Dateien räumt die Aufbewahrung ab, nicht der Upload

05.12.2026. Der tägliche Lauf der Aufbewahrung löscht Originale und abgeleitete Ordner, auf die kein Foto verweist und die älter als einen Tag sind, dazu alte Zwischendateien. Ein Upload, der nach dem Ablegen scheitert, löscht seine Dateien nicht selbst.

Begründung: Die Ablage ist nach Inhalt adressiert. Laden zwei Personen dieselbe Datei gleichzeitig hoch und scheitert einer der Uploads an der Eindeutigkeit, nutzt der andere dieselbe Datei. Ein sofortiges Löschen im Fehlerfall träfe ihn. Ein Tag Abstand schließt laufende Uploads sicher aus. Die Wiederherstellung hält die schreibenden Dienste an und spielt die Datenbank vor den Dateien zurück, die Aufbewahrung sieht deshalb keine Originale ohne ihre Fotos.

## E-281 Netzsperre für alle Python-Tests, Taxa aus GBIF nur in Sitzungen

05.12.2026. `conftest.py` im Wurzelverzeichnis weist in allen Python-Tests jede Verbindung über IPv4 und IPv6 ab, die nicht zu localhost oder zum Host der Testdatenbank führt, und lässt den Test auch dann scheitern, wenn der Code den Fehler abfängt. Die Taxonsuche legt mit `gbif=true` nur in einer Sitzung Taxa an, ein API-Schlüssel bekommt dafür 403. `DEMO_MODE` entfällt, weil nichts ihn auswertete. Die Mindestabdeckung je Kernmodul prüft die CI mit `make abdeckung-pruefen`.

Begründung: Die bisherige Sperre ersetzte nur den Transport der Informationsdienste. Clients für Sprachmodell, GPU-Anbieter und Kandidatenlisten sowie die Tests des Analyse-Workers waren nicht abgedeckt, die Aussage in README und Beitragsregeln galt also nur teilweise. Ein Patch von `socket.connect` deckt alle Wege ab, ohne ein weiteres Paket. Das Anlegen von Taxa ist eine Änderung, ein Schlüssel kennt nur die Rechte lesen und Aufträge. Eine Variable ohne Wirkung führt Betreiber in die Irre. Eine Vorgabe, die nur beim Erzeugen eines Berichts geprüft wird, verhindert keinen Rückgang.

## E-282 Gitter des Vorwissens bleibt bei 0 bis 1, Läufe mit Vorwissen aus den Vorjahren maßgeblich

05.12.2026. Maßgeblich für die Artbestimmung sind die Läufe `cpu-3` (BioCLIP 2), `bioclip25-cpu-1` nach neuer Auswertung (BioCLIP 2.5) und `siglip-cpu-3` (SigLIP 2), alle mit Vorwissen nur aus den Vorjahren nach E-277. Top-1 mit Vorwissen beträgt 0,968, 0,976 und 0,427, ohne Vorwissen unverändert 0,920, 0,960 und 0,159. Die Läufe `cpu-2` und `siglip-cpu-2` bleiben als Belege abgelegt. Die Werte mit Vorwissen aus E-276 gelten in dieser Fassung. Das Gewicht des Vorwissens wählt der Lauf weiter aus 0, 0,25, 0,5, 0,75 und 1,0. Der Bericht eines Laufs nennt den Zeitraum des Vorwissens, wenn die Auswertung ihn vermerkt.

Begründung: Nach der Korrektur lag das beste Gewicht für BioCLIP 2 und SigLIP 2 weiter am Rand des Gitters. Eine Nachrechnung mit Gewichten bis 3,0 ergab für BioCLIP 2 wieder 1,0, die mittlere negative Log-Likelihood steigt danach (0,0672 bei 1,0, 0,0678 bei 1,25). Für BioCLIP 2.5 liegt das beste Gewicht mit 0,75 im Inneren. Nur SigLIP 2, das für Arten ungeeignet ist, gewönne mit 1,25 etwas, Top-1 0,433 statt 0,427 innerhalb des Intervalls. Die Nachrechnung lief auf den gespeicherten Rohwerten der Läufe und ist nicht als Lauf abgelegt. Ein breiteres Gitter brächte also für die Modelle des Betriebs nichts und verlangte eine neue Fassung aller Laufkonfigurationen.

## E-283 Qualität der Strukturanalyse nach dem Gerät des Workers

05.12.2026. Ohne den Parameter `quality` rechnet die Strukturanalyse auf einer GPU in voller Qualität und auf der CPU in der Vorschauqualität. Bisher entschied die Warteschlange des Auftrags. Der Parameter `quality` geht weiter vor, damit Validierungsläufe wie `cpu-struktur-voll` die volle Qualität auf der CPU messen können.

Begründung: Die Demo aus einem frischen Klon zeigte, dass ein Worker ohne GPU mit `ANALYSE_QUEUES=CPU,GPU` die Aufträge der Warteschlange GPU übernimmt und sie in voller Qualität rechnete, ein Luftbild mit 1,5 Kernen rund eine Stunde. Die Dokumentation versprach für den Betrieb ohne GPU die Vorschau. Die Warteschlange sagt, wo ein Auftrag am besten läuft, das Gerät, wo er tatsächlich läuft. Für die Rechenzeit zählt nur das Gerät.

## E-284 Artbestimmung mit BioCLIP 2 auf der CPU und BioCLIP 2.5 auf der GPU

05.12.2026, entschieden von Chahid El Aaouadi. Die Web-Instanz und jeder Worker ohne GPU bestimmen Arten mit BioCLIP 2. Der Worker auf der GPU nutzt BioCLIP 2.5. Die Vorlagen setzen dafür `ANALYSE_BEVORZUGT_GPU=bioclip-2.5-vith14`, der Dienst `modelle` lädt die Gewichte für einen Server mit GPU mit, auf einer GPU-Instanz nach Bedarf lädt sie das Startskript.

Begründung: Vorschlag aus `docs/modellwahl.md`. BioCLIP 2.5 ist genauer und besser kalibriert, braucht auf der CPU aber knapp dreimal so lange und gut doppelt so viel Speicher. Auf der GPU fällt beides kaum ins Gewicht.

## E-285 Lizenz Apache-2.0 mit einheitlicher Urheberzeile

05.12.2026, entschieden von Chahid El Aaouadi. Der Code steht unter Apache-2.0. Die Urheberzeile lautet „Copyright 2026 Chahid El Aaouadi (Gartway)“. Sie steht am Anfang von LICENSE, in NOTICE und am Ende der README. Die Paketangaben in `pyproject.toml` und `package.json` nennen denselben Urheber.

Begründung: Die Form folgt dem öffentlichen Repository Gartway Geoimport, damit beide Veröffentlichungen gleich aussehen.

## E-286 GPU-Budget der Demo 30 Euro im Monat, Leerlauf 10 Minuten

05.12.2026, entschieden von Chahid El Aaouadi. `GPU_BUDGET_EUR_MONTH=30` und `GPU_IDLE_MINUTES=10` sind Standard in Konfiguration, `.env.example` und Compose. Die Vorlage für Google Cloud setzt `BUDGET_EUR=30` und `LEERLAUF_MINUTEN=10`, die Budgetwarnung der Abrechnung meldet sich damit bei 15, 27 und 30 Euro.

Begründung: Bestätigung des Vorschlags. Die Budgetwarnung der Abrechnung stand bisher auf 50 Euro und damit über dem Budget der Anwendung. Beide Sicherungen nutzen jetzt denselben Betrag.

## E-287 Sprachmodell der Beschreibung bleibt Qwen3 4B

05.12.2026, entschieden von Chahid El Aaouadi. Die Beschreibung nutzt Qwen3 4B Instruct 2507 in der Quantisierung Q4_K_M. `LLM_MODEL=qwen3-4b-instruct-2507` bleibt Standard in `.env.example` und Compose.

Begründung: Gemessen sind 96,3 Prozent belegte Sätze und Zahlentreue 1,000 auf der CPU. Ein größeres Modell ist über einen OpenAI-kompatiblen Endpunkt möglich, aber nicht gemessen.

## E-288 Veröffentlichung als öffentliches Repository gartway-feldblick

05.12.2026, entschieden von Chahid El Aaouadi. Feldblick erscheint als öffentliches Repository `gartway-feldblick`, wie Gartway Geoimport. Die Anleitungen nennen als Quelle des Klons `https://github.com/elchahxd/gartway-feldblick`.

Begründung: Ein öffentliches Repository lässt sich ohne Zugangstoken klonen, auch auf einer Instanz in der Cloud.

## E-289 Bereitstellung in Google Cloud baut aus dem eigenen Klon

06.12.2026. Die Skripte unter `deploy/gcp/` holen keinen Code aus einem Repository. `3-abbilder.sh` baut die Abbilder aus dem Klon, in dem es läuft, und legt sie in die Artifact Registry. Die Instanzen erhalten nur Compose-Dateien, Einstellungen und Startskripte über die Metadaten. Die README von `deploy/gcp/` nennt deshalb den Klon des öffentlichen Repositorys als Voraussetzung, eine Adresse in der Vorlage ist nicht nötig. Der Dienst `modelle` und der Lader auf der GPU-Instanz laden mit `MODELLE_AUSWAHL` zusätzlich das bevorzugte Modell der GPU.

Begründung: So braucht weder die Instanz noch der Bau ein Zugangstoken für GitHub. Ohne den Zusatz beim Laden fände der Worker auf der GPU die Gewichte von BioCLIP 2.5 nicht und fiele still auf BioCLIP 2 zurück.

## E-290 Eine aktive Kalibrierung je Modell und mitgelieferte Kalibrierung

06.12.2026. Das Modellregister erlaubt je Aufgabe und Modell eine aktive Fassung statt je Aufgabe (Migration 0007). Eine neue Fassung schaltet nur die Fassungen desselben Modells ab. Die Kalibrierung von BioCLIP 2 aus Lauf `cpu-3` und von BioCLIP 2.5 aus Lauf `bioclip25-cpu-1` liegt mit Temperatur, Konformitätswerten, Schwellen, Vorwissen, Prüfsatz, Version und Lauf in `config/kalibrierung/artbestimmung.json`. Der Server spielt sie beim Start für jedes Modell ein, das noch keinen Eintrag im Register hat, nicht aber gegen den Simulator. Der Befehl `feldblick validierung kalibrierung-ausliefern` schreibt die Datei aus den gespeicherten Rohwerten der Läufe neu. Der Nachtest bildet seinen Fingerabdruck aus allen aktiven Fassungen.

Begründung: CPU und GPU rechnen nach E-284 mit verschiedenen Modellen, die verschieden kalibriert sind (Temperatur 0,616 und 1,577). Mit nur einer aktiven Fassung je Aufgabe hätte die Übernahme der einen die andere abgeschaltet, und eines der beiden Modelle hätte als nicht kalibriert gegolten. Eine mitgelieferte Kalibrierung lässt eine neue GPU-Instanz kalibriert starten. Eingespielt wird nur ohne vorhandenen Eintrag, damit eine bewusst abgeschaltete oder eigene Fassung beim nächsten Start nicht überschrieben wird. Gegen den Simulator stammen die Rohwerte nicht vom Modell, eine echte Temperatur wäre dort irreführend.

## E-291 Vorhersagemengen nach LAC statt APS

06.12.2026. Die kalibrierten Vorhersagemengen nutzen als Standard LAC. Eine Art kommt in die Menge, wenn ihre Wahrscheinlichkeit mindestens eins minus die Schwelle des Kalibrierteils erreicht. Die Kalibrierung speichert das Verfahren als `verfahren`. Fassungen ohne Angabe rechneten mit APS ohne Zufallsanteil und behalten es, bis eine neue Fassung sie ablöst. Die Validierung vergleicht in jedem Lauf LAC, APS ohne und mit Zufallsanteil und RAPS auf demselben Kalibrierteil. Die Schwelle der Quantilformel ⌈(n + 1) · Niveau⌉ ist gegen Rundungsfehler der Gleitkommazahlen gesichert.

Begründung: Bei 90 Prozent deckten die Mengen nach APS ohne Zufallsanteil 99,4 Prozent ab, mit 6,25 Arten im Mittel. Ursache ist das Verfahren selbst. Ohne Zufallsanteil zählt die Wahrscheinlichkeit der richtigen Art ganz mit, die Schwelle liegt bei 0,9999, und die Menge reicht bis weit in die Rangfolge. Quantilformel, Temperatur und Vorwissen waren in Kalibrierung und Prüfung gleich, Kalibrier- und Prüfteil stammen aus derselben je Art geschichteten Aufteilung. Mit echtem Modell auf CPU gemessen hat LAC bei 90 Prozent in allen vier Fällen (BioCLIP 2 und 2.5, ohne und mit Vorwissen) die kleinste mittlere Menge, 1,00 Arten, bei eingehaltener Abdeckung von 0,920 bis 0,976. APS mit Zufallsanteil braucht 1,04 bis 1,28 Arten, RAPS 1,01 bis 1,07. Bei 95 Prozent erreicht LAC auf dieser Aufteilung für BioCLIP 2 ohne Vorwissen nur 0,937. Über 1000 neue Aufteilungen derselben Bilder liegt die Abdeckung von LAC im Mittel bei 0,951, die feste Aufteilung legt zufällig mehr schwere Bilder in den Prüfteil. Der Standard der Anwendung ist 90 Prozent. Einzelheiten in `docs/validierung/vorhersagemengen.md`.

## E-292 Abgleich des Prüfsatzes mit den Trainingsdaten über Kennungen

06.12.2026. Der Prüfsatz `pflanzen-de-2026` wird über die GBIF-Kennung der Beobachtung und die Foto-Kennung von iNaturalist mit dem Katalog von TreeOfLife-200M abgeglichen, für BioCLIP 2 in Revision `a8f38b4` und für BioCLIP 2.5 in der Fassung ab Commit `97e23408`. `tools/messungen/trainingsdaten.py` liest dafür mit DuckDB nur die nötigen Spalten der entfernten Parquet-Dateien. DuckDB ist keine Abhängigkeit des Projekts, der Aufruf holt es mit `uv run --with duckdb`. Ergebnis und Grenzen stehen in `docs/validierung/datenueberschneidung.md`.

Begründung: Der Katalog enthält keine Prüfsummen der Bilder, ein Abgleich über Prüfsummen ist ohne das Herunterladen aller Bilder nicht möglich. Die Kennungen trennen eindeutig, alle Kennungen des Prüfsatzes liegen über den höchsten der Trainingsdaten. Für das Restrisiko eines Bildes, das auch auf einer anderen Plattform liegt, gibt eine Gegenprobe ohne die Bilder vor den Gewichten von BioCLIP 2.5 dieselben Kennzahlen. Weil keine Überschneidung gefunden wurde, nennt die README beide Modelle mit ihren Werten.

## E-293 Prüfung auf Befehle, die Geheimnisse ausgeben

06.12.2026. `tools/sicherheit/ausgaben.py` durchsucht Shell-Skripte, Compose- und CI-Dateien, Makefile, Dockerfiles, Python und die Codeblöcke der Markdown-Dateien nach Befehlen, die Umgebungswerte ungefiltert ausgeben. Dazu gehören `docker compose config` ohne `--no-interpolate`, `env` und `printenv` ohne Argument, `export -p`, `declare -p` ohne Namen, `set -x` und `bash -x` sowie das Ausgeben von `os.environ`. `make lint` und damit die CI scheitern bei einem Treffer. `deploy/probe.sh` liest den Projektnamen jetzt mit `--no-interpolate`.

Begründung: `docker compose config` setzt alle Werte aus `.env` ein, auch Zugangstoken, und zeigt sie im Klartext. Eine Prüfung im Lint fängt solche Befehle, bevor sie in Skripte oder Anleitungen gelangen. Die Muster sind bewusst eng, damit die Prüfung keine Ausnahmen braucht. `env` mit Zuweisung und Befehl setzt Werte, statt sie auszugeben, und bleibt erlaubt.

## E-294 Sichtung der Aufnahmearten mit eigenem Bogen und neuer Fassung des Prüfsatzes

06.12.2026. Der Sichtungsbogen zeigt alle 278 Bilder, den Prüfteil zuerst, statt nur die 166 des Prüfteils. `feldblick pruefsatz labels-uebernehmen` übernimmt die CSV des Bogens. Enthält die Datei ungültige Zeilen, übernimmt der Befehl nichts, außer mit `--ungueltige-auslassen`. Wer gesichtet hat, steht nur in `--durch`, ohne Standardwert. Das Manifest erhält als Zeitpunkt den der Sichtung und damit eine neue Version in der Datenbank, der vorige Stand steht in `counts.sichtung`. Gesichtete Labels tragen `status: gesichtet`, Herkunft und Datum, ein geändertes Label behält den vorigen Wert in `klasse_vor_sichtung`.

Begründung: Ein Label des Kalibrierteils beeinflusst die Schwellen, eine Sichtung nur des Prüfteils ließe Fehler dort stehen. Eine halb übernommene Datei wäre schwer nachzuvollziehen, deshalb ist die Übernahme ohne ausdrückliche Wahl ganz oder gar nicht. Ein Name als Standard im Code wäre eine personenbezogene Angabe im öffentlichen Repository. Eine neue Version hält frühere Läufe an dem Stand, mit dem sie gemessen wurden.

## E-295 Veröffentlichung als Version 0.1.0

06.12.2026. Der erste öffentliche Stand trägt die Version 0.1.0, die schon in den Paketen steht. Der Eintrag 0.1.0 im Changelog beschreibt den Umfang der ersten Fassung. Der Entwicklungsbetrieb mit `make dev` legt seine Konten ohne `ENTWICKLUNG_PASSWORT` mit einem zufälligen Passwort an und schreibt die Zugänge in eine Datei im Datenverzeichnis, die nur der Nutzer lesen kann. `docs/datenlizenzen.md` ordnet jedem Verzeichnis mit Bildern seine Lizenz zu.

Begründung: Eine höhere Version ohne vorige öffentliche Fassung wäre irreführend, und Änderungen gegenüber unveröffentlichten Zwischenständen helfen Lesenden nicht. Ein festes Passwort im öffentlichen Code lädt dazu ein, eine Instanz im Entwicklungsbetrieb mit bekanntem Zugang zu betreiben, auch wenn sie nur auf localhost lauscht. Die Zuordnung der Bilder macht die Prüfung vor jeder Veröffentlichung mechanisch.

## E-296 Prüfung vor der Veröffentlichung

06.12.2026. Vor jeder Veröffentlichung wird der Quellstand auf Geheimnisse, personenbezogene Daten, Lizenzen, Stimmigkeit der Dokumentation und Begriffe aus der Entwicklung geprüft. Das Entscheidungsprotokoll beschreibt jede Entscheidung aus Sicht des Projekts und verweist nur auf Dateien, die im Repository liegen. Zahlen in der Dokumentation, die nicht aus einem abgelegten Lauf stammen, kommen aus einem Werkzeug unter `tools/messungen/`. `NOTICE` nennt neben den Bibliotheken auch die Programme in den Container-Abbildern, weil PostGIS im Abbild der Datenbank unter GPL-2.0 steht und die Variante für die GPU Bibliotheken von NVIDIA enthält.

Begründung: Wer das Repository liest, soll jede Aussage am Repository selbst nachprüfen können. Ein Verweis auf Unterlagen außerhalb lässt sich nicht nachvollziehen. Die Lizenzen der Abbilder gelten für jeden, der sie weitergibt, auch wenn Feldblick PostGIS nur über SQL nutzt.

## E-297 Kontakt des Betreibers im User-Agent

06.12.2026. Der User-Agent aller Anfragen an externe Dienste lautet `Feldblick/<Version> (<Kontakt>; +https://github.com/elchahxd/gartway-feldblick)`. Den Kontakt setzt der Betreiber mit `BETREIBER_KONTAKT`, ohne Angabe nennt der User-Agent nur das Projekt.

Begründung: GBIF und andere Dienste bitten um einen Kontakt, damit sie bei auffälligen Anfragen jemanden erreichen. Gemeint ist der Betreiber der Instanz, nicht der Urheber der Software. Eine feste Adresse im Code hätte Meldungen über fremde Instanzen an den Urheber geleitet.

## E-298 Prüfliste und Bildschirmfotos nach der Umstellung auf LAC

06.12.2026. Die Standardschwellen der Prüfliste bleiben, `docs/unsicherheit.md` beschreibt, dass unsichere Bestimmungen mit LAC vor allem über `min_probability` auf die Liste kommen. Die Bildschirmfotos setzen für ihre eigene Instanz `min_probability` auf 0,95, bevor sie Fotos hochladen. Das Ende der Vorhersagemenge heißt bei einer Art „mit 1 Art“.

Begründung: Im Simulator liegen nach LAC fast alle Wahrscheinlichkeiten über 0,6, die Bilder von Prüfliste und Begutachtung blieben sonst leer. Eine andere Standardschwelle für alle Instanzen ist ohne Messung an echten Erhebungsfotos nicht zu begründen, der Betreiber kann sie in den Einstellungen anpassen.

## E-299 Feste Projektnamen für Probe, Demo und Containertests

06.12.2026. `deploy/probe.sh` exportiert `COMPOSE_PROJECT_NAME=feldblick-probe` und ruft Compose immer mit `-p feldblick-probe` auf. Die Ziele der Demo im Makefile nutzen `-p feldblick-demo`, `make e2e-container` nutzt `-p feldblick-test`. Ein vorgegebenes `PROBE_ORDNER` muss leer sein oder darf noch nicht bestehen. Die Probe entfernt am Ende nur ein Verzeichnis, das sie selbst angelegt hat, sonst nur dessen Inhalt.

Begründung: Compose gibt `COMPOSE_PROJECT_NAME` aus Shell oder `.env` Vorrang vor der Angabe `name` in der Compose-Datei und vor der `.env` einer Kopie. Ohne festen Namen träfen `down --volumes` der Probe und `make demo-loeschen` die Volumes einer Instanz, deren Name in der Umgebung steht. Nur `-p` geht allen anderen Angaben vor. Die Skripte für Sicherung, Update und Rückfall lesen den Namen weiter aus der Umgebung, weil sie genau für die Instanz gedacht sind.

## E-300 Update mit neuem Commit nur unter neuer Version

06.12.2026. `deploy/update.sh` bricht ab, wenn die Zielversion der laufenden Version gleicht, der Commit aber ein anderer ist. Die Meldung schlägt eine eigene Version vor, etwa `0.1.0-1`.

Begründung: Die Abbilder tragen nur die Version im Namen. Ein Bau unter derselben Version überschriebe die Abbilder, auf die `deploy/rollback.sh` zurückfällt, und der Rückfall liefe mit dem neuen Code. Die Alternative, die alten Abbilder vor dem Bau unter einem Rückfallnamen zu sichern, bräuchte einen zweiten Namensraum in `compose.yml` und in `rollback.sh`. Eine eigene Version je Stand ist einfacher und im Betriebsprotokoll eindeutig.

## E-301 nginx-Vorlage für die Pakete von Debian 12 und Ubuntu 24.04

06.12.2026. `deploy/proxy/nginx.conf` schaltet HTTP/2 mit `listen 443 ssl http2` ein statt mit `http2 on`. Die Grenze für den Körper ist in Caddy und nginx `UPLOAD_MAX_BYTES` plus 1 MiB, also 201 MiB.

Begründung: `http2 on` gibt es erst ab nginx 1.25.1, Debian 12 liefert 1.22 und Ubuntu 24.04 liefert 1.24. `nginx -t` mit nginx 1.22, 1.24 und 1.27 im Container besteht mit der neuen Vorlage, ab 1.25.1 mit einem Hinweis auf die neuere Schreibweise. Die Anwendung nimmt Dateien bis `UPLOAD_MAX_BYTES` und dazu 1 MiB für die übrigen Felder des Formulars an. Mit 200 MB in Caddy und 200 MiB in nginx lehnte der Proxy Uploads ab, die die Anwendung angenommen hätte.

## E-302 Wiederholungsspeicher ohne einmalige Geheimnisse

07.12.2026. Routen, deren Antwort ein Geheimnis nur einmal zeigt (neuer API-Schlüssel, Geheimnis eines neuen Webhooks, Adresse einer neuen Freigabe), melden das mit `one_time_secret` und übergeben eine Bestätigung ohne Geheimnis. Der Wiederholungsspeicher legt nur diese Bestätigung ab. Eine Wiederholung mit demselben Idempotenzschlüssel erhält 409 mit dem Code `idempotenz_geheimnis` und der Bestätigung unter `error.resource`. Die Migration 0008 leert den Wiederholungsspeicher.

Begründung: Erwogen wurden drei Wege. Eine Markierung über eine Kopfzeile der Antwort scheidet aus, weil alle Antworten unter `/api/` ohnehin `Cache-Control: no-store` tragen. Eine verschlüsselte Ablage schützt nicht, wenn Sicherung und Schlüssel zusammen liegen. Die Antwort mit Status 201 und leerem Geheimnis zu wiederholen hielte die Form der Antwort ein, ein Programm läse aber ein fehlendes Geheimnis als Erfolg. 409 mit eigenem Code ist eindeutig, und die Kennung in der Bestätigung genügt, um die Ressource zu widerrufen und neu anzulegen. Die Migration leert den ganzen Speicher und nicht nur die drei Routen, weil ältere Einträge auch die Projekte nicht kennen, die vor einer Wiederholung zu prüfen sind (E-303). Der Speicher enthält höchstens Antworten der letzten 24 Stunden.

## E-303 Wiederholung nur mit aktueller Berechtigung

07.12.2026. Vor jeder Antwort aus dem Wiederholungsspeicher prüft die Middleware die Regel der Route mit derselben Prüfung wie die Route selbst (Anmeldung, Rolle, Recht des Schlüssels, Herkunft, CSRF). Dazu prüft sie den Zugang zu jedem Projekt, das die erste Anfrage über `can_access_project` bejaht hat. Die erste Anfrage vermerkt diese Projekte in `idempotency_record.project_ids`. Das ersetzt den letzten Absatz der Begründung von E-157.

Begründung: Eine Antwort aus dem Wiederholungsspeicher erhält nur, wer die Route zu diesem Zeitpunkt aufrufen dürfte. Die Wiederholung durch den Router zu leiten, führte die Route selbst ein zweites Mal aus. Alle Routen mit Bezug zu einem Projekt prüfen den Zugang über `can_access_project`, direkt oder über `require_project` und die Ladefunktionen. Der Vermerk an dieser einen Stelle deckt sie alle ab, ohne dass jede Route an die Idempotenz denken muss. Die Regel der Route liefert dieselbe Liste der Routen wie OpenAPI und die Rechtematrix, nicht der Router, weil FastAPI eingebundene Router erst beim Aufruf auflöst.

## E-304 Abgebrochene und verwaiste Anfragen geben den Idempotenzschlüssel frei

07.12.2026. Kommt in der ersten Anfrage `http.disconnect`, bevor ihr Inhalt vollständig angekommen ist, löscht die Middleware den Eintrag, statt die Fehlerantwort zu speichern. Ein Eintrag im Zustand `laeuft`, der älter als 15 Minuten ist, gilt als verwaist und wird von der nächsten Anfrage mit demselben Schlüssel übernommen. Hat die Route den Inhalt nicht gelesen, vergleicht eine Wiederholung wie bei Multipart nur Methode und Pfad.

Begründung: Eine abgebrochene Anfrage wurde nie bearbeitet. Mit gespeicherter Fehlerantwort ließ sich die Aufnahme im Feldmodus einen Tag lang nicht senden. Eine Frist ist nötig, weil ein beendeter Prozess seinen Eintrag nicht mehr aufräumt. 15 Minuten decken einen Upload der größten zulässigen Datei über eine langsame Mobilverbindung ab, und eine zweite Anfrage mit demselben Schlüssel kommt in dieser Zeit nur, wenn der erste Versuch abgebrochen ist. Eine Route, die keinen Inhalt liest, antwortet unabhängig vom Inhalt, ein Vergleich des Hashs würde dort jedes `{}` gegen einen leeren Körper als Konflikt werten.

## E-305 Protokoll nennt nur Vorlagen der Routen, Proxys lassen Freigabepfade aus

07.12.2026. Die Middleware der Anfragen protokolliert den Pfad als Vorlage der Route, etwa `/api/v1/public/{token}/photos/{photo_id}/image`. Passt keine Route, etwa beim Rückfall auf die Oberfläche unter `/oeffentlich/…` oder bei 404, läuft der Pfad durch `redact_text`. Die Schwärzung ersetzt dort und in jedem anderen Protokolltext das Segment nach `/oeffentlich/` und `/api/v1/public/` durch `{zugang}` und `{token}`, ohne Rücksicht auf Groß- und Kleinschreibung und doppelte Schrägstriche, und schwärzt die Abfrageparameter `zugang`, `sig` und `signature`. `deploy/proxy/nginx.conf` schreibt Anfragen an beide Pfade über eine `map` nicht ins Zugriffsprotokoll, geprüft mit nginx 1.22, 1.24 und 1.27. Caddy schreibt mit der Vorlage kein Zugriffsprotokoll, der Kommentar im Caddyfile nennt `log_skip` für den Fall, dass jemand eines einschaltet. Die Anweisung selbst steht nicht im Caddyfile, weil Caddy 2.6 und 2.7 aus Debian 12 sie nicht kennen und ab 2.8 die ältere Form `skip_log` mit Warnung annehmen.

Begründung: Eine eigene Regel nur für den Rückfall der Oberfläche hätte die Datenpfade unter `/api/v1/public/` bei 404 und jeden anderen Protokolltext offen gelassen. Die Schwärzung in `redact_text` greift überall, wo Text ins Protokoll geht, auch in Meldungen fremder Bibliotheken. Der Proxy schreibt sein Zugriffsprotokoll unabhängig von der Anwendung, ein Hinweis im Handbuch allein hätte bestehende Einrichtungen nicht geändert. Das Fehlerprotokoll von nginx lässt sich nicht nach Pfaden filtern. Es nennt die Anfragezeile nur, wenn die Anwendung nicht antwortet, und das Handbuch beschränkt es auf den Betrieb.

## E-306 Prüfbefehl für ältere Protokolle statt pauschaler Neuausstellung

07.12.2026. `feldblick freigaben im-protokoll` liest beliebigen Text von der Standardeingabe, bildet den Hash jedes Zugangs in einem Pfad von Freigaben und nennt die Freigaben dieser Instanz mit diesem Hash mit Kennung, Stand, Tag der Anlage und Erhebung. Der Zugang erscheint nie in der Ausgabe. Das Betriebshandbuch beschreibt den Aufruf für die Protokolle von nginx samt verdichteter Dateien und rät, gefundene gültige Freigaben zu widerrufen und neu auszustellen, wenn andere Personen oder Dienste die Protokolle lesen konnten.

Begründung: Ob ein Zugang in einem Protokoll steht, hängt von Proxy, Protokollsammlung und Aufbewahrung der einzelnen Installation ab. Alle Freigaben pauschal zu widerrufen, hätte jede verteilte Adresse ungültig gemacht, auch wo kein Protokoll sie enthielt. Der Vergleich über den Hash braucht keinen Zugang im Klartext in der Datenbank und gibt keinen aus.

## E-307 Web-Anwendung richtet ihr Protokoll im Betrieb ein

07.12.2026. `feldblick server` und `feldblick start` rufen vor uvicorn `configure_logging` mit `LOG_LEVEL` auf, wie der Worker. Die Web-Anwendung schreibt damit je Anfrage eine JSON-Zeile `http_request` mit Kennung der Anfrage, Methode, Vorlage des Pfads, Status und Dauer. Das Zugriffsprotokoll von uvicorn bleibt aus, weil es den vollständigen Pfad schreibt. Die Schwärzung lässt Zahlen von Tokens wie `tokens` und `max_new_tokens` stehen und schwärzt weiter jeden anderen Schlüssel mit `token` im Namen.

Begründung: Betriebshandbuch und Störungsablauf setzen Protokollzeilen mit Kennung der Anfrage voraus. Die Reihenfolge folgt E-305, erst ohne Zugänge im Pfad, dann mit Protokoll im Betrieb. Die Liste der Zahlen bleibt eine Positivliste, damit ein neuer Schlüssel wie `access_token` nie aus Versehen ungeschwärzt erscheint.

## E-308 Eine Funktion für den Schutzbedarf von Freigabe und Export

07.12.2026. `feldblick.taxa.sensitive.protection_required` entscheidet für eine Menge von Fotos, ob ihre Orte nur verallgemeinert erscheinen dürfen. Sie zählt jede aktuelle fachliche Zuordnung eines sensiblen Taxons zu einem der Fotos, unabhängig von Probefläche und Status der Begutachtung. Das sind bei nicht verworfenen Artbestimmungen das vorgeschlagene und das gesetzte Taxon, jedes Mitglied der Vorhersagemenge und der erste Kandidat des Modells, dazu benannte Cluster aktueller Strukturergebnisse, aus denen auch die Deckung der Probeflächen stammt. Die Leseansicht fragt für alle Fotos der Erhebung, der Export für alle Fotos seines Umfangs, bevor eine Option filtert. Keine Option des Exports hebt die zwingende Verallgemeinerung auf.

Begründung: Freigabe und Export sollen nach derselben Regel schützen. Zwei Wege standen zur Wahl. Der eine zieht die Prüfung des Exports vor den Filter und zählt die genannten Namen mit oder lässt sensible Namen aus Vorhersagemenge und Bemerkungen weg. Der andere bestimmt den Schutzbedarf aus allen fachlichen Zuordnungen der Erhebung. Gewählt ist der zweite als gemeinsame Funktion, ergänzt um die genannten Namen des ersten. Namen wegzulassen hätte die Vorhersagemenge verfälscht. Die Prüfung über die Fotos statt über die Probeflächen erfasst auch Fotos ohne Probefläche, deren benannte Cluster in keine Deckung eingehen. Verworfene Artbestimmungen zählen nicht, weil Fachleute sie als falsch eingestuft haben und sie weder in der Leseansicht noch im Export erscheinen.

## E-309 Erkennung für die Leseansicht folgt jedem freigabefähigen Foto

07.12.2026. Der Upload und eine Änderung der Lizenz reihen die Erkennung von Personen und Kennzeichen ein, wenn das Foto in einer Erhebung mit aktiver Freigabe liegt und nicht intern lizenziert ist. Freigabe, Upload und Lizenzänderung nehmen dafür eine Sperre je Erhebung (`pg_advisory_xact_lock`) bis zum Ende ihrer Transaktion. Danach prüfen sie Freigaben und vorhandene Aufträge. Gleichzeitige Freigaben derselben Erhebung teilen sich so einen Auftrag je Foto. Wird ein Foto wieder intern, liefert die Leseansicht sein Bild nicht mehr aus, der Auftrag bleibt.

Begründung: Ohne Auftrag blieb ein später hinzugekommenes Foto in der Leseansicht dauerhaft wartend, erst eine neue Freigabe half. Eine Sperre je Erhebung schließt beide Reihenfolgen ab. Kommt die Freigabe zuerst, sieht der Upload sie nach ihrem Abschluss. Kommt der Upload zuerst, sieht die Freigabe das neue Foto. Eine Sperre der Fotozeilen reichte nicht, weil ein gerade hochgeladenes Foto für andere Transaktionen noch unsichtbar ist.

## E-310 Originale enden mit dem ersten Bild, die Bereinigung prüft ihr Ergebnis

07.12.2026. Die Bereinigung zerlegt JPEG, PNG und WebP vollständig bis zum ersten Bildende und schreibt nur eine Positivliste zurück. Bei JPEG sind das die Segmente zum Dekodieren (SOFn, DHT, DAC, DQT, DNL, DRI, SOS mit den entropiekodierten Daten aller Scans), der Kopf von JFIF ohne Vorschaubild, APP2 nur mit Farbprofil und der Kopf von Adobe APP14. Die erlaubte EXIF-Auswahl steht in einem neuen APP1 direkt nach SOI oder JFIF. APPn und COM zwischen den Scans und alles hinter dem ersten EOI entfallen. Bei PNG bleiben die Abschnitte für Bild und Farbe bis IEND, die Auswahl steht in `eXIf` vor den Bilddaten. Bei WebP bleiben Bild-, Animations- und Farbabschnitte innerhalb der angegebenen RIFF-Länge. Vor dem Schreiben zerlegt ein zweiter Durchgang das Ergebnis erneut und lehnt jeden Abschnitt außerhalb der Liste, jede EXIF-Fassung außer der neu geschriebenen und Daten hinter dem Bildende ab. Pillow liest das Ergebnis danach als ein Bild ohne XMP, Kommentar und Zweitbilder und mit EXIF nur aus der Auswahl. Scheitert eine Prüfung, wird die Datei abgelehnt. Ein Zeitversatz wird nur zwischen 00 und 14 Stunden und unter 60 Minuten angenommen, sonst gilt die Ortszeit der Instanz wie ohne Versatz.

Begründung: Eine Positivliste mit Prüfung des Ergebnisses hängt nicht davon ab, jedes Format von Anhängen hinter dem Bild zu kennen. Dass Gain-Maps und Zweitbilder wegfallen, ist gewollt, Feldblick wertet nur das erste Bild aus. Die Bilddaten bleiben Byte für Byte erhalten, die Tests vergleichen die dekodierten Pixel vor und nach der Bereinigung.

## E-311 Gleichzeitige Uploads derselben Datei

07.12.2026. Das Anlegen eines Fotos läuft in einem Sicherungspunkt der Transaktion. Meldet die Datenbank die Eindeutigkeit von Projekt und Prüfsumme des Uploads, fällt nur dieser Sicherungspunkt zurück, und die Datei wird mit der Kennung des vorhandenen Fotos als `dublette` gemeldet. Laden zwei Anfragen mehrere gleiche Dateien in verschiedener Reihenfolge, wartet jede auf die andere, und PostgreSQL bricht eine Seite mit 40P01 ab. Diese Seite meldet die betroffene Datei als abgelehnt mit `gleichzeitig_hochgeladen` und dem Hinweis, sie erneut hochzuladen, falls sie danach fehlt. Die übrigen Dateien beider Anfragen laufen in beiden Fällen weiter.

Begründung: Die Vorabprüfung auf Dubletten bleibt, sie erspart Speichern und Vorschaubilder für bekannte Dateien. Eine Sperre je Prüfsumme vor der Vorabprüfung hätte dasselbe Warten erzeugt und bei verschiedener Reihenfolge dieselbe Verklemmung. Eine Wiederholung nach der Verklemmung liefe in dieselbe Verklemmung, weil die andere Anfrage ihre erste Datei noch nicht festgeschrieben hat. Ob diese Anfrage festschreibt, steht erst nach ihrem Ende fest, deshalb meldet die abgebrochene Seite keine Dublette mit Verweis. Die bereits abgelegte Datei bleibt liegen, sie ist nach Inhalt adressiert und gehört zum angenommenen Foto oder wird nach einem Tag als verwaist gelöscht.

## E-312 Nachbereinigung älterer Originale mit neuem Schlüssel

07.12.2026. `feldblick originale bereinigen` schreibt jedes abgelegte Original von JPEG, PNG und WebP mit der Bereinigung der laufenden Version in eine neue Datei. Ändert sie sich, wechselt der Schlüssel aller Fotos mit diesem Original in einer Transaktion auf die Prüfsumme der neuen Datei, Größe eingeschlossen. Danach zieht der Ordner der abgeleiteten Dateien um, und die alte Datei wird gelöscht. Ein Original, das die Prüfung nicht besteht, bleibt unverändert und wird genannt. Der Befehl läuft von Hand nach dem Update, nicht beim Start.

Begründung: Der Schlüssel ist die Prüfsumme der abgelegten Datei, Worker prüfen sie beim Laden. Eine Datei unter altem Schlüssel neu zu schreiben, hätte diese Prüfung gebrochen. Die abgeleiteten Dateien entstehen aus den Pixeln, die sich nicht ändern, deshalb ziehen sie nur um. Beim Start liefe die Nachbereinigung bei großen Ablagen lange und hielte das Update auf. Der Changelog nennt den Befehl als Handgriff nach dem Update.

## E-313 Flächen aus der Georeferenz, Auflösung für das Modell getrennt

07.12.2026. Die Bodenfläche eines Pixels kommt bei projizierten Bezugssystemen aus dem Betrag der Determinante der affinen Transformation mal dem Quadrat der Einheit des Bezugssystems. Weicht der Flächenmaßstab der Projektion in der Bildmitte um mehr als ein Prozent von 1 ab, wird er herausgerechnet. Das betrifft etwa Web Mercator, nicht UTM und Gauß-Krüger. Bei geografischen Bezugssystemen ist die Bildfläche die Fläche des Bildumrisses auf dem Ellipsoid WGS84, die Pixelfläche ihr Anteil je Pixel. Rechteckige und gedrehte Pixel gehen mit ihrer echten Fläche ein. Kronenfläche, Bildfläche, Kronen je Hektar und Histogramm rechnen mit dieser Pixelfläche. Die Bodenauflösung für die Arbeitsgröße der Modelle ist davon getrennt das geometrische Mittel der beiden Pixelkanten am Boden in der Bildmitte. Bei einer Angabe durch Fachleute ist die Pixelfläche das Quadrat der Angabe. Die Migration 0009 rechnet gespeicherte Bodenauflösung, Genauigkeit des Orts und Kronenflächen georeferenzierter Fotos neu, der Worker erhält die Auflösung neu gerechnet aus der Transformation.

Begründung: Die alte Rechnung quadrierte die gemittelte Pixelkante und wandte bei geografischen Rastern die Breitenkorrektur auf beide Achsen an. Fläche und Dichte lagen bei 60° Nord um den Faktor zwei daneben, rechteckige Pixel von 0,5 mal 2 m ergaben 1,5625 statt 1 ha. Die Determinante ist für projizierte Raster exakt und behandelt Drehung und Rechteck ohne Sonderfall. Der Flächenmaßstab wird erst ab einem Prozent herausgerechnet, damit UTM-Kartenmeter wie bisher als Bodenmeter gelten und Werte aus Messungen vergleichbar bleiben. Der Umriss auf dem Ellipsoid ist für geografische Raster die direkte Antwort auf die Frage nach der Fläche, statt einer Näherung über Kantenlängen. Für die Arbeitsgröße zählt die mittlere Kante, nicht die Fläche, deshalb bleibt die Auflösung eine eigene Größe. Eine Krone erhält die mittlere Pixelfläche des Bildes. Bei Luftbildern über wenige Kilometer weicht die echte Fläche einer einzelnen Krone in geografischen Rastern dadurch um weniger als ein Promille ab. Die abgelegten Kennzahlen der Kronenerkennung bleiben gleich, weil die Validierung die angegebene Auflösung der Prüfsätze nutzt und deren Bilder in UTM mit quadratischen Pixeln liegen.

## E-314 GeoTIFF mit nicht auswertbarer Georeferenz wird abgelehnt

07.12.2026. Beim Upload liest Feldblick den Modelltyp des GeoTIFF (`GTModelTypeGeoKey`). Ein projiziertes Modell braucht einen EPSG-Code in `ProjectedCSTypeGeoKey`, ein geografisches einen in `GeographicTypeGeoKey`. Benutzerdefinierte Codes (32767), unbekannte Codes, ein Code, der nicht zum Modelltyp passt, eine Transformation ohne Fläche und Werte außerhalb des Wertebereichs führen zur Ablehnung der Datei mit `georeferenz_ungueltig`. Die Meldung nennt den Ausweg, mit EPSG-Code zu exportieren oder ohne Georeferenz hochzuladen. Mitte, Umriss, Fläche und Auflösung werden vor dem Speichern probeweise gerechnet. Die übrigen Dateien des Uploads und des ZIP laufen weiter. Ein TIFF ohne Geo-Kennungen bleibt ein gewöhnliches Bild.

Begründung: Denkbar wäre, solche Dateien ohne Georeferenz anzunehmen. Gewählt ist die Ablehnung mit Meldung. Wer ein GeoTIFF hochlädt, erwartet Flächen, Dichte und Kartenlage. Still ohne Georeferenz angenommen, fehlen diese Werte ohne erkennbaren Grund, und das Foto müsste nach dem Export mit EPSG-Code als Dublette gelöscht und neu hochgeladen werden. Die Meldung führt direkt zum Ausweg. Der Modelltyp entscheidet, weil ein projiziertes Modell mit benutzerdefinierter Projektion sonst über den geografischen Bezug als Länge und Breite gelesen wurde.

## E-315 TIFF wird verschachtelt abgelegt, Vorschau und Worker lesen dieselbe Datei

07.12.2026. Beim Neuschreiben eines TIFF bestimmen Farbmodell, Kanalzahl und Anordnung der Seite die neue Datei. Getrennt gespeicherte Kanäle werden verschachtelt abgelegt, Farbmodell, Palette und Zusatzkanäle bleiben. Die Vorschau entsteht aus der neu geschriebenen Datei. Paletten, CMYK und invertierte Graustufen rechnet die Vorschau wie der Bildlader des Workers in RGB um.

Begründung: Das Farbmodell wurde aus der letzten Dimension der Daten abgeleitet. Bei getrennt gespeicherten Kanälen ist das die Bildbreite, die Datei wurde als Graustufen abgelegt, während die Vorschau aus der Datei vor dem Neuschreiben farbig blieb. Verschachtelte Kanäle liest jeder Leser gleich. Bei 16-Bit-TIFF streckt die Vorschau weiter den Wertebereich, der Worker liest über Pillow die oberen 8 Bit. Das bleibt als Grenze in `docs/zaehlung.md` stehen, weil eine gleiche Streckung im Worker eine eigene TIFF-Bibliothek im Analysepaket bräuchte.

## E-316 Eine Auswahl aktueller Markierungen für Foto, Karte und Export

07.12.2026. `feldblick.analysis.detections.in_current_analysis` bestimmt, welche Markierungen zum aktuellen Stand eines Fotos gehören. Das sind Markierungen aus dem Auftrag der aktuellen Zählung ihres Objektsatzes, von Fachleuten ergänzte und ohne Auftrag angelegte. Fotoansicht, Karte der Erhebung und Erhebungsexport verwenden diese Bedingung, verworfene Markierungen fallen zusätzlich weg. Erkennungen von Personen und Kennzeichen für die Leseansicht haben keine Zählung und erscheinen damit nicht im Export.

Begründung: Die Fotoansicht wählte schon die aktuelle Analyse, Karte und Export lasen alle Markierungen des Fotos. Nach einer zweiten Kronenanalyse standen Kronen doppelt auf der Karte und im Export. Eine gemeinsame Bedingung hält die drei Ansichten gleich. Personen und Kennzeichen werden nur gesucht, um sie in der Leseansicht unkenntlich zu machen. Als Forschungsdaten taugen sie nicht, und im Export würden sie zeigen, wo Menschen fotografiert wurden.

## E-317 Eine Regel für Zellen in allen CSV-Dateien

07.12.2026. `feldblick.spreadsheet.cell` schreibt jede Zelle der CSV-Dateien im Export, im Protokoll (`audit.csv`) und bei den schwierigen Fällen. Leere Werte werden leer, Zahlen und Wahrheitswerte bleiben unverändert, Listen und Objekte werden zu kompaktem JSON, Zeitpunkte zu ISO 8601. Ein Text, der mit `=`, `+`, `-`, `@`, Tabulator oder Wagenrücklauf beginnt, erhält ein Apostroph davor. Die tabulatorgetrennten Dateien des Darwin Core Archive bleiben unverändert.

Begründung: Wer eine CSV-Datei in einem Tabellenprogramm öffnet, soll jeden Text so sehen, wie er eingegeben wurde, ohne dass das Programm etwas daraus berechnet. Das Apostroph ist die übliche Form, einen Text als Text zu kennzeichnen. Beim Einlesen mit einem CSV-Leser bleibt es sichtbar. Die Regel prüft den Typ und nicht den Inhalt. Eine Koordinate von -3,5 bleibt eine Zahl, der Text `-3,5` als Dateiname wird Text. Die schwierigen Fälle hatten eine eigene Behandlung, die nun alle Dateien teilen, damit eine Änderung an einer Stelle alle trifft. Das Darwin Core Archive ist für den Import in GBIF und IPT bestimmt. Dort würde ein Apostroph den Wert verfälschen, und diese Dateien öffnet niemand als Tabelle mit Formeln.

## E-318 Ortszeit im Export, jede Datei einmal im Archiv, keine Reste

07.12.2026. Zeitpunkte stehen in allen Exportformaten in der Ortszeit der Instanz mit Versatz. Tage für Ereignisse, Bestimmungen und Messungen im Darwin Core Archive gelten in derselben Ortszeit, ebenso das Aufnahmedatum in der Leseansicht einer Freigabe. Die Zeilenzahl in Manifest und Schnittstelle zählt geschriebene Datensätze. Haben mehrere Fotos dieselbe abgelegte Datei, steht sie einmal im Archiv, die Anzahl `fotos` nennt weiter die Fotos mit Datei. Ein abgebrochener Bau löscht sein `.teil`, die Aufbewahrung löscht auch alte `.teil`.

Begründung: Darwin Core erwartet `eventDate` nach ISO 8601 mit Ortszeit. In UTC fiel eine Aufnahme um 0:30 Uhr Sommerzeit auf den Vortag, und Erhebungszeitraum und Probeflächentag passten nicht zur Feldnotiz. Die Instanz hat eine Zeitzone für alle Anzeigen, dieselbe gilt nun im Export. Gleiche Dateien entstehen, weil die Bereinigung Metadaten entfernt, sodass zwei Uploads mit verschiedenem Urheber dieselbe abgelegte Datei haben können. Ein doppelter Name im ZIP brach Entpackprogramme und die Prüfsummen im Manifest. Die Anzahl der Fotos bleibt, weil beide Zeilen in `fotos.csv` stehen und auf die Datei verweisen.

## E-319 Endpunkte nach der Adresse einstufen, die beim Verbinden gilt

07.12.2026. Die Einstufung von Endpunkten liest den Host so, wie Programme ihn beim Verbinden auslegen. IPv4-Adressen zählen in jeder Schreibweise, mit ein bis vier Teilen, dezimal, hexadezimal mit `0x` und oktal mit führender Null, auch als einzelne Zahl ohne Punkte und verkürzt wie `127.1`. Namen außerhalb von ASCII werden nach IDNA umgesetzt, bevor sie eingestuft werden. Ein Dienstname ohne Punkt aus Buchstaben, Ziffern, Bindestrich und Unterstrich ist lokal, solange er nicht oder nur auf private Adressen auflöst. Löst er auf eine öffentliche Adresse auf, ist er extern. Ein Host, dessen letzter Teil eine Zahl ist, ohne eine gültige Adresse zu ergeben, und ein Host mit anderen Zeichen gilt als extern. Die übrigen Regeln aus E-008 bleiben.

Begründung: Maßgeblich soll sein, wohin die Verbindung geht. Ein Dienstname ohne Punkt kann über die Suchdomänen des Rechners auf einen öffentlichen Host zeigen, deshalb wird er aufgelöst. Nicht auflösbar bleibt er lokal, weil der Dienst im Compose-Netz beim Start der Anwendung noch fehlen kann und ein Name ohne Punkt ohne Suchdomäne nichts außerhalb erreicht. Alles, was sich nicht eindeutig lesen lässt, fällt nach E-008 zur sicheren Seite.

## E-320 Geheimnisse gehen nie über die Befehlszeile

07.12.2026. `deploy/modelle-laden.sh` gibt `HF_TOKEN` als Kopfzeile über die Standardeingabe an curl (`-H @-`). `deploy/probe.sh` legt Sitzung und CSRF-Token nach der Anmeldung in einer Datei nur für den Benutzer im Ordner der Probe ab und übergibt sie mit `-H @Datei`. `tools/sicherheit/ausgaben.py` meldet in Skripten, Compose-Dateien, Workflows und Anleitungen Kopfzeilen für Authorization, Cookie, CSRF-Token und API-Schlüssel mit Wert aus einer Variable und `curl -u` mit Variable. `tools/modelle/sperre_schreiben.py --abgleich` schreibt die Sperre nur, wenn alle Prüfsummen mit Hugging Face übereinstimmen, sonst endet es mit 1 und lässt die bisherige Sperre stehen.

Begründung: Die Befehlszeile eines Prozesses kann jede Person auf dem Rechner lesen, die Umgebung und Dateien mit engen Rechten nicht. `printf` ist in bash eingebaut und startet keinen eigenen Prozess. Die Prüfung in `ausgaben.py` hält die Regel für neue Skripte fest. Die Beispiele der Entwicklerseite zeigen weiter `-H "X-API-Key: …"`, weil sie für den eigenen Rechner gedacht sind und dort leicht lesbar bleiben sollen. Eine Sperre aus einem Abgleich mit Abweichung hätte die abweichende lokale Datei als gültig festgeschrieben.

## E-321 Fotofrist mit Ergebnisdateien, Dateien erst nach dem Festschreiben

07.12.2026. Die Fotofrist erfasst vor dem Löschen eines Stapels von Fotos die Aufträge dieser Fotos und die Dateien gemeinsamer Projektionen in deren Ergebnisordnern. Danach löscht sie die Datensätze, schreibt sie fest und entfernt erst dann Originale, abgeleitete Dateien und Ergebnisordner. Eine Datei, auf die eine gemeinsame Projektion der Erhebung verweist, bleibt im Ordner, bis die Projektion gelöscht ist. Die Suche nach verwaisten Dateien prüft zusätzlich jeden Ergebnisordner, der älter als ein Tag ist und dessen Name eine Auftragskennung ohne Auftrag ist, mit derselben Ausnahme. Die Zahl steht als `orphan_results` im Protokoll des Laufs.

Begründung: Fotos verschwanden mit ihren Aufträgen, die Ordner unter `ergebnisse/` mit Karten der Struktur, Clusterkarten und Kacheln blieben, obwohl die Frist alle Ergebnisse umfassen soll. Dateien vor dem Festschreiben zu löschen, hätte bei einem Fehler Datensätze ohne Dateien hinterlassen. Umgekehrt bleibt bei einem Fehler nach dem Festschreiben nur eine Datei ohne Datensatz, und die findet der nächste Lauf. Eine Projektion überdauert ihr Quellfoto, weil weitere Fotos der Erhebung mit ihr gerechnet werden, deshalb bleibt ihre Datei. Der Abstand von einem Tag schützt Ordner, deren Auftrag gerade angelegt wird.

## E-322 Zurückgestellte Aufträge und wartende Webhook-Zustellungen

07.12.2026. Eine Aufgabe des App-Workers kann `feldblick.worker.Deferred` mit Pause und Grund auslösen. `jobs.queue.postpone` gibt den Auftrag dann in die Warteschlange zurück, ohne den Versuch zu zählen. Webhook-Zustellungen nutzen das, solange der Dienst `webhooks` abgeschaltet ist oder die Instanz offline arbeitet, mit 15 Minuten Pause und dem Fehler `dienst_abgeschaltet` an der Zustellung. Nach sieben Tagen ab Anlage der Zustellung endet der Auftrag als gescheitert mit `webhook_verworfen`, die Zustellung trägt `verworfen_dienst_abgeschaltet`. Ein ungültiges Ergebnis zählt nur dann als gescheiterter Versuch, wenn es den Worker nennt, dem der Auftrag gerade zugeteilt ist. Sonst antwortet der Server mit 422 und lässt den Auftrag unverändert.

Begründung: Ein abgeschalteter Dienst ist kein Fehler des Empfängers. Bisher verbrauchte die Zustellung ihre fünf Versuche in wenigen Minuten und war danach verloren, obwohl die Anleitung ein Warten beschreibt. Ohne Grenze würden Zustellungen einer dauerhaft offline betriebenen Instanz endlos geprüft und nach Monaten auf einmal gesendet. Sieben Tage decken Wartung und vorübergehendes Abschalten ab und liegen unter der Frist für Protokolle, sodass der Grund sichtbar bleibt. Die Pause von 15 Minuten hält die Last durch wartende Zustellungen gering. Ein Ergebnis ohne gültiges Schema lässt sich keinem Worker sicher zuordnen. Ein verspäteter Worker darf den Versuch eines anderen nicht beenden.

## E-323 Warteschlange des Feldmodus je Konto, Verwerfen auch während des Sendens

07.12.2026. Die Warteschlange des Feldmodus liest, zeigt, sendet und verwirft nur Aufnahmen des Kontos, das gerade gilt. Das ist das angemeldete Konto oder ohne Antwort zur Sitzung das zuletzt angemeldete aus dem lokalen Speicher. Aufnahmen anderer Konten bleiben unverändert in IndexedDB und erscheinen erst wieder, wenn ihr Konto angemeldet ist. Abmelden entfernt das gemerkte Konto. Ohne Verbindung und ohne gemerktes Konto ist der Auslöser gesperrt. Verwerfen ist möglich, solange die Datei übertragen wird, und bricht die Übertragung dann ab, auch in einem anderen Fenster über einen `BroadcastChannel`. Nach vollständiger Übertragung steht Verwerfen bis zur Antwort des Servers nicht bereit. Vor jedem Upload liest der Lauf die Aufnahme aus IndexedDB, und jede Änderung schreibt nur, wenn die Aufnahme in derselben Transaktion noch vorhanden ist. Verlassen der Seite und ein Kontowechsel beenden den Lauf und brechen seine Übertragung ab. Eine gescheiterte Prüfung der Sitzung stellt fällige Aufnahmen wie einen abgebrochenen Upload zurück, eine gültige hebt den Hinweis auf eine nötige Anmeldung auf.

Begründung: Auf gemeinsam genutzten Geräten darf ein zweites Konto Fotos des ersten weder sehen noch löschen, und die Fotos dürfen beim Wechsel nicht verloren gehen. Eine Ablage je Konto hätte dasselbe erreicht, aber vorhandene Aufnahmen hätten umziehen müssen. Wer eine Aufnahme verwirft, etwa weil eine Person darauf zu sehen ist, erwartet, dass sie nie beim Server ankommt. Solange die Datei nicht vollständig übertragen ist, legt der Server kein Foto an, der Abbruch genügt. Danach lässt sich der Ausgang nicht mehr vom Gerät aus verhindern, deshalb steht Verwerfen in dieser kurzen Phase nicht bereit, statt eine Wirkung vorzutäuschen. Ein Rückruf beim Server für schon angenommene Fotos wäre eine neue Schnittstelle zum Löschen und bleibt außen vor. Zwischen der vollständigen Übertragung im Browser und der Meldung darüber an die Seite liegen nur Millisekunden, in denen ein Klick die Übertragung nicht mehr aufhält. Der Lauf endet mit der Seite, damit eine verworfene Aufnahme weder hochgeladen noch wieder in IndexedDB geschrieben wird.

## E-324 Ausschnitte je Cluster lösen sich nur je Cluster ab und bleiben ohne Vorwissen

07.12.2026. Eine Artbestimmung löst nur die frühere Bestimmung desselben Ausschnitts für denselben Cluster desselben Strukturergebnisses ab. Bestimmungen ganzer Fotos und frei gezogener Ausschnitte lösen nur Bestimmungen ohne Cluster ab. Startet die Aufgabe `composition` für ein neues Strukturergebnis, gelten alle Ausschnitte früherer Ergebnisse des Fotos nicht mehr. Der Auftrag für das Vorwissen eines Projekts wählt keine Ausschnitte für Cluster aus. Trifft der Auftrag doch auf einen Ausschnitt, dessen Bestimmung Vorwissen oder Prüfgründe trägt, gilt wieder die Bestimmung aus dem Bild allein, und die Vorschläge des Clusters werden neu berechnet. Die Migration 0010 legt dafür einmal je betroffener Bestimmung einen solchen Auftrag an. Die Karte einer Erhebung zählt Ausschnitte für Cluster wie die Prüfliste nicht als unsicher.

Begründung: Die Quadrate zweier Cluster dürfen gleich sein, wenn beide im Quadrat die Hälfte haben. Strengere Regeln für die Auswahl der Quadrate ließen gerade in zerklüfteten Wiesen Cluster ohne Ausschnitt. Die Ablösung allein nach Foto und Quadrat nahm einem Cluster deshalb Ausschnitte, und seine Vorschläge hingen von der Reihenfolge der Ergebnisse ab. Bisher löste ein neues Strukturergebnis die Ausschnitte des früheren nur ab, wenn zufällig dasselbe Quadrat gewählt wurde. Die ausdrückliche Regel ersetzt diesen Zufall. Die Rechnung aus dem Bild allein braucht Kalibrierung und Schwellen der Instanz. Sie läuft deshalb im App-Worker und nicht in der Migration, und eine wiederholte Migration legt keinen zweiten Auftrag an.

## E-325 Satzprüfung der Beschreibung liest Zahlen in Worten und mit Einheit

07.12.2026. Die Satzprüfung liest je Sprache Ziffern auch mit direkt folgender Einheit wie „250m“ oder „95-Prozent-Intervall“ und Zahlen in Worten bis tausend, deutsch in einem Wort wie „einundzwanzig“ oder „zweihundertfünf“, englisch auch über mehrere Wörter wie „twenty-one“ oder „two hundred and five“. „Ein“, „eine“ und „one“ allein zählen nicht als Zahl. Eine Rundung auf die geschriebenen Stellen gilt als gleich, eine Null ist nur durch eine Null belegt. Mal oder durch 100 gilt nur zwischen einer Prozentangabe und einem Anteil: Steht im Satz „Prozent“, „%“ oder „percent“ hinter der Zahl, darf der Beleg einen Anteil zwischen 0 und 1 tragen. Ein Anteil mit Nachkommastellen im Satz darf einer Prozentangabe im Beleg entsprechen. „Hälfte“, „Drittel“ und „half“ gelten als 50 und 33 Prozent. `vorschlag_als_tatsache` prüft gegen alle nur vorgeschlagenen Taxa des Pakets und erkennt neben dem wissenschaftlichen auch den deutschen und englischen Namen, die das Paket für vorgeschlagene Taxa als `vorgeschlagene_trivialnamen` speichert. Fundmeldungen eines nur vorgeschlagenen Taxons heißen im Paket „Fundmeldungen des nur vorgeschlagenen Taxons …“. Als Schutzbegriffe zählen zusätzlich „geschützt“, „Schutzstatus“ und „unter Schutz“. Der Prüfbericht trägt `pruefung: 2`. Gespeicherte Beschreibungen behalten ihren Bericht der Fassung 1.

Begründung: Die Beschreibung darf keine Zahl enthalten, die nicht im Beleg steht, gleich in welcher Schreibweise. Mal 100 nur bei einer ausdrücklichen Prozentangabe zu rechnen, hält die übliche Schreibweise von Anteilen als Prozent zulässig, ohne andere Größenordnungen gelten zu lassen. Eine Null zu runden hätte kleine Zahlen als Beleg für „keine“ gelten lassen. „Ein“ als Zahl zu lesen, hätte fast jeden deutschen Satz beanstandet. Ob ein Taxon nur vorgeschlagen ist, hängt am Taxon und nicht am Beleg, den ein Satz nennt, und nicht an der Schreibweise des Namens. Der Satz `belegpakete` bleibt unverändert, weil seine Pakete fest gespeichert sind. Er wird mit der neuen Prüfung auf der CPU neu gemessen, der frühere Lauf bleibt als Verlauf abgelegt.

## E-326 Geometrien in zwei Dimensionen, Handzuordnung in der Schnittmenge, Kennzahlen über die ganze Erhebung

07.12.2026. Positionen in GeoJSON von Probeflächen von Hand, aus dem Import und von Gebieten einer Erhebung behalten an der Schnittstelle nur Länge und Breite. Eine Höhe oder weitere Werte fallen weg, jede Position braucht zwei endliche Zahlen. Prüfung, Fläche und Speicherung nutzen diese Fassung. Schutzgebiete aus dem Dienst des BfN werden ebenfalls zweidimensional gespeichert. Eine Zuordnung von Hand gilt, wenn die gewählte Fläche dem Aufnahmeort so nah ist wie die nächste Fläche im Puffer, in der Schnittmenge zweier Flächen also jede von beiden. Sonst steht eine Abweichung beim Foto. Der Hinweis nennt die nächste Fläche und sagt, ob der Ort in ihr liegt oder nur am nächsten an ihr. `GET /api/v1/surveys/{id}` nennt frühesten und spätesten Aufnahmezeitpunkt und die Kameramodelle aller Fotos der Erhebung (`captured_from`, `captured_to`, `cameras`). `GET /api/v1/photos/{id}/neighbors` nennt die Stelle des Fotos, die Zahl der Fotos der Erhebung und das Foto davor und danach in der Reihenfolge der Fotoliste. Erhebungsseite und Fotoseite laden dafür keine Fotoliste mehr.

Begründung: Eine Höhe trägt zur Probefläche nichts bei, die Spalten sind zweidimensional, und GPS-Geräte und GIS-Programme schreiben sie oft mit. Sie an der Grenze wegzulassen, statt die Datei abzulehnen, nimmt solche Dateien ohne Nacharbeit an. Die Antwort zeigt die gespeicherte Fassung. Liegt der Ort in zwei Flächen, ist keine der beiden Wahlen falsch. Kennzahlen aus einer Seite der Fotoliste hängen an der Seitengröße. Eine Abfrage über alle Fotos der Erhebung ist in der Datenbank günstiger als das Laden aller Seiten mit vollständigen Fotodatensätzen. Die Kameras stehen alphabetisch und ungekürzt, auch wenn es viele sind.

## E-327 GPU-Kosten nach Überschneidung mit Monat und Tag

07.12.2026. Das Monatsbudget rechnet jede Sitzung, deren Laufzeit den Kalendermonat in Europe/Berlin schneidet, mit der Dauer der Überschneidung bis zum Abrechnungszeitpunkt und dem an der Sitzung gespeicherten Stundenpreis. Eine laufende Sitzung zählt bis jetzt, eine beendete bis zu ihrer Stoppanforderung. Startfreigabe, Prüfung im Betrieb und Anzeige nutzen dieselbe Rechnung (`controller.cost_between`). Die Kosten je Monat in `GET /api/v1/operations/gpu/costs` teilen eine Sitzung über den Monatswechsel auf beide Monate auf, Stunden ebenso. Der Verlauf der Betriebsseite ordnet jede Sitzung dem Tag ihres Starts in Europe/Berlin zu, unabhängig von der Zeitzone des Browsers.

Begründung: Rechnet man eine Sitzung nur dem Monat ihres Starts zu, beginnt ein neuer Monat mit freiem Budget, obwohl die laufende Sitzung weiter Kosten verursacht. Der gespeicherte Stundenpreis hält frühere Sitzungen unverändert, wenn der Preis in der Konfiguration später wechselt. Im Verlauf bleibt die Sitzung ganz am Tag ihres Starts, weil die Tagesbalken Sitzungen zählen und eine Teilung über Mitternacht die Zahl der Sitzungen verfälschen würde. Die Grenze des Tages folgt derselben Zeitzone wie das Budget.

## E-328 Grenzen für jede Zahl der Schnittstelle

07.12.2026. Jede Ganz- und Gleitkommazahl einer Anfrage hat eine Unter- und eine Obergrenze, ein Test über die OpenAPI-Beschreibung hält das fest. Kennungen wie `taxon_id`, `taxon_key`, `gbif_key` und der Zeiger `before` des Protokolls reichen bis 2^53 − 1, Nummern wie der Index eines Clusters bis 2^31 − 1, Pixelkoordinaten liegen zwischen −(2^31 − 1) und 2^31 − 1, die Gesamtfläche einer Erhebung über 0 und bis 10^12 m², `patch_fraction` der Strukturanalyse über 0 und bis 1, die Prüfung auf 0,05 oder 0,10 bleibt. Eine Middleware (`feldblick.server.inputs`) prüft jeden JSON-Inhalt an `/api/v1/` auf unendliche und undefinierte Zahlen und antwortet mit 422 `eingabe_ungueltig` und den Pfaden der Felder, etwa `protocol.temperatur`. Wie die Schnittstelle selbst liest sie Inhalte mit JSON-Inhaltstyp und solche ohne Inhaltstyp. Die freien Angaben im Protokoll einer Erhebung bleiben ohne festen Bereich. Die Liste sensibler Taxa nimmt GBIF-Schlüssel nur aus den ASCII-Ziffern 0 bis 9 und zwischen 1 und 2^53 − 1 an. Das SVG-Logo darf höchstens 100 Ebenen tief verschachtelt sein, die Prüfung zählt die Tiefe ohne Rekursion, Breite und Höhe dürfen beide Nachkommastellen haben. Die Migration 0011 leert Gesamtflächen, die keine endliche Zahl sind.

Begründung: Die Grenze für Kennungen liegt bei 2^53 − 1 und nicht bei der Grenze von BIGINT, weil die OpenAPI-Beschreibung Grenzen im Inhalt als Gleitkommazahl schreibt. 2^63 − 1 erschiene dort als 2^63, und Programme in JavaScript lesen größere Ganzzahlen ohnehin nicht genau. Alle Kennungen der Instanz liegen weit darunter. Pydantic lehnt Unendlich nur ab, wenn beide Grenzen gesetzt sind. Eine Prüfung vor der Fachlogik deckt auch Felder ohne festes Schema ab, etwa GeoJSON und das Protokoll, das als JSONB keine unendlichen Werte speichern kann. Zahlen ohne Grenze an einzelnen Feldern nachzurüsten, hätte neue Felder wieder ungeschützt gelassen. Gesamtflächen über 10^12 m² übersteigen jede Landfläche eines Staates, gespeicherte endliche Werte bleiben unverändert. Eine Tiefe von 100 Ebenen reicht für jedes Logo, die Rekursion der Bereinigung und des Schreibens bleibt damit weit unter der Grenze von Python.

## E-329 Rückfall der Texte, Kalendertage und Stellen der Achse

07.12.2026. Fehlt ein Text in der gewählten Sprache, zeigt die Oberfläche den Text der anderen Sprache und zuletzt den Schlüssel, nie „undefined“. Anzeigen mit eigenem Rückfall, etwa Dateinamen in der Exportliste, zeigen diesen. Fehlerklassen, Annahmen der Dichte und Ortsquellen, die der Server setzt, haben Texte in beiden Sprachen. Ein reines Datum der Form `JJJJ-MM-TT` liest die Oberfläche als Kalendertag in Ortszeit, Zeitpunkte mit Uhrzeit bleiben Zeitpunkte. Der Filter „bis“ des Protokolls endet um Mitternacht des folgenden Kalendertags in Ortszeit. Die Enden der Achse eines Intervalls tragen so viele Nachkommastellen wie der Schritt der Achse. Eine Zeile mit senkrechtem Strich ohne Tabellenkopf ist in Datenblättern Teil eines Absatzes. Beim Gebiet zählen die Eckpunkte der äußeren Ringe aller Polygone.

Begründung: Die andere Sprache ist für Nutzende verständlicher als ein technischer Schlüssel, der Schlüssel ist besser als ein leerer oder falscher Text. Datumsangaben ohne Uhrzeit wie Beginn und Ende einer Erhebung meinen einen Tag und keinen Zeitpunkt in UTC. Ein Tag hat an der Zeitumstellung 23 oder 25 Stunden, deshalb rechnet der Filter in Kalendertagen und nicht in Millisekunden. Die Tests der Oberfläche prüfen Datum und Filter in mehreren Zeitzonen innerhalb eines Laufs, unabhängig von der Zeitzone des Rechners.

## E-330 Abhängigkeiten zu 0.1.1

07.12.2026. Übernommen sind uv_build ab 0.11 und vor 0.14 für alle Pakete, cryptography 51.0.1, pip-licenses 6.0.1, transformers 5.25.1 im Analysepaket, die kleinen Fassungen der Oberfläche (lucide-react 1.88, @playwright/test 1.65.2, user-event 14.6.14, plugin-react 6.3.1, vite 8.4.1) und das Abbild `mcr.microsoft.com/playwright:v1.65.2-noble` für die End-to-End-Tests. Jede Übernahme ist ein eigener Commit mit Sperrdatei, Lizenzliste und SBOM. Bei cryptography und pip-licenses gilt die jeweils neueste Fehlerbehebungsfassung der vorgeschlagenen Hauptversion. Nicht übernommen sind TypeScript 7 und PostGIS 18. Dependabot schlägt keine neue Hauptversion von `postgis/postgis` mehr vor.

Begründung: Die Typprüfung läuft mit TypeScript 7, die Prüfung mit ESLint bricht aber ab, weil typescript-eslint 8.74 TypeScript 7 nicht unterstützt. Die Oberfläche bleibt bei TypeScript 6.0.3, bis typescript-eslint die Fassung trägt. Die Technik legt PostgreSQL 16 fest, PostGIS 18 bringt PostgreSQL 18 mit und verlangt beim Wechsel eine Migration des Datenverzeichnisses. @playwright/test und das Abbild der End-to-End-Tests brauchen dieselbe Fassung, deshalb kommen beide in einem Commit. Bei transformers gilt die vorgeschlagene Fassung 5.25.1 und nicht die inzwischen erschienene 5.26, weil die Messungen auf der CPU mit der Reihe 5.25 entstanden sind.

## E-331 Aufnahmezeiten außerhalb von 1800 bis 2999

07.12.2026. Eine Aufnahmezeit aus EXIF mit einem Jahr vor 1800 oder nach 2999 gilt als fehlend. Das Foto wird angenommen, `captured_at` bleibt leer.

Begründung: Zeiten am Rand des Datumsbereichs von Python lassen sich nicht in jede Zeitzone umrechnen. Eine solche Zeit brach bisher die Speicherung ab, mit ihr alle Dateien desselben Uploads. Kein Foto entsteht vor 1800 oder nach 2999, der Bereich lässt aber Kameras mit falsch gestellter Uhr gelten, deren Zeit sich später berichtigen lässt.

## E-332 TIFF mit mehr als 8 Bit je Kanal

07.12.2026. Ein TIFF mit mehr als 8 Bit je Kanal oder mit Gleitkommazahlen wird beim Speichern zu RGB mit 8 Bit umgerechnet, wie für die Vorschau zwischen dem 1. und 99. Perzentil gestreckt. Georeferenz und Farbmodell RGB bleiben, Zusatzkanäle entfallen. TIFFs mit 8 Bit bleiben unverändert wie in E-315.

Begründung: Der Analyse-Worker liest Bilder mit Pillow und 8 Bit je Kanal. Pillow schneidet 16-Bit-Graustufen ab und liest Gleitkommazahlen nicht. Vorschau und Analyse sahen so verschiedene Bilder, Bilder mit Gleitkommazahlen ließen sich nicht auswerten. Die Umrechnung an einer Stelle macht beide gleich, ohne die Umrechnung im Worker ein zweites Mal zu pflegen. Die feinere Abstufung des hochgeladenen Bildes geht dabei verloren. Die Auswertung braucht sie nicht, und wer sie behalten will, bewahrt die Datei außerhalb von Feldblick auf. Damit entfällt die Grenze für 16-Bit-TIFF aus E-315.

## E-333 Nur die Bearbeitung, der ein Idempotenzschlüssel gehört, schließt ihn ab

07.12.2026. Eine Bearbeitung mit `Idempotency-Key` merkt sich den Zeitpunkt, zu dem sie den Eintrag angelegt oder übernommen hat. Am Ende speichert sie ihre Antwort oder gibt den Schlüssel frei nur, wenn der Eintrag noch läuft und diesen Zeitpunkt trägt. Hat eine Wiederholung den Eintrag nach 15 Minuten übernommen (E-304), bleibt deren Ergebnis gespeichert, auch wenn die erste Bearbeitung später endet.

Begründung: Sonst könnte eine sehr langsame erste Anfrage die gespeicherte Antwort der Wiederholung ersetzen oder den Schlüssel freigeben, und ein dritter Versuch würde erneut bearbeitet. Der Zeitpunkt steht schon in `created_at`, eine weitere Spalte und eine Migration sind nicht nötig. Die Zeile wird beim Abschluss gesperrt, eine gleichzeitige Übernahme wartet so auf das Ergebnis.

## E-334 „geschützt“ als Schutzbegriff nur als eigenes Wort

07.12.2026. Die Satzprüfung der Beschreibung zählt „geschützt“ und „ungeschützt“ als Schutzbegriff, Wörter zur Lage wie „windgeschützt“ oder „frostgeschützt“ nicht. Die übrigen Begriffe aus E-325 bleiben. Der Prüfbericht trägt weiter `pruefung: 2`. Die englische Fassung des Eintrags zu Fundmeldungen eines nur vorgeschlagenen Taxons lautet „occurrence records of … , which is only suggested,“.

Begründung: Eine Lage im Windschatten ist eine Beobachtung und keine Aussage zum Schutzstatus, die Prüfung hätte solche Sätze ohne Grund entfernt. Der Lauf `beschreibung-belegpakete-cpu-3` mit dieser Fassung ergibt dieselben Kennzahlen wie die Läufe davor (E-338). Die frühere englische Fassung ließ sich als „das einzige vorgeschlagene Taxon“ lesen.

## E-335 Der Feldmodus merkt sich jedes bestätigte Konto

07.12.2026. Das Konto des Feldmodus (E-323) wird bei jeder Anmeldung und bei jeder Antwort des Servers zur Sitzung gemerkt, nicht nur beim Öffnen des Feldmodus mit Verbindung.

Begründung: Ohne Verbindung soll immer das Konto gelten, das zuletzt angemeldet war, gleich über welche Seite die Anmeldung lief.

## E-336 Wartende Zustellungen von Webhooks

07.12.2026. Eine Zustellung, die bei abgeschaltetem Dienst Webhooks wartet (E-322), erscheint in der Tabelle der Zustellungen als „wartet“ mit dem Grund in Worten, eine nach sieben Tagen verworfene als „verworfen“. Die Seite fragt wartende Zustellungen nicht alle drei Sekunden neu ab.

Begründung: Das Warten ist kein Fehler des Empfängers. Als „nicht angenommen“ mit dem rohen Code hätte die Tabelle zur Prüfung des Empfängers verleitet. Der Dienst prüft eine wartende Zustellung nur alle 15 Minuten, eine schnellere Abfrage der Seite zeigt nichts Neues.

## E-337 Nachtrag zu E-330

07.12.2026. lucide-react ist als 1.88.0 übernommen, der beim Update neuesten kleinen Fassung, und nicht als die vorgeschlagene 1.87.0.

Begründung: Wie bei cryptography und pip-licenses gilt die neueste Fassung der vorgeschlagenen Reihe. Die Symbole der Oberfläche sind in beiden Fassungen vorhanden.

## E-338 Beschreibung mit Version 0.1.1 neu gemessen, Lauf nennt die Fassung der Prüfung

07.12.2026. Der Beschreibungslauf auf den 32 Belegpaketen läuft mit Version 0.1.1 erneut und liegt als `docs/validierung/laeufe/beschreibung-belegpakete-cpu-3` ab. Messbericht und Reifegrad verweisen auf diesen Lauf. Die Läufe `cpu-1` mit 0.1.0 und `cpu-2` aus der Entwicklung zwischen 0.1.0 und 0.1.1 bleiben abgelegt. Kennzahlen und Bericht eines Beschreibungslaufs nennen ab 0.1.1 unter `pruefung` die Fassungen der Satzprüfung, mit denen die Pakete geprüft wurden.

Begründung: Welche Fassung der Satzprüfung ein Lauf verwendet hat, soll aus seinen abgelegten Dateien hervorgehen. Die Dateien von `cpu-2` nennen nur die Paketversion ihres Stands, 0.1.0, und keine Fassung der Prüfung, und E-334 änderte die Prüfung danach noch einmal. Der neue Lauf nennt Version 0.1.1 und Fassung 2. Kennzahlen, Zahl der beanstandeten Sätze und Befunde sind dieselben wie in `cpu-1` und `cpu-2`. Die Laufzeit ist mit 100 Sekunden im Median höher, weil parallel zwei Testläufe rechneten.

## E-339 Anmeldeseite füllt genau das Fenster

08.12.2026. Die Anmeldeseite ist genau so hoch wie das Fenster und rollt als Ganzes nie. Das Hinweisband belegt die erste Zeile, darunter teilen sich Zeichnung und Formular die übrige Höhe. Die Zeichnung des Stichprobenplans passt sich der Höhe an, der Erklärtext darunter bleibt sichtbar. Reicht die Höhe für das Formular nicht, rollt nur seine Spalte. Unter 1024 Pixeln Breite und unter 480 Pixeln Höhe steht das Formular allein. Marke und Formular sind höchstens 400 Pixel breit und sitzen in der Mitte der Spalte.

Begründung: Mit einer Mindesthöhe statt einer festen Höhe wuchs die Zeile mit der Zeichnung, die sich nach der Breite der Spalte richtete. Ab etwa 1280 Pixeln Breite war die Zeichnung höher als das Fenster, unten abgeschnitten, und der Erklärtext lag außerhalb. Die Grenze von 480 Pixeln Höhe lässt der Zeichnung neben Rändern und Erklärtext mindestens 200 Pixel, darunter wäre sie nicht mehr als Plan zu erkennen. Zwischen 720 und 1023 Pixeln Breite blieb für die Zeichnung zu wenig Platz neben dem Formular. Die übrigen Seiten rollen als Dokument und enthalten keine Fläche, die mit der Zeile wächst. Sie bleiben unverändert.

## E-340 Karte erklärt Ausschnitte außerhalb des Gebiets der Grundkarte

08.12.2026. Jede Grundkarte hat ein Gebiet, das sie abdeckt. `BASEMAP_COVERAGE` nennt es als `deutschland`, `welt`, als Rechteck `West,Süd,Ost,Nord` oder als GeoJSON-Datei mit einem Polygon. Ohne Angabe gilt für basemap.de der mitgelieferte Umriss Deutschlands und für jede andere Grundkarte keine Grenze. Die Oberfläche liest das Gebiet über `GET /api/v1/interface/basemap-coverage` und prüft bei jeder Bewegung der Karte, ob der Ausschnitt ganz darin liegt. Liegt er ganz oder teilweise außerhalb, steht oben in der Karte ein ruhiger Hinweis, für basemap.de „Die Grundkarte basemap.de deckt nur Deutschland ab.“, in beiden Sprachen. Der Umriss stammt aus den Verwaltungsgebieten 1:250 000 des BKG (dl-de/by-2-0), ist vereinigt, um 400 m vereinfacht und umfasst rund 1400 Punkte (`tools/grundkarte/abdeckung.py`).

Begründung: Außerhalb Deutschlands liefert basemap.de keine Kacheln. Die Karte zeigte Gebiet und Punkte vor einer leeren grauen Fläche, ohne jede Erklärung, und das sah nach einem Fehler aus. Ein Rechteck um Deutschland hätte Luxemburg, Zürich, Salzburg, Prag und den Süden Dänemarks als abgedeckt gemeldet, deshalb der Umriss. Mit 400 m Toleranz bleibt er unter 25 KB, und die Prüfung im Browser kostet bei jeder Bewegung weit unter einer Millisekunde. Fehlende Kacheln außerhalb des Gebiets zählen nicht mehr als Störung der Grundkarte, weil der Hinweis sie erklärt.

## E-341 Zweite Grundkarte basemap.world als eigener Dienst, voreingestellt aus

08.12.2026. Für Ausschnitte, die nicht ganz im Gebiet der ersten Grundkarte liegen, gibt es eine zweite Grundkarte. Voreingestellt ist basemap.world des BKG als Vektorkarte (`BASEMAP_WORLD_URL`). Sie ist ein eigener Dienst `basemap_world`, steht mit Zweck, gesendeten Angaben und Lizenz im Systemstatus und ist anders als alle übrigen Dienste nicht in der Voreinstellung von `EXTERNAL_SERVICES` enthalten. Erst mit der Freigabe nennt die Schnittstelle der Oberfläche ihre Adresse, und erst dann erlaubt die Content Security Policy ihre Herkunft. Die Administration schaltet sie wie jeden Dienst zur Laufzeit ab und an, der Offline-Betrieb sperrt sie. Die Karte lädt sie nur außerhalb des Gebiets der ersten Grundkarte. Innerhalb bleibt es bei der ersten, auch wenn die zweite freigegeben ist. Die Demo gibt sie in `compose.demo.yml` frei, weil zwei ihrer drei Erhebungen außerhalb Deutschlands liegen. Eine andere zweite Grundkarte ist als Stildatei oder als Vorlage für Rasterkacheln möglich und braucht dann eine eigene Namensnennung, sonst startet die Anwendung nicht.

Begründung: basemap.world kommt vom selben Anbieter und vom selben Host wie basemap.de, braucht keinen Schlüssel und kein Konto und steht unter CC BY 4.0, außerhalb Deutschlands mit Daten von OpenStreetMap unter ODbL 1.0 und von Natural Earth. Eine Instanz, die basemap.de nutzt, öffnet dem Browser damit keinen weiteren Empfänger, und das Kartenbild bleibt beim Wechsel im selben Stil. Geprüft und verworfen wurden TopPlusOpen des BKG, eine weltweite Rasterkarte unter dl-de/by-2-0, die beim Zoomen unschärfer ist und neben der Vektorkarte wie ein Bruch wirkt, und die Kachelserver von OpenStreetMap, deren Nutzungsrichtlinie sie nicht als Grundlast fremder Anwendungen vorsieht und keine Verfügbarkeit zusagt. Voreingestellt aus ist der Dienst, weil eine Instanz, die nur in Deutschland arbeitet, ihn nicht braucht und kein Betreiber durch ein Update einen neuen Empfänger von Kartenausschnitten bekommen soll. Der Browser sendet dem Dienst die Kachelnummern des Ausschnitts und seine IP-Adresse, keine Fotos, keine Konten und wegen `Referrer-Policy: no-referrer` auch nicht die Adresse der Instanz.

## E-342 Namensnennung der Grundkarten mit Verweisen und Jahr

08.12.2026. Die Quellenangabe am Kartenrand nennt für basemap.de „© GeoBasis-DE / BKG (Jahr) CC BY 4.0“ und für basemap.world „© basemap.de / BKG (Jahr) CC BY 4.0, außerhalb Deutschlands © Open Street Map Mitwirkende ODbL v. 1.0, © OpenMapTiles, Datenquellen“, jeweils mit Verweisen auf das BKG, die Lizenztexte und bei basemap.world auf das Dokument der Datenquellen. Das Jahr ist das laufende Jahr in der Zeitzone Europe/Berlin. In `BASEMAP_ATTRIBUTION` und `BASEMAP_WORLD_ATTRIBUTION` wird `[Text](https://…)` zu einem Verweis und `{jahr}` zum laufenden Jahr, andere Verweisziele als `http` und `https` bleiben Text. Die Angabe liegt unten rechts in der Karte und lässt links Platz für den Maßstab. In Karten unter 520 Pixeln Breite steht sie als Zeile unter der Karte.

Begründung: Die Nutzungsbedingungen beider Dienste verlangen den Quellenvermerk mit dem Jahr des letzten Datenbezugs und mit Verweisen auf Anbieter und Lizenz. Der Browser bezieht die Kacheln bei jedem Aufruf neu, das laufende Jahr ist deshalb das Jahr des Datenbezugs. Die frühere Angabe war reiner Text ohne Verweise und mit festem Wortlaut. Die Kurzform für basemap.world mit dem Verweis „Datenquellen“ sehen deren Nutzungsbedingungen ausdrücklich vor, die lange Liste aller Quellen hätte in keiner Karte Platz. Über der Karte verdeckte die längere Angabe im schmalen Fenster den Maßstab und ein Fünftel des Kartenbilds, darunter bleibt beides frei und die Angabe trotzdem immer sichtbar.

## E-343 Nur Fehler einer Kartenquelle gelten als fehlende Kacheln

08.12.2026. Die Karte meldet „Die Grundkarte ließ sich nicht vollständig laden“ nur noch bei Fehlern, die MapLibre einer Quelle der Grundkarte zuordnet. Meldungen zum Stil selbst, etwa zu einer Ebene, die eine Quelle nicht führt, ändern den Zustand nicht. Beim Wechsel der Grundkarte legt die Karte ihre eigenen Ebenen neu an, auch wenn React das Aus und Ein des Ladezustands zu einem Schritt bündelt, und setzt unveränderte Daten einer Ebene nicht erneut.

Begründung: Der Stil von basemap.world verweist auf einige Ebenen, die seine Kacheln nicht enthalten. MapLibre meldet das als Fehler ohne Quelle, das Kartenbild ist dabei vollständig. Die Karte zeigte trotzdem die Störungsmeldung über einer einwandfreien Karte. Ohne erneutes Setzen unveränderter Daten rechnet ein Regler oder ein neues Luftbild die Bündel der Fotos nicht neu.

## E-344 Attrappe der zweiten Grundkarte im Entwicklungsbetrieb

08.12.2026. Der Entwicklungsbetrieb startet auf dem übernächsten Port eine Attrappe, die Rasterkacheln `/{z}/{x}/{y}.png` vom eigenen Rechner liefert (`dienst_attrappen.weltkarte`). Sie ist als zweite Grundkarte mit eigener Namensnennung eingestellt und in `EXTERNAL_SERVICES` freigegeben, aber in `config/entwicklung/instanz.yaml` abgeschaltet. Das Gebiet der ersten Grundkarte steht dort fest auf `deutschland`. Der End-to-End-Test schaltet die zweite Grundkarte ein und nach jedem Lauf wieder aus.

Begründung: Der Test soll über die Netzwerkanfragen belegen, dass der Browser ohne Freigabe nichts von der zweiten Grundkarte lädt und mit Freigabe Kacheln erhält. Dafür braucht sie eine eigene Herkunft, die sich von der Anwendung unterscheidet, und das Testpaket darf keinen echten Dienst anfragen. Abgeschaltet verhält sich der Entwicklungsbetrieb wie eine Instanz ohne die zweite Grundkarte, so bleiben die übrigen Tests und die Bildschirmfotos unverändert.

## E-345 Georeferenzierte Luftbilder als Ebene der Erhebungskarte

08.12.2026. Die Karte einer Erhebung zeigt georeferenzierte Luftbilder in der zuschaltbaren Ebene „Luftbilder“ mit Umriss und Vorschau, voreingestellt sichtbar und mit Regler für die Deckkraft. `GET /api/v1/surveys/{id}/map` nennt unter `aerials` je Luftbild den gespeicherten Umriss, dessen Ecken in der Reihenfolge des Bildes stehen. Die Karte legt darauf das vorhandene Vorschaubild als Bildquelle von MapLibre. Sie lädt eine Vorschau erst, wenn das Bild im Ausschnitt liegt und mindestens 24 Pixel breit erscheint, höchstens 24 Bilder zugleich und ab 480 Pixeln die mittlere statt der kleinen Größe. Ohne georeferenziertes Luftbild steht die Ebene mit dem Hinweis „Keine georeferenzierten Luftbilder“ in der Liste und lässt sich nicht schalten.

Begründung: Umriss, Vorschaubilder und MapLibre waren vorhanden, die Ebene braucht keine neue Abhängigkeit und keinen weiteren Dienst. Vier Ecken reichen, weil ein Luftbild im Raster seines Bezugssystems auf der Karte ein Parallelogramm bleibt. Eine Erhebung außerhalb des Gebiets der Grundkarte zeigt damit auch ohne zweite Grundkarte ein Bild des Geländes. Die Grenzen halten eine Befliegung mit vielen hundert Bildern leicht, in der Übersicht bleiben die Umrisse. Kacheln aus der Bildpyramide in voller Auflösung wurden verworfen, weil die Pyramide im Bildraster und nicht im Kachelschema der Karte liegt und die volle Auflösung im Bildbetrachter der Fotoansicht bereitsteht.

## E-346 Bündel bleiben bis zur höchsten Zoomstufe, untrennbare Bündel öffnen eine Auswahl

08.12.2026. Die Karte bündelt Fotos bis zur höchsten Zoomstufe 22 (`HOECHSTE_STUFE` in `web/src/karte/Karte.tsx`, Quelle mit `clusterMaxZoom` 22 und `maxzoom` 23). Ein Klick auf ein Bündel vergrößert den Ausschnitt bis zu der Stufe, auf der es sich teilt. Liegt diese Stufe über der höchsten der Karte, gilt das Bündel als untrennbar. Es trägt einen doppelten Rand, heißt für Vorleseprogramme „7 Fotos am selben Ort, Auswahl öffnen“ und öffnet beim Klick die Auswahl seiner Fotos mit Vorschaubild, Dateiname und Status. Die Karte fächert solche Bündel nicht auf.

Begründung: Bisher endete die Bündelung bei Stufe 17. Darüber lagen Fotos mit derselben Koordinate als ein einzelner Punkt übereinander, in der Demo fünf, sieben und acht Fotos, und nur das oberste ließ sich wählen. Ein Fächer um den Punkt herum verschiebt Fotos an Orte, an denen sie nicht aufgenommen wurden, braucht bei vielen Fotos mehrere Ringe und wäre mit der Tastatur schwer zu erreichen. Eine Liste am Bündel zeigt dagegen Vorschaubild, Name und Status in einer Reihenfolge, lässt sich mit Pfeiltasten bedienen und lässt die Lage der Punkte unverändert. Die Bündelung bis zur höchsten Stufe stellt sicher, dass es keine Stufe gibt, auf der Punkte unbemerkt übereinander liegen.

## E-347 Auswahl eines Bündels als eigenes Element im Kartenrahmen

08.12.2026. Die Auswahl eines Bündels ist ein eigenes Element im Kartenrahmen mit der Rolle eines Dialogs, kein Fenster der Kartenbibliothek. Sie steht über oder unter dem Bündel, wo mehr Platz ist, wird seitlich in die Karte geschoben und in der Höhe auf den freien Platz begrenzt, mindestens 144 Pixel. Die Spitze zeigt auf das Bündel. Die Liste rollt, wenn sie höher wäre. Die Auswahl folgt dem Bündel beim Verschieben und schließt sich, wenn der Ort den Ausschnitt verlässt, bei einem Klick in die Karte, bei einem zweiten Klick auf das Bündel und mit Escape. Mit Escape und mit dem Knopf „Schließen“ geht der Fokus zurück an das Bündel. Ein Bündel, das neben dem Ausschnitt liegt und den Fokus der Tastatur erhält, holt die Karte in die Mitte. Wird ein solches Bündel ohne Fokus ausgelöst, etwa von einem Vorleseprogramm, springt die Karte zu ihm, bevor die Auswahl erscheint.

Begründung: Das Fenster der Kartenbibliothek hält sich nur dann in der Karte, wenn es höchstens zwei Drittel so breit und halb so hoch ist wie sie. Bei 390 Pixeln Fensterbreite ragte die Auswahl eines Bündels am Kartenrand über den Rand hinaus und war abgeschnitten. Die eigene Platzierung rechnet mit der wirklichen Größe der Auswahl und des Kartenausschnitts und hält sie in jeder Fenstergröße vollständig sichtbar. Die Karte führt Bündel aus allen geladenen Kacheln als Schaltflächen, also auch solche knapp neben dem Ausschnitt. Die Kartenbibliothek nimmt das Rollen ihres Behälters zurück, mit dem der Browser ein fokussiertes Element sonst ins Bild holt. Ohne eigenes Nachführen läge der Fokus auf einem unsichtbaren Bündel, und seine Auswahl erschiene außerhalb der Karte.

## E-348 Schwelle von 100 m für grobe Orte, Wortlaut nach Herkunft

08.12.2026. Ein Ort gilt ab 100 m Ortsunsicherheit als grob (`GROB_AB_M` in `web/src/karte/ortsunsicherheit.ts`). Wird ein Foto mit grobem Ort gewählt, zeichnet die Karte der Erhebung seinen Unsicherheitskreis, und die Seitenleiste nennt den Wert. Bei einem übernommenen Ort (Herkunft `IMPORT`) lautet der Hinweis „Ort verallgemeinert, etwa ± 6 km“, bei jedem anderen groben Ort „Ort ungenau, etwa ± 250 m“. Unter 1 km steht der Wert auf 10 m gerundet, darüber in Kilometern, bis 10 km mit einer Nachkommastelle. Die Fotoansicht zeigt unter Aufnahmeort denselben Kreis und denselben Hinweis und nennt die Genauigkeit in Metern nur noch bei Orten unter der Schwelle. `GET /api/v1/surveys/{id}/map` nennt dafür je Foto `location_accuracy_m` und `location_source`.

Begründung: Die Ortung eines Telefons liegt im Gelände meist zwischen 3 und 30 m, unter Bäumen und an Hängen bis etwa 50 m. Die Zuordnung zu Probeflächen rechnet mit höchstens 30 m. Ab 100 m steht ein Punkt nicht mehr für einen Ort im Gelände, sondern für ein Gebiet, und wer ihn als Fundort liest, irrt sich. Die Fotos der Demo tragen 6 und 10 km, weil ihre Orte auf der Mitte einer Rasterzelle von 0,1 Grad stehen. Das Wort „verallgemeinert“ trifft nur zu, wenn die Quelle den Ort so geliefert hat. Eine schlechte Ortung des Geräts ist ungenau, nicht verallgemeinert, deshalb unterscheidet der Hinweis nach der Herkunft. Die Schwelle liegt in der Oberfläche, weil sie nur die Darstellung steuert und kein gespeichertes Ergebnis ändert.

## E-349 Unsicherheitskreis im Ausschnitt, Karte holt ihn nur bei Bedarf heran

08.12.2026. Der erste Ausschnitt einer Erhebung schließt die Unsicherheitskreise ihrer Fotos mit grobem Ort ein. Wird ein solches Foto gewählt, vergrößert die Karte nicht, sie verkleinert oder verschiebt den Ausschnitt nur dann, wenn der Kreis nicht vollständig zu sehen ist. Der Ausschnitt folgt dem Kreis einmal je Auswahl. Lädt die Erhebung ihre Angaben neu, bleibt der Ausschnitt, wie er ist.

Begründung: Ein Kreis von 6 km Halbmesser ist auf einer hohen Zoomstufe größer als die Karte und damit unsichtbar, der Hinweis in der Seitenleiste verwiese auf etwas, das niemand sieht. Ein Sprung auf den Kreis bei jeder Auswahl nähme dagegen den Ausschnitt weg, den jemand gerade eingestellt hat. Solange Fotos in Auswertung sind, lädt die Erhebung ihre Angaben alle fünf Sekunden neu. Die Karte vergleicht das Ziel deshalb nach seinem Wert und nicht nach dem Objekt.

## E-350 Gewähltes Foto zuerst in der Seitenleiste, in schmalen Fenstern als kompakte Karte

08.12.2026. Die Angaben zum gewählten Foto stehen in der Seitenleiste der Erhebung an erster Stelle, vor Ebenen und Legende. Unter 1100 Pixeln Breite, wo die Seitenleiste unter der Karte steht, ist die Auswahl eine kompakte Karte mit dem Vorschaubild neben den Angaben, und die Seite rollt nur so weit, dass der Name des gewählten Fotos sichtbar wird. Die Einträge der Auswahl eines Bündels nennen neben dem Status auch „unsicher, zur Prüfung“.

Begründung: Bisher stand die Auswahl unter Ebenen und Legende. In schmalen Fenstern lag sie damit unterhalb des sichtbaren Bereichs, und nach dem Klick auf einen Punkt änderte sich scheinbar nichts. Rollte die Seite bis zur ganzen Auswahl, verschwand die Karte mit dem Unsicherheitskreis aus dem Fenster. Die kompakte Karte hält Karte und Auswahl zugleich im Blick.

## E-351 Karte passt sich je Umfang einmal ein, verglichen nach den Werten

09.12.2026. Jede Karte passt ihren Ausschnitt einmal auf den übergebenen Umfang ein und danach erst wieder, wenn sich dessen Werte ändern. Lädt eine Seite ihre Angaben neu und der Umfang bleibt derselbe, bleibt der Ausschnitt, den jemand eingestellt hat.

Begründung: Die Karte verglich den Umfang nach dem Objekt. Die Erhebung berechnet ihn aus den geladenen Angaben und fragt diese alle fünf Sekunden neu ab, solange Fotos hochgeladen oder in Auswertung sind. Mit jedem geänderten Status entstand ein neues Objekt mit denselben Werten, und die Karte sprang auf die Übersicht zurück. Wer während einer Auswertung heranzoomte, etwa um ein Bündel zu öffnen, verlor den Ausschnitt nach wenigen Sekunden. Die Minikarte der Fotoansicht und die Karte beim Anlegen einer Erhebung bildeten den Umfang bei jedem Zeichnen neu und setzten den Ausschnitt ebenso zurück. Der Vergleich nach Werten behebt alle drei Stellen. Wer dieselbe Gebietsdatei ein zweites Mal lädt, bekommt den Ausschnitt dadurch nicht erneut eingepasst. Das wiegt weniger als ein Ausschnitt, der von selbst springt.

## E-352 Betriebsart der Analyse aus Anbieter und Gerät der Worker

09.12.2026. `GET /api/v1/interface/gpu` und `GET /api/v1/operations/gpu` nennen im Feld `mode` die Betriebsart der Bildanalyse. Mit einem Anbieter heißt sie `bedarf`. Ohne Anbieter entscheiden die verbundenen Worker an der Warteschlange GPU. Melden alle eine CPU als Gerät, heißt sie `cpu`, meldet einer ein anderes Gerät, heißt sie `dauerhaft`, und ohne verbundenen Worker `kein_worker`. Als CPU gilt eine Gerätemeldung, die mit „cpu“ beginnt, so wie sie der Analyse-Worker und die Simulatoren senden. Ein Worker ohne Gerätemeldung gilt nicht als CPU. Verbunden ist ein Worker mit Herzschlag innerhalb von `GPU_HEARTBEAT_TIMEOUT_MINUTES`.

Begründung: `GPU_PROVIDER=none` steht für zwei verschiedene Anlagen, den Betrieb ohne GPU und den eigenen Server mit dauerhafter GPU. Die Einstellung allein unterscheidet sie nicht, und eine weitere Einstellung könnte dem widersprechen, was tatsächlich läuft. Der Worker weiß, worauf er rechnet, und meldet es bei jeder Anmeldung. Fehlt die Meldung, bleibt es bei der bisherigen Anzeige, damit die Oberfläche keine CPU behauptet, die niemand gemeldet hat. Die Werte sind deutsch wie die übrigen Zustandswörter derselben Antworten.

## E-353 Wortlaut der Anzeige ohne GPU

09.12.2026. Ohne GPU steht im Kopf „Analyse auf der CPU“, englisch „Analysis on the CPU“, und ohne verbundenen Worker „Analyse ohne Worker“, englisch „Analysis without a worker“. Mit GPU nach Bedarf und mit dauerhafter GPU bleibt „GPU“ mit dem bisherigen Zustandswort. Wartet genau ein Auftrag, steht „1 Auftrag wartet“, sonst die Zahl in der Schreibweise der Sprache. Der Bereich GPU verwendet dieselben Wörter über dieselbe Funktion (`analyseWorte` in `web/src/shell/AnalyseAnzeige.tsx`).

Begründung: Auf einer Anlage ohne GPU stand im Kopf „GPU arbeitet, 27 Aufträge warten“. Das ließ eine GPU vermuten, die es nicht gibt, und erklärte nicht, warum die Analyse langsam ist. Die Anzeige nennt jetzt, wo gerechnet wird. Ein eigener Wortlaut für den fehlenden Worker macht den häufigsten Grund für liegengebliebene Aufträge sichtbar, ohne dass jemand die Ansicht Betrieb öffnen muss.

## E-354 Die Zahl im Kopf zählt in jeder Betriebsart die Warteschlange GPU

09.12.2026. Die Zahl hinter dem Zustand zählt die wartenden Aufträge der Warteschlange GPU, auch wenn der Analyse-Worker ohne GPU beide Warteschlangen bedient. Dieselbe Zahl steht im Bereich GPU unter den Kennzahlen und im Bereich Warteschlange in der Zeile GPU. Ein Test liest alle drei Antworten des Servers in den drei Betriebsarten und vergleicht sie.

Begründung: Erwogen war, ohne GPU die Aufträge der Warteschlangen CPU und GPU zusammenzuzählen, weil derselbe Worker beide rechnet. Die Zahl hätte dann je Betriebsart etwas anderes bedeutet und in der Ansicht Betrieb erst nach dem Addieren zweier Zeilen gestimmt. Die Aufträge der Warteschlange CPU dauern Sekunden und stauen sich kaum, die lange Wartezeit entsteht in der Warteschlange GPU. Eine Zahl mit einer Bedeutung, die an drei Stellen gleich lautet, ist leichter zu prüfen.

## E-355 Bereich GPU ohne Steuerung zeigt die Betriebsart statt eines leeren Zustands

09.12.2026. Ohne Anbieter zeigt der Bereich GPU eine Tafel mit der Betriebsart, einer Erklärung in einem Satz, den wartenden und laufenden Aufträgen der Warteschlange GPU und den verbundenen Workern mit ihrem Gerät. Start, Stopp, Budget, Sitzungen und Kosten erscheinen nur mit einem Anbieter. Der Bereich Warteschlange erklärt unter der Tabelle, wer die Zeile GPU rechnet, wenn keine GPU eingerichtet oder kein Worker verbunden ist. Die Einleitung des Bereichs GPU gilt für alle Betriebsarten.

Begründung: Bisher stand dort nur „Keine GPU-Steuerung eingerichtet“. Die Zahl aus dem Kopf fand sich in diesem Bereich nicht wieder, und der Verweis aus dem Kopf führte auf eine Seite ohne Auskunft. Die Zeile GPU der Warteschlangen las sich ohne Erklärung wie eine vorhandene GPU.

## E-356 Ohne Anbieter wartet ein Auftrag nie auf eine GPU

09.12.2026. Ohne Anbieter trägt ein wartender Auftrag der Warteschlange GPU immer den Zustand `ungesteuert`, auch wenn kein Worker verbunden ist. Die Fotoansicht zeigt dann „Analyse wartet“ mit dem Hinweis des Servers und nicht „Wartet auf die GPU“. Der Hinweis `gpu_kein_worker` lautet „Zurzeit ist kein Analyse-Worker verbunden, der diesen Auftrag rechnet.“ Das ändert E-209 für den Fall, dass der Worker fehlt.

Begründung: Fehlte auf einer Anlage ohne GPU der Analyse-Worker, stand in der Fotoansicht „Wartet auf die GPU“ und im Hinweis „kein GPU-Worker“. Beides nannte eine GPU, die es nicht gibt. Der Grund ist der fehlende Worker, und der Hinweis sagt das jetzt ohne das Wort GPU.

## E-357 Die Warteschlange heißt überall „Warteschlange GPU“

09.12.2026. Oberfläche, Selbstprüfung, Hilfe und Betriebsdokumentation nennen die Warteschlange „Warteschlange GPU“ und nicht mehr teils „GPU-Warteschlange“. Englisch bleibt es bei „GPU queue“.

Begründung: Beide Schreibweisen standen nebeneinander. „Warteschlange GPU“ nennt den Namen der Warteschlange, so wie ihn die Tabelle der Warteschlangen und `ANALYSE_QUEUES` führen, und legt weniger nahe, dass eine GPU vorhanden ist.

## E-358 Zahlen der Warteschlangentabelle stehen in einer Flucht

09.12.2026. In der Tabelle der Warteschlangen stehen die Zahl mit Filter und die Null im selben Kasten mit gleicher Schriftgröße, die Überschrift der Spalte rückt um dessen Innenabstand ein. Die Ziffern einer Spalte enden damit auf derselben Linie wie ihre Überschrift, und jede Zeile ist gleich hoch. Der Zeilenkopf der letzten Zeile einer Tabelle trägt keine Linie mehr.

Begründung: An einem Bildschirmfoto der Warteschlangen fiel auf, dass die 27 nicht über den Nullen darunter steht. Die Zahl mit Filter ist ein Knopf mit Innenabstand und Rand und stand 9 Pixel weiter links als die Null, die als kleinerer Text ohne Kasten gesetzt war. Die Zeile mit Knopf war zudem höher. Unter dem Zeilenkopf der letzten Zeile blieb eine Linie stehen, die an der ersten Spalte endete, weil die Regel für die letzte Zeile nur Datenzellen traf.

## E-359 Version 0.1.2 enthält nur die Behebungen der Oberfläche

09.12.2026. Version 0.1.2 bringt die Behebungen an Anmeldeseite, Karte, Fotoorten, Anzeige der Analyse ohne GPU und den Abruf eigener Abbilder durch Compose. Die offenen Abhängigkeitsupdates (PostGIS 16-3.7, Python-Gruppe mit transformers, TypeScript 7) und der Befehl zum Setzen eines Passworts folgen in einem späteren Release.

Begründung: Die öffentliche Demo soll die sichtbaren Behebungen bald zeigen. Die Updates berühren Datenbank, Modelle und Werkzeugkette und brauchen eigene Prüfläufe, zum Teil neue Messungen auf der CPU. Sie mit den Behebungen zu bündeln, hielte diese zurück, ohne dass Nutzende davon etwas sehen. Ein Release ohne Migration lässt sich ohne Sicherung auf 0.1.1 zurücksetzen.

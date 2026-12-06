# Prüfsätze mit Herkunft

Prüfsätze sind feste Sammlungen von Bildern oder Belegpaketen mit Labels, an denen die Arbeitsabläufe gemessen werden. Jeder Satz hat ein Manifest im Repository und ein Datenblatt. Bilder liegen nur im Datenverzeichnis `~/feldblick-daten/pruefsaetze/<satz>/`, nie im Repository.

## Format

Das Manifest `daten/pruefsaetze/<satz>/manifest.json` folgt dem Schema `config/pruefsatz.schema.json` (`app/src/feldblick/validation/manifest.py`). Es nennt Startwert, Codeversion, Auswahlverfahren, Quellen mit Lizenz und Zitierweise, Zahlen und je Eintrag

| Feld | Bedeutung |
|---|---|
| `id`, `source`, `external_id` | Kennung im Satz, Quelle und Kennung in der Quelle |
| `media_url` | Adresse, von der das Medium geladen wurde |
| `file`, `sha256` | Datei relativ zum Datenverzeichnis des Satzes und ihre Prüfsumme |
| `license`, `creator` | Lizenz als einheitliche Kennung und Urheber |
| `source_dataset` | Quelldatensatz mit DOI, wo vorhanden |
| `labels` | Labels des Satzes, etwa Taxon, Kronenrahmen, Blütenrahmen, Klasse oder Belegpaket |
| `split` | `kalibrierung` oder `pruefung` |
| `duplicate_group` | Gruppe gleicher Bilder nach Wahrnehmungs-Hash |

Lizenzen mit NC oder ND werden immer abgewiesen (`app/src/feldblick/validation/licenses.py`). Die Aufteilung ist je Klasse geschichtet und hängt nur von Startwert, Klasse und den Kennungen dieser Klasse ab (`split.py`). Doppel sind Bilder mit einem Wahrnehmungs-Hash im Abstand bis 6 Bit, je Gruppe bleibt das erste.

## Bau

`make pruefsaetze` startet `feldblick pruefsaetze bauen --alle` im Hintergrund, das Protokoll steht in `~/feldblick-daten/pruefsaetze/bau.log`. Abfragen an GBIF, Wikimedia Commons und DataverseNL werden unter `abfragen/` zwischengespeichert, vorhandene Dateien werden nicht noch einmal geladen. Ein abgebrochener Bau setzt deshalb fort. Dateien entstehen zuerst mit der Endung `.teil`. Je Host gelten Grenzen für gleichzeitige Anfragen und Abstände, 429 und 503 werden mit Pause wiederholt (`fetch.py`). Ein einzelner Satz entsteht mit `feldblick pruefsaetze bauen --satz <kennung>`.

`feldblick pruefsaetze laden <manifest>` übernimmt einen Satz in die Tabellen `dataset` und `dataset_item`. Eine vorhandene Fassung desselben Tages wird ersetzt.

## Sätze

| Satz | Kennung | Datenblatt |
|---|---|---|
| 1 Pflanzen Deutschland 2026 | `pflanzen-de-2026` | [Datenblatt](pruefsaetze/pflanzen-de-2026.md) |
| 2 Baumkronen | `baumkronen-neon` | [Datenblatt](pruefsaetze/baumkronen-neon.md) |
| 3 Aufnahmearten | `aufnahmearten` | [Datenblatt](pruefsaetze/aufnahmearten.md) |
| 4 Blüten zählen | `blueten-ewd` | [Datenblatt](pruefsaetze/blueten-ewd.md) |
| 5 Belegpakete | `belegpakete` | [Datenblatt](pruefsaetze/belegpakete.md) |
| 6 Begutachtung | `begutachtung-<projekt>` | unten |

Satz 1 nennt den Fundort nur als Mitte einer Rasterzelle von 0,1 Grad und den Beobachtungstag, damit sich die Artbestimmung mit und ohne Vorwissen aus Fundmeldungen am Standort messen lässt. Satz 3 wurde vollständig auf Übersichtsbildern angesehen. Von 305 Kandidaten blieben 240 mit dem Label der Quelle, 38 erhielten eine andere Klasse und 27 wurden verworfen, vor allem historische Schwarzweißbilder, Gemälde und Bilder mit Personen. Jede Klasse hat danach mindestens 49 Einträge.

Für Satz 4 wurde am 01.12.2026 nach offenen Datensätzen mit Rahmen um Blüten in Wiesenbildern gesucht. Das Eindhoven Wildflower Dataset (CC BY 4.0) passt, weil es Draufsichten auf etwa einen Quadratmeter mit einem Rahmen je Blüte enthält. Ein weiterer Kandidat mit 500 Bildern von Grünland ließ sich am 01.12.2026 nicht mit Lizenz prüfen und blieb unberücksichtigt.

## Satz 6 Begutachtung

Jede abgeschlossene Begutachtung wird ein Eintrag im Satz `begutachtung-<projekt>` der Datenbank (`docs/begutachtung.md`). Einträge der Zufallsstichprobe bilden den Prüfteil, alle anderen den Kalibrierteil (E-099). `feldblick pruefsaetze begutachtung --projekt <kennung> --ziel <ordner>` schreibt den aktuellen Stand als Manifest. Statt einer Adresse nennt jeder Eintrag die Kennung des Fotos, die Fotos bleiben im System. Zahlen nennt das Manifest, weil der Satz mit jedem Projekt anders wächst.

Herkunft sind die Fotos des Projekts mit ihrer Lizenz und die Entscheidungen der Fachleute. Verzerrungen entstehen durch die Auswahl der Prüfliste nach Unsicherheit, deshalb rechnet die Kennzahl im Betrieb nur auf der Stichprobe. Fotos aus Projekten kommen in keinem Training der genutzten Modelle vor.

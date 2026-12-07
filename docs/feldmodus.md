# Feldmodus

Der Feldmodus unter `/feld/` ist eine eigene Oberfläche für Telefone auf der Probefläche. Er nimmt Fotos mit der Kamera des Geräts auf, versieht sie mit dem Ort aus der Ortung des Geräts samt Genauigkeit und zeigt, in welcher Probefläche man steht. Jede Aufnahme kommt zuerst in eine Warteschlange im Gerät und geht von dort zum Server, sobald eine Verbindung besteht. Der Feldmodus lässt sich als Web-App installieren und öffnet auch ohne Verbindung.

## Aufruf und Installation

Die Seite einer geplanten oder laufenden Erhebung hat die Schaltfläche „Feldmodus“. Unter `/feld/` steht die Auswahl aller geplanten und laufenden Erhebungen der Projekte, in denen das Konto Mitglied ist. Der Feldmodus hat einen eigenen schmalen Rahmen ohne Navigation. Der Kopf nennt Erhebung und Projekt und zeigt mit Symbol und Text, ob das Gerät online ist. Ein Verweis am Ende führt zur vollständigen Anwendung.

Nur die Seiten des Feldmodus binden das Manifest `/feld.webmanifest` ein. Es nennt Namen, Symbole in 192 und 512 Pixeln (davon eines maskierbar), die Darstellung als eigenständige App und `/feld/` als Start und Geltungsbereich. Browser mit Unterstützung für installierbare Web-Apps bieten damit das Installieren an. Die Symbole sind aus dem Signet der Anwendung gerendert. Kamera, Ortung und Service Worker verlangen einen sicheren Kontext, also HTTPS oder den Zugriff über `localhost` und `127.0.0.1`.

## Aufnahme

„Foto aufnehmen“ steht als große Schaltfläche fest am unteren Rand. Sie öffnet über eine Dateiauswahl mit `capture="environment"` die Kamera des Geräts (E-268). Auf einem Gerät ohne Kamera erscheint die gewöhnliche Dateiauswahl. Angenommen werden JPEG, PNG und WebP.

Solange der Feldmodus offen ist, läuft die Ortung des Geräts mit hoher Genauigkeit. Der Bereich „Standort“ zeigt die Genauigkeit in Metern und die erwartete Zuordnung.

| Anzeige | Bedeutung |
|---|---|
| „Sie stehen in Probefläche P7.“ | Der Ort liegt in genau einer Fläche. |
| „Probefläche P7 liegt im Umkreis der Genauigkeit“ | Der Ort liegt außerhalb, die Fläche aber im Puffer aus der Genauigkeit, höchstens 30 m. Liegen mehrere Flächen im Puffer, nennt die Anzeige die nächste und weist auf die Mehrdeutigkeit hin. |
| „Keine Probefläche im Umkreis der Genauigkeit“ | Die nächste Fläche steht mit Abstand dabei. Der Server ordnet das Foto dann keiner Fläche zu. |

Die Anzeige folgt denselben Regeln wie die Zuordnung auf dem Server (`docs/erhebungen.md`, Abschnitt „Zuordnung der Fotos“). Sie rechnet in einer Ebene um den Standort, was für Abstände bis zu einigen Kilometern auf Dezimeter genügt. Entscheidend bleibt die Zuordnung, die der Server nach dem Upload festlegt. Ist die Ortung ungenauer als 30 m, erscheint ein Hinweis.

Mit der Aufnahme speichert der Feldmodus den jüngsten Ort, wenn er höchstens zwei Minuten alt ist. Der Upload übergibt ihn als `lat`, `lon` und `location_accuracy_m`. Der Server übernimmt ihn mit der Herkunft `DEVICE` nur für Dateien ohne eigenen Ort aus EXIF oder GeoTIFF (E-267). Ist die Ortung nicht erlaubt oder nicht vorhanden, entsteht das Foto ohne Ort und lässt sich später auf der Karte der Erhebung verorten.

Unter „Probefläche, Lizenz und Urheber“ lässt sich die Probefläche von Hand wählen. Der Upload setzt sie dann als Zuordnung von Hand (`plot_id`), eine Abweichung vom Ort steht wie sonst als Hinweis beim Foto. Lizenz und Urheber gelten für alle folgenden Aufnahmen und bleiben im Gerät gespeichert. Voreingestellt sind die Standardlizenz des Projekts und der Anzeigename des Kontos. Wie beim Upload am Arbeitsplatz verlangt eine Lizenz mit Namensnennung einen Namen, ohne ihn bleibt der Auslöser gesperrt.

## Warteschlange

Jede Aufnahme liegt zuerst in IndexedDB (Datenbank `feldblick-feld`, Ablage `auftraege`), mit Datei, Zeitpunkt, Ort, gewählter Fläche, Lizenz, Urheber und Konto. Erst wenn der Server sie angenommen hat, verschwindet sie dort (E-269). Beim ersten Eintrag bittet der Feldmodus den Browser um dauerhaften Speicher.

Jede Aufnahme gehört dem Konto, mit dem sie entstand. Der Feldmodus zeigt, sendet und verwirft nur Aufnahmen des angemeldeten Kontos, ohne Verbindung die des zuletzt angemeldeten. Meldet sich im selben Browser ein anderes Konto an, sieht es die Aufnahmen des ersten nicht und kann sie weder senden noch verwerfen. Sie bleiben im Gerät und erscheinen wieder, sobald ihr Konto angemeldet ist. Abmelden vergisst das zuletzt angemeldete Konto. Ohne Verbindung und ohne bekanntes Konto nimmt der Feldmodus nichts auf (E-323).

Hochgeladen wird eine Aufnahme nach der anderen, die älteste zuerst, und nur, wenn das Gerät online ist und der Server die Sitzung des Kontos bestätigt, mit dem die Aufnahme entstand. Ein Lauf beginnt beim Öffnen, nach jeder Aufnahme, wenn das Gerät wieder online ist, wenn die Seite wieder sichtbar wird und wenn die Wartezeit eines Fehlversuchs abgelaufen ist. „Jetzt senden“ startet ihn sofort. Antwortet der Server auf die Prüfung der Sitzung nicht, wartet jede fällige Aufnahme wie nach einem abgebrochenen Upload, danach geht der Lauf von selbst weiter.

| Ergebnis | Folge |
|---|---|
| Antwort 2xx | Die Aufnahme ist hochgeladen. Die Liste „In dieser Sitzung hochgeladen“ nennt für die gewählte Erhebung das Ergebnis je Datei (angenommen, schon vorhanden oder abgelehnt) und die Probefläche, der der Server das Foto zugeordnet hat. |
| keine Antwort (keine Verbindung, Abbruch, 45 s ohne Fortschritt), 408, 429, ab 500, 409 mit `idempotenz_laeuft` | neuer Versuch nach 2, 4, 8 und so weiter bis höchstens 120 Sekunden. Kommt die Verbindung zurück, beginnt der nächste Versuch sofort. |
| 401 | Ein Hinweis bittet um die Anmeldung. Die Aufnahmen bleiben im Gerät. Bestätigt der Server die Sitzung wieder, nach der Anmeldung, mit „Jetzt senden“ oder wenn die Seite wieder sichtbar wird, gehen sie hoch, und Fehlversuche wiederholt der Feldmodus wieder selbst. |
| andere Antworten ab 400 | Die Aufnahme bleibt mit der Meldung des Servers stehen und lässt sich erneut senden oder verwerfen. |

**Verwerfen.** Eine verworfene Aufnahme verschwindet aus dem Gerät und wird nicht mehr hochgeladen. Läuft ihre Übertragung gerade, auch in einem anderen Fenster, bricht der Feldmodus sie ab, und der Server legt aus der unvollständigen Datei kein Foto an. Ist die Datei schon vollständig übertragen („übertragen, wird verarbeitet“), entscheidet der Server, und die Aufnahme lässt sich bis zu seiner Antwort nicht verwerfen. Vor jedem Upload und vor jeder Änderung prüft der Feldmodus, ob die Aufnahme noch im Gerät liegt, Prüfung und Änderung stehen in einer Transaktion. Fenster derselben Anwendung melden einander laufende Übertragungen, Uploads und Verwerfen über einen `BroadcastChannel`. Verlässt man die Erhebung, endet der Lauf mit seiner Übertragung, und die Aufnahme bleibt unverändert im Gerät.

Die Kennung jeder Aufnahme ist zugleich ihr Idempotenzschlüssel. Reißt die Verbindung ab, nachdem der Server die Datei schon angenommen hat, erhält die Wiederholung die gespeicherte Antwort mit `Idempotent-Replayed: true`, und es entsteht kein zweites Foto (`docs/schnittstelle.md`, Abschnitt „Idempotenz“). Reißt sie während des Hochladens ab, gibt der Server den Schlüssel sofort frei, und der nächste Versuch lädt die Aufnahme vollständig hoch. Der Server hält Schlüssel 24 Stunden je Sitzung. Danach oder nach einer neuen Anmeldung erkennt die Dublettenerkennung dieselbe Datei und meldet sie als schon vorhanden.

## Ohne Verbindung öffnen

Ein Service Worker unter `/feld-sw.js` gilt nur für Seiten unter `/feld/` (E-266). Er hält die Startseite der Oberfläche und die Dateien unter `/assets/` vor. Anfragen an die Schnittstelle beantwortet er nie aus einem Zwischenspeicher. Die Startseite kommt zuerst aus dem Netz, aus dem Speicher nur ohne Antwort oder nach fünf Sekunden ohne Antwort. Dateien unter `/assets/` tragen eine Prüfsumme im Namen und ändern sich nicht. Ändert sich die Startseite nach einer neuen Version, leert der Service Worker den Speicher der Dateien und füllt ihn beim nächsten Laden neu.

Die Angaben zu Erhebung, Projekt und Probeflächen legt der Feldmodus nach jedem Laden in IndexedDB ab (Ablage `vorrat`). Ohne Verbindung öffnet er mit diesem Stand und nennt dessen Zeitpunkt. Ob die Sitzung noch gilt, lässt sich ohne Verbindung nicht prüfen. Aufnahmen sind trotzdem möglich, hochgeladen wird erst mit bestätigter Sitzung.

## Übersicht der Probeflächen

Der Bereich „Probeflächen“ nennt, wie viele Flächen schon Fotos haben, und zeigt jede Fläche mit Kennung, Abstand zum Standort und Stand: Zahl der Fotos beim Server, Zahl der Aufnahmen in der Warteschlange (nach gewählter oder nach dem Ort erwarteter Fläche) oder „noch ohne Foto“. Mit Ortung steht die nächste Fläche oben, die Fläche, in der man steht, ist umrandet. Der Stand erscheint immer mit Symbol und Text.

## Bedienung

Der Feldmodus hat eine Spalte und ist für Breiten ab 390 px ausgelegt. Alle Bedienflächen sind mindestens 48 px hoch, der Auslöser 64 px. Der Auslöser bleibt am unteren Rand stehen. Texte und Statusmeldungen gibt es deutsch und englisch.

## Schnittstelle

Der Feldmodus nutzt die vorhandene Schnittstelle. Neu sind drei optionale Felder des Uploads `POST /api/v1/projects/{project_id}/photos`.

| Feld | Bedeutung |
|---|---|
| `lat`, `lon` | Ort aus der Ortung des Geräts in WGS84, nur zusammen |
| `location_accuracy_m` | Genauigkeit der Ortung in Metern, nur zusammen mit `lat` und `lon` |

Der Ort gilt für jede Datei der Anfrage ohne eigenen Ort. Werte außerhalb der gültigen Bereiche oder unvollständige Angaben ergeben 422.

## Prüfung

| Prüfung | Umfang |
|---|---|
| `web/e2e/feldmodus.spec.ts` | Chromium mit Mobil-Emulation (Pixel 7, 390 px breit, Touch) und gestellter Ortung, gegen den Entwicklungsbetrieb mit Simulatoren. Aufnahme mit Verbindung, Aufnahme ohne Verbindung in die Warteschlange, Neuladen ohne Verbindung aus dem Service Worker, Wiederverbindung mit abgerissener erster Antwort und Wiederholung über den Idempotenzschlüssel, Zuordnung zur Probefläche und Herkunft `DEVICE`, Manifest und Geltungsbereich, keine Anfrage an fremde Hosts, keine Verletzung der CSP, axe-core ohne Verstoß und die übrigen Seiten ohne Service Worker. Verwerfen während einer gedrosselten Übertragung: kein Foto beim Server, kein weiterer Upload, nichts mehr in IndexedDB. Die Kamera ersetzt dort eine Datei am Auslöser. |
| `web/src/test/feldmodus.test.tsx` | Seite und Warteschlange mit Attrappen für Server und Ablage: weiter nach gescheiterter Prüfung der Sitzung, „Jetzt senden“, Wiederholung nach 401 und gültiger Sitzung, erledigte Fotos je Erhebung, Abbruch beim Verlassen, Verwerfen vor und während der Übertragung in einem und in zwei Fenstern, kein Verwerfen nach vollständiger Übertragung, Kontowechsel, Schutz fremder Aufnahmen, Abmelden ohne Verbindung |
| `web/src/test/feld.test.ts` | Abstände, Lage in Flächen mit Löchern und Multipolygonen, erwartete Zuordnung, Bewertung der Antworten, Wartezeiten, Reihenfolge und Formular des Uploads |
| `app/tests/test_erhebungen.py::test_upload_mit_ort_des_geraets_und_zuordnung` | Ort des Geräts mit Genauigkeit und Zuordnung über den Puffer, Vorrang des EXIF-Orts, Abweisung unvollständiger Angaben |
| `app/tests/test_sicherheitskopf.py` | Manifest und Service Worker unter derselben strengen Richtlinie, Inhaltstypen und Zwischenspeicherung, Symbole des Manifests |

Nicht geprüft sind echte Geräte mit Android oder iOS, eine echte Kamera, die Genauigkeit echter Ortung, das Installieren über das Menü eines Browsers sowie Firefox und Safari.

## Grenzen

- Hochgeladen wird nur, solange der Feldmodus geöffnet ist. Einen Upload im Hintergrund bei geschlossener App gibt es nicht (E-269).
- Die Aufnahmezeit stammt wie sonst aus EXIF. Schreibt die Kamera keine Zeit in die Datei, bleibt sie leer, auch wenn die Aufnahme erst Stunden später hochgeladen wird.
- Browser dürfen den Speicher einer Website bei Platzmangel räumen, solange sie keinen dauerhaften Speicher zugesagt haben. Fotos in der Warteschlange gingen dann verloren.
- Abmelden leert die Ablage im Gerät nicht, damit keine Aufnahme verloren geht (`docs/datenschutz.md`). Die Aufnahmen bleiben ihrem Konto zugeordnet.
- Ist die Datei einer Aufnahme vollständig übertragen, lässt sie sich bis zur Antwort des Servers nicht mehr verwerfen.

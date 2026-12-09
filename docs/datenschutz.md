# Datenschutz

Dieses Dokument beschreibt, welche Daten Feldblick verarbeitet, wo sie liegen, wie lange sie bleiben und wohin etwas das System verlässt. Es ist keine Rechtsberatung. Rechtsgrundlagen, Verantwortlichkeiten und Informationspflichten legt der Betreiber fest.

## Verarbeitungsübersicht

| Daten | Zweck | Speicherort | Frist | Löschung |
|---|---|---|---|---|
| Fotos und abgeleitete Bilder (Vorschauen, Kacheln, Karten der Struktur) | Auswertung, Anzeige, Export | Dateiablage unter `DATA_DIR` | `retention.photos_days`, Voreinstellung unbegrenzt | Löschen des Fotos, des Projekts oder durch die Frist |
| Metadaten der Fotos: Aufnahmezeit, Zeitzone, Brennweite, Ort, Höhe, Richtung, Lagefehler, Neigung der Kamera, Flughöhe | Zuordnung zu Probeflächen, Dichte, Vorwissen, Export | Datenbank | wie das Foto | mit dem Foto |
| Ergebnisse, Begutachtungen, Kommentare, Beschreibungen | Auswertung und Nachvollziehbarkeit | Datenbank | wie das Projekt | mit dem Projekt |
| Konten: E-Mail, Anzeigename, Sprache, Rollen, Passwort als Hash | Anmeldung und Rechte | Datenbank | bis zur Löschung durch die Administration | Löschen oder Deaktivieren des Kontos |
| Sitzungen als Hash der Kennung | Anmeldung | Datenbank | `retention.sessions_days` und Leerlaufgrenze | Abmelden, Ablauf, Frist |
| API-Schlüssel und Worker-Token als Hash | Zugriff von Programmen und Workern | Datenbank, Token in der Umgebung | bis zum Widerruf | Widerruf |
| Protokoll der Änderungen (wer, wann, was) | Nachvollziehbarkeit | Datenbank | wie das Projekt | mit dem Projekt |
| Betriebsprotokoll, Anmeldeversuche, Zustellungen von Webhooks | Betrieb und Fehlersuche | Datenbank und Ausgabe der Container | `retention.logs_days`, Voreinstellung 90 Tage | Frist |
| Zwischenspeicher externer Dienste | Offline-Betrieb und Schonung der Dienste | Datenbank | `retention.external_cache_days`, Voreinstellung 180 Tage | Frist |
| Exporte | Weitergabe der Ergebnisse | Dateiablage | `retention.exports_days`, Voreinstellung 30 Tage | Frist |
| Öffentliche Freigaben als Hash des Zugangs | Leseansicht ohne Anmeldung | Datenbank | bis zum Widerruf, danach als widerrufen vermerkt | mit der Erhebung |
| Öffentliche Bilder, unkenntlich gemacht und ohne Metadaten | Fotos der Leseansicht | Dateiablage neben den Vorschauen | wie das Foto | mit dem Foto |
| Liste sensibler Taxa mit Quelle und Lizenz | Verallgemeinerung von Orten | Datenbank | bis zur Änderung durch die Administration | Entfernen aus der Liste |
| Berichte als PDF mit Herkunft und Nutzungsrecht, ihr Text in Abschnitten mit Einbettungen | Quelle der Beschreibung | Dateiablage unter `DATA_DIR/berichte`, Datenbank | bis zur Löschung durch die Projektleitung | Löschen des Berichts, Zitate in erstellten Beschreibungen bleiben |
| Aufnahmen des Feldmodus vor dem Upload: Foto, genauer Ort mit Genauigkeit, Zeitpunkt, Lizenz, Urheber, Kennung des Kontos | Aufnehmen ohne Verbindung | IndexedDB im Browser des Geräts | bis zur Annahme durch den Server | automatisch nach der Annahme, von Hand über „Verwerfen“ durch das Konto der Aufnahme |
| Letzter Stand des Feldmodus: Erhebungen, Probeflächen mit Zahl der Fotos, Kennung und Anzeigename des Kontos, Lizenz und Urheber der Aufnahmen | Öffnen ohne Verbindung | IndexedDB und lokaler Speicher des Browsers | unbegrenzt, bei jedem Laden mit Verbindung ersetzt, Kennung und Anzeigename des Kontos bis zum Abmelden | Abmelden für das Konto, sonst Löschen der Website-Daten im Browser |

Die Fristen stehen in der Instanzkonfiguration (`INSTANCE_CONFIG_FILE`) und lassen sich in der Verwaltung ansehen. Der App-Worker löscht abgelaufene Daten täglich.

## Was Fotos enthalten können

Fotos zeigen manchmal Personen, Kennzeichen, Gebäude oder private Flächen. Metadaten können Seriennummern, Namen von Besitzern und Fotografen und genaue Orte enthalten. Feldblick behält beim Hochladen nur die oben genannten Felder und schreibt die gespeicherte Datei ohne alle übrigen Metadaten neu. Seriennummern, Namen und Software-Angaben fallen weg, auch in GeoTIFF, PNG und WebP. Die gespeicherte Datei endet mit dem ersten Bild. Was Kameras und Telefone dahinter oder in eigenen Abschnitten ablegen, etwa Zweitbilder, Gain-Maps oder Videos von Bewegungsfotos, fällt ebenso weg. Vor dem Speichern prüft Feldblick die neu geschriebene Datei gegen die erlaubten Abschnitte und Felder. Besteht sie die Prüfung nicht, wird das Foto abgelehnt. Originale aus Versionen vor 0.1.1 schreibt `feldblick originale bereinigen` nach diesen Regeln neu, Sicherungen aus der Zeit davor enthalten sie weiter in der alten Fassung. Intern bleiben Fotos unverändert, auch wenn sie Personen zeigen. Für die öffentliche Leseansicht werden Personen, Gesichter und Kennzeichen erkannt und unkenntlich gemacht, wie im nächsten Abschnitt beschrieben. Fotos mit Personen sollten trotzdem vor dem Hochladen zugeschnitten oder ausgelassen werden, wenn sie nicht gebraucht werden.

## Öffentliche Freigabe und sensible Taxa

Die Projektleitung kann eine Erhebung als Leseansicht ohne Anmeldung freigeben. Die Adresse enthält einen zufälligen Zugang mit 192 Bit, gespeichert ist nur sein Hash. Die Adresse erscheint einmal beim Anlegen und lässt sich nicht wiederherstellen. Ein Widerruf beendet den Zugang sofort, die Antworten der Leseansicht werden nicht zwischengespeichert.

Die Leseansicht nennt Name, Beschreibung, Methode und Zeitraum der Erhebung, die Artenliste mit dem Stand der Bestimmung und die Fotos mit Nummer, Aufnahmetag, Lizenz und Urheber. Sie enthält keine Dateinamen, keine EXIF-Angaben, keine Kameras, keine Konten, keine Kommentare und keine Begutachtungen. Fotos mit der Lizenz „nur intern“ erscheinen ohne Bild, Ort, Aufnahmetag und Urheber bleiben auch bei ihnen sichtbar. Kommt keine sensible Art vor, stehen die Orte genau auf sechs Nachkommastellen in der Leseansicht. Wer auch Orte seltener, aber nicht gelisteter Arten oder die Orte einzelner Personen schützen will, nimmt diese Arten in die Liste sensibler Taxa auf oder gibt die Erhebung nicht öffentlich frei.

Mit dem Anlegen einer Freigabe reiht Feldblick für jedes Foto eine Erkennung von Personen, Gesichtern und Kennzeichen ein. Ein Foto, das später in die freigegebene Erhebung kommt oder seine Lizenz „nur intern“ verliert, erhält seinen Auftrag sofort und erscheint nach der Erkennung unter derselben Adresse. Mehrere Freigaben einer Erhebung teilen sich diesen Auftrag. Die Erkennung nutzt die offene Objekterkennung mit Beschreibungen in Worten (Objektsatz `privatsphaere` in `config/objekte.yaml`) und eine bewusst niedrige Schwelle, denn ein verwischter Grashalm stört weniger als eine erkennbare Person. Erst wenn die Erkennung für ein Foto abgeschlossen ist, liefert die Leseansicht es aus. Jede erkannte Stelle wird mit Rand vergröbert und verwischt, das Bild wird aus dem mittleren Vorschaubild neu als WebP ohne EXIF, XMP und Farbprofil geschrieben. Das Original und die internen Vorschauen bleiben unverändert und nur angemeldet erreichbar. Schlägt die Erkennung fehl, bleibt das Foto verborgen. Eine automatische Erkennung kann Personen übersehen, etwa sehr kleine oder verdeckte. Die Projektleitung sollte die Leseansicht vor dem Weitergeben der Adresse ansehen.

Die Administration pflegt eine Liste sensibler Taxa, von Hand oder aus einer Datei mit Quelle und offener Lizenz. Namen werden nur unter den bekannten Taxa der Instanz gesucht, es geht keine Anfrage an einen externen Dienst. Kommt eine Art der Liste in einer Erhebung vor, stehen in der Leseansicht und im Export alle Orte als Mitte einer Rasterzelle der Größe `sensitive_grid_degrees` (Voreinstellung 0,1 Grad), und das Gebiet der Erhebung entfällt. Die Unsicherheit des Ortes wächst um die halbe Diagonale der Zelle. Als Vorkommen zählt jede aktuelle Zuordnung zu einem Foto der Erhebung, ob mit oder ohne Probefläche. Das sind vorgeschlagene, bestätigte und korrigierte Artbestimmungen, jedes Mitglied ihrer Vorhersagemenge, der erste Vorschlag des Modells und benannte Cluster der Strukturanalyse, aus denen auch die Deckung stammt. Nur verworfene Artbestimmungen zählen nicht. Leseansicht und Export prüfen dafür mit derselben Funktion.

## Rollen

| Rolle | Sieht | Darf |
|---|---|---|
| Erfassung | Projekte, in denen sie Mitglied ist | Fotos hochladen, Analysen anfordern |
| Begutachtung | wie Erfassung | Bestimmungen bestätigen, korrigieren, Markierungen und Cluster bearbeiten |
| Projektleitung | wie Begutachtung | Erhebungen anlegen, Beschreibungen freigeben, exportieren, Erhebungen öffentlich freigeben und widerrufen, Mitglieder verwalten |
| Administration | alle Projekte | Konten, Dienste, GPU, Budget, Fristen, Liste sensibler Taxa, Protokolle |

Ein API-Schlüssel ist zusätzlich auf seine Projekte und Rechte begrenzt und endet mit dem Konto.

## Externe Dienste und was sie erhalten

Jeder Dienst lässt sich in der Verwaltung abschalten. Im Offline-Betrieb geht keine Anfrage hinaus, Feldblick nutzt dann nur den Zwischenspeicher. Fotos verlassen das System nie.

| Dienst | Zweck | Erhält |
|---|---|---|
| GBIF | Kandidatenliste, Fundmeldungen als Vorwissen, Gefährdung | wissenschaftliche Namen und den Mittelpunkt einer Rasterzelle (`query_grid_degrees`, Voreinstellung 0,05 Grad) statt des Fotoorts |
| GloBI | Interaktionen | wissenschaftliche Namen |
| Encyclopedia of Life | Steckbriefe | wissenschaftliche Namen |
| ESA WorldCover | Landbedeckung | Bereichsanfragen auf Kacheln von 3 mal 3 Grad, daraus lässt sich nur die Kachel ablesen |
| Grundkarte | Kartendarstellung im Browser | den sichtbaren Kartenausschnitt, wie jeder Kartendienst |
| Zweite Grundkarte, voreingestellt aus | Kartendarstellung im Browser außerhalb des Gebiets der ersten Grundkarte | den sichtbaren Kartenausschnitt als Kachelnummern und die IP-Adresse des Browsers, nicht die Adresse der Instanz |
| Schutzgebiete des BfN | Import der Schutzgebiete | nichts aus Projekten, der Import lädt ganze Gebiete |
| Webhooks | Nachricht an eigene Systeme | Ereignis, Kennungen von Auftrag, Foto und Projekt, nur an freigegebene Hosts |
| Sprachmodell | Entwurf der Beschreibung, Einbettungen für die Suche in Berichten | Belegpaket mit Namen, Zahlen und verallgemeinerten Orten, keine Fotos und keine Konten. Für Einbettungen die Abschnitte hochgeladener Berichte und Suchanfragen. |
| GPU-Anbieter | Rechenzeit | Start und Stopp der Instanz. Die Fotos holt der Worker über signierte Adressen von der Anwendung. |

Das Sprachmodell läuft als eigener Dienst unter Kontrolle des Betreibers. Ein externer, OpenAI-kompatibler Endpunkt ist möglich, dann erhält dieser Anbieter das Belegpaket und mit `LLM_EMBEDDING_MODEL` auch den Text hochgeladener Berichte.

## Technische und organisatorische Maßnahmen

- Passwörter mit Argon2, Sitzungen, Schlüssel und Token nur als Hash. Geheimnisse erscheinen nie in Protokollen, Fehlermeldungen oder Antworten. Der Zugang einer öffentlichen Freigabe steht im Protokoll nur als Vorlage `/oeffentlich/{zugang}`.
- Sitzungen mit sicherem Cookie, Schutz vor CSRF, Leerlaufgrenze und Begrenzung der Anmeldeversuche.
- Rechte je Route und Projekt, ein Test prüft jede Route gegen jede Rolle.
- Dateien nur über signierte, kurzlebige Adressen.
- Der Service Worker des Feldmodus hält nur die Oberfläche selbst vor, nie Antworten der Schnittstelle. Abmelden leert die Ablage des Feldmodus im Gerät nicht, damit keine Aufnahme verloren geht. Jede Aufnahme bleibt an ihr Konto gebunden, ein anderes Konto im selben Browser sieht sie nicht und kann sie weder senden noch verwerfen. Auf gemeinsam genutzten Geräten sind die Website-Daten nach der Arbeit im Browser zu löschen (`docs/feldmodus.md`).
- Ausgehende Anfragen nur an freigegebene Hosts, Koordinaten nur verallgemeinert.
- Protokoll jeder Änderung mit Person und Zeitpunkt.
- Container ohne Root-Rechte, Datenbank und Dateiablage nur im internen Netz.
- Sicherung und Wiederherstellung nach dem Betriebshandbuch.

## Voreinstellungen

Fotos bleiben, bis jemand sie löscht. Protokolle bleiben 90 Tage, Sitzungen höchstens 30 Tage, der Zwischenspeicher 180 Tage, Exporte 30 Tage. Externe Dienste sind eingeschaltet, sobald ihre Adresse gesetzt ist, und lassen sich einzeln oder gemeinsam abschalten.

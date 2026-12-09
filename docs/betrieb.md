# Betrieb und Verwaltung

Die Seite **Betrieb** (`/betrieb`) steht nur der Administration offen. Sie bündelt alles, was eine Instanz am Laufen hält, in acht Bereichen. Jede Änderung, die dort entsteht, steht im unveränderlichen Protokoll mit Person, Zeit und Werten vorher und nachher.

| Bereich | Adresse | Inhalt |
|---|---|---|
| GPU | `/betrieb/gpu` | Betriebsart der Analyse. Mit GPU nach Bedarf Zustand, Start und Stopp von Hand, Leerlauf bis zum Stopp, Monatsbudget, Verlauf der Sitzungen, Kosten je Monat, Projekt und Auftrag |
| Warteschlange | `/betrieb/warteschlange` | Aufträge je Warteschlange und Status, Liste mit Wiederholen und Abbrechen, verbundene Worker |
| Modelle | `/betrieb/modelle` | Modellsperre aus `deploy/modelle.lock`, Fassungen der Kalibrierung mit Wechsel, Schwellen der Begutachtung |
| Externe Dienste | `/betrieb/dienste` | Schalter je Dienst, Offline-Betrieb, Zweck, gesendete Angaben, Lizenz, Zwischenspeicher, Prüfung der Verbindung |
| System | `/betrieb/system` | Version und Commit, Laufzeit, Datenbank, Platte, Worker und offene Aufträge |
| Einstellungen | `/betrieb/einstellungen` | Name, Hinweisband, Akzentfarbe, Logo, Raster der Abfragen, Vorwissen, Aufbewahrung, Fotolizenz, Regeln der Beschreibung |
| Konten und Schlüssel | `/betrieb/konten` | Konten anlegen, Rolle ändern, sperren, Passwort setzen, eigene API-Schlüssel anlegen, alle Schlüssel widerrufen |
| Protokoll | `/betrieb/protokoll` | Filter nach Aktion, Objekt, Person und Zeitraum, Export als CSV |

Die Anzeige der Analyse im Kopf der Anwendung führt für die Administration direkt zum Bereich GPU.

## Anzeige der Analyse

Kopf, Bereich GPU und Warteschlange verwenden dieselben Begriffe und dieselbe Zahl. `GET /api/v1/interface/gpu` und `GET /api/v1/operations/gpu` nennen im Feld `mode` die Betriebsart.

| Betriebsart | `mode` | Wann | Anzeige im Kopf |
|---|---|---|---|
| Ohne GPU | `cpu` | `GPU_PROVIDER=none`, und jeder verbundene Worker an der Warteschlange GPU meldet eine CPU als Gerät | „Analyse auf der CPU“ |
| Dauerhafte GPU | `dauerhaft` | `GPU_PROVIDER=none`, und ein verbundener Worker an der Warteschlange GPU meldet ein anderes Gerät | „GPU ohne Steuerung“ oder „GPU arbeitet“ |
| GPU nach Bedarf | `bedarf` | `GPU_PROVIDER` nennt einen Anbieter | „GPU aus“, „startet“, „bereit“, „arbeitet“ oder „Budget erreicht“ |
| Kein Worker | `kein_worker` | `GPU_PROVIDER=none`, und kein Worker an der Warteschlange GPU ist verbunden | „Analyse ohne Worker“ |

Hinter dem Zustand steht die Zahl der wartenden Aufträge, etwa „Analyse auf der CPU, 27 Aufträge warten“. Sie zählt in jeder Betriebsart die wartenden Aufträge der Warteschlange GPU, vor allem Artbestimmung, Zählung, Kronenerkennung und die Strukturanalyse in voller Qualität. Dieselbe Zahl steht im Bereich GPU unter den Kennzahlen und im Bereich Warteschlange in der Zeile GPU, Spalte „wartet“. Unter 720 Pixel Breite zeigt der Kopf nur den Zustand.

Das Gerät meldet der Worker selbst. Der Analyse-Worker nennt auf der CPU „cpu“ mit Prozessor, Threads und Arbeitsspeicher, mit GPU den Namen der Grafikkarte. Als verbunden gilt ein Worker, dessen letzter Herzschlag nicht länger als `GPU_HEARTBEAT_TIMEOUT_MINUTES` zurückliegt.

## GPU

Ohne Steuerung (`GPU_PROVIDER=none`) zeigt die Seite die Betriebsart mit einer Erklärung, die wartenden und laufenden Aufträge der Warteschlange GPU und die verbundenen Worker mit ihrem Gerät. Start, Stopp, Budget, Sitzungen und Kosten gibt es nur für eine GPU, die die Anwendung selbst startet.

Die Steuerung selbst beschreibt `docs/architektur.md` im Abschnitt „GPU nach Bedarf“. Mit einem Anbieter zeigt die Seite den Zustand der aktiven Sitzung mit Beginn und den bisher geschätzten Kosten. Im Zustand „Bereit“ läuft ein Countdown bis zum Stopp nach Leerlauf. Er beginnt mit dem letzten Auftrag, ohne letzten Auftrag mit der Bereitschaft.

- **Start und Stopp von Hand.** `POST /api/v1/operations/gpu/start` und `/stop` gehen denselben Weg wie die Steuerung und stehen als `gpu.starten` und `gpu.stoppen` im Protokoll. Ist das Budget erreicht, ist der Start gesperrt und die Schnittstelle antwortet mit 409 und dem Code `gpu_budget`.
- **Budget.** Der Monatswert kommt aus `GPU_BUDGET_EUR_MONTH`. Die Administration kann ihn mit `PUT /api/v1/operations/gpu/budget` überschreiben, `{"limit_eur": null}` stellt die Vorgabe wieder her. Der eigene Wert liegt in den Einstellungen der Instanz (`gpu_budget_eur_month`) und gilt sofort für Start, Warnung ab 80 Prozent und Stopp bei erreichtem Budget. Ohne Stundenpreis (`GPU_PRICE_EUR_HOUR=0`) gibt es keine Budgetsperre.
- **Kosten.** `GET /api/v1/operations/gpu/costs` liefert die Kosten je Monat für zwölf Monate, je Projekt und die teuersten Aufträge im laufenden Monat sowie die Sitzungen der letzten 90 Tage. Alle Beträge sind Schätzungen aus Laufzeit und Stundenpreis. Die Rechnung des Anbieters kann abweichen.

## Warteschlange

`GET /api/v1/operations/queues` zählt offene Aufträge und die abgeschlossenen der letzten sieben Tage je Warteschlange und Status. Ein Klick auf eine Zahl filtert die Liste darunter, die in Seiten zu 50 Aufträgen blättert. Ist keine GPU eingerichtet oder kein Worker an der Warteschlange GPU verbunden, steht das unter der Tabelle, damit die Zeile GPU nicht als vorhandene GPU gelesen wird.

- **Wiederholen.** `POST /api/v1/operations/jobs/{id}/retry` stellt einen gescheiterten oder abgebrochenen Auftrag neu ein, mit zurückgesetzten Versuchen und ohne Fehlermeldung. Ein gescheitertes Foto kehrt dabei in den passenden Zustand zurück, damit die Fotoansicht den neuen Lauf zeigt.
- **Abbrechen.** `POST /api/v1/operations/jobs/{id}/cancel` bricht einen wartenden oder laufenden Auftrag ab. Der Worker eines laufenden Auftrags erfährt das beim nächsten Herzschlag und gibt ihn auf.
- **Worker.** Die Tabelle zeigt alle Worker, die sich in den letzten sieben Tagen gemeldet haben, mit Herzschlag, Warteschlangen, Gerät, Fähigkeiten und Codeversion. Als verbunden gilt ein Worker, dessen letzter Herzschlag nicht länger als `GPU_HEARTBEAT_TIMEOUT_MINUTES` zurückliegt.

Beide Aktionen stehen als `auftrag.wiederholen` und `auftrag.abbrechen` im Protokoll.

## Modelle

Die Modellsperre `deploy/modelle.lock` nennt je Modell Quelle, Revision, Prüfsumme, Lizenz, Zugang und Größe. Die Seite liest sie bei jedem Aufruf.

Das Modellregister (`model_registry`) hält je Aufgabe die übernommenen Fassungen der Kalibrierung mit Temperatur, Konformitätswerten, Gewicht des Vorwissens, Platt-Skalierung, Prüfsatz und Grund. Genau eine Fassung je Aufgabe ist aktiv. `POST /api/v1/operations/models/{id}/activate` aktiviert eine frühere Fassung mit Begründung und steht als `modell.wechseln` im Protokoll. Laufende und abgeschlossene Ergebnisse behalten ihre Fassung.

Nach jedem Wechsel und nach jeder Änderung der Schwellen zeigt die Seite den passenden Nachtest als Befehl, etwa

```bash
feldblick validierung run --pruefsatz pflanzen-de-2026 --ablauf artbestimmung
```

Die Schwellen der Begutachtung (Niveau der Vorhersagemengen, größte Menge ohne Prüfung, Mindestwahrscheinlichkeit, Schwelle für den höheren Rang, Anteil der Stichprobe) und die Vier-Augen-Prüfung stehen deshalb bei den Modellen und nicht bei den übrigen Einstellungen.

## Externe Dienste und Offline-Betrieb

Welche Dienste eine Instanz überhaupt nutzen darf, legt `EXTERNAL_SERVICES` beim Start fest. Innerhalb dieser Auswahl schaltet die Administration jeden Dienst zur Laufzeit ab und wieder an (`PUT /api/v1/operations/services/{name}`). Der Offline-Betrieb (`PUT /api/v1/operations/offline`) sperrt alle Dienste auf einmal. Ist `OFFLINE_MODE=true` gesetzt, bleibt er an und lässt sich auf der Seite nicht abschalten.

- **Wirkung.** Ein abgeschalteter Dienst und der Offline-Betrieb liefern nur Einträge aus dem Zwischenspeicher, auch abgelaufene. Fehlt ein Eintrag, trägt das Ergebnis den Hinweis „Dienst abgeschaltet“. Die Grundkarte verschwindet aus allen Karten, die Quellenangabe nennt „Grundkarte abgeschaltet“. Ohne die zweite Grundkarte (`basemap_world`) erklärt außerhalb des Gebiets der ersten ein Hinweis in der Karte die leere Fläche. Der Import der Schutzgebiete bricht mit einer Meldung ab.
- **Anzeige.** Im Offline-Betrieb steht über jeder Seite ein Band mit Verweis auf die Verwaltung der Dienste.
- **Prüfung der Verbindung.** Die Schaltfläche „Prüfen“ sendet eine HEAD-Anfrage ohne Pfad, Koordinaten oder Namen an den Host des Dienstes und zeigt Antwortzeit oder Fehler. Sie läuft nur von Hand und nur für eingeschaltete Dienste. Das Ergebnis gilt für den laufenden Serverprozess.

Schalter und Offline-Betrieb liegen in den Einstellungen der Instanz (`services_off`, `offline`) und stehen als `dienst.schalten` im Protokoll.

## System

`GET /api/v1/operations/system` liefert Version, Commit, Python, Laufzeit des Serverprozesses, Erreichbarkeit, Version, Größe, Schemafassung, Verbindungen und Antwortzeit der Datenbank, den freien Platz im Datenverzeichnis und die Zahl der verbundenen Worker, offenen Aufträge und gescheiterten Aufträge der letzten 24 Stunden. Unter 10 Prozent freiem Platz erscheint eine Warnung.

Version und Commit liest die Anwendung aus `FELDBLICK_VERSION` und `FELDBLICK_COMMIT`. Beide setzt der Bau der Abbilder aus `.env`. Fehlt die Version, gilt die des Pakets. Fehlt der Commit oder steht dort die Voreinstellung `unbekannt`, liest die Anwendung ihn aus `COMMIT_SHA` oder aus dem Git-Verzeichnis des Quellbaums.

Darunter steht die Überwachung mit den eingerichteten Wegen der Benachrichtigung und den bestehenden und kürzlich behobenen Störungen aus `GET /api/v1/operations/alerts`. Regeln, Kennzahlen unter `/metrics` und Variablen beschreibt `docs/betriebshandbuch.md` im Abschnitt Überwachung.

## Einstellungen

Jeder Abschnitt speichert nur die geänderten Werte mit `PATCH /api/v1/admin/settings`. Ungültige Werte meldet der Server je Feld, die Seite zeigt die Meldung am Feld.

- **Akzentfarbe.** Eine neue Farbe muss auf den hellen Flächen (`#ffffff` und `#f7f8f7`) einen Kontrast von mindestens 4,5 zu 1 erreichen, ebenso die Schrift auf dem Akzent in Weiß oder fast Schwarz. Die Seite rechnet den Kontrast schon bei der Eingabe vor. `GET /api/v1/admin/contrast?color=` liefert dieselbe Rechnung vom Server. Eine schon gespeicherte Farbe bleibt gültig, auch wenn sie die Regel nicht erfüllt.
- **Logo.** `PUT /api/v1/admin/settings/logo` nimmt ein SVG bis 100 KB an und bereinigt es mit einer Positivliste von Elementen, Attributen und Stileigenschaften. Skripte, Ereignisse, eingebettete Inhalte, `foreignObject` und Verweise außerhalb des Dokuments fallen weg. DOCTYPE und Entitäten, mehr als 2000 Elemente, mehr als 100 Ebenen der Verschachtelung und ein SVG ohne `viewBox` oder feste Größe lehnt der Server ab. Breite und Höhe dürfen dafür Nachkommastellen haben. Die Seite zeigt, was entfernt wurde. Das Protokoll hält nur fest, ob ein Logo gesetzt ist und was entfernt wurde, nicht das SVG selbst.
- **Aufbewahrung.** Die Fristen gelten für den Löschjob im nächsten Abschnitt.

## Löschjob

Der App-Worker prüft alle zehn Minuten, ob der letzte Lauf mehr als 24 Stunden zurückliegt, und löscht dann

| Daten | Frist | Standard |
|---|---|---|
| abgelaufene und seit der Frist unbenutzte Anmeldungen | `retention.sessions_days` | 30 Tage |
| Anmeldeversuche | `retention.logs_days` | 90 Tage |
| Worker ohne Herzschlag | `retention.logs_days` | 90 Tage |
| Einträge und Dateien des Zwischenspeichers | `retention.external_cache_days` | 180 Tage |
| Exportarchive | `retention.exports_days` | 30 Tage |
| Fotos mit allen Ergebnissen, Aufträgen und Ergebnisdateien wie Karten der Struktur und Kacheln | `retention.photos_days` | 0, also unbegrenzt |
| Dateien der Ablage ohne Foto, etwa nach einem abgebrochenen Upload | fest | 1 Tag |
| Ergebnisordner ohne Auftrag | fest | 1 Tag |

Eine Bilddatei bleibt liegen, solange ein anderes Foto sie nutzt. Die Datei einer gemeinsamen Projektion der Erhebung bleibt, bis die Projektion gelöscht ist. Dateien werden erst gelöscht, wenn das Löschen der Datensätze festgeschrieben ist. Bleibt dabei etwas liegen, räumt die Suche nach verwaisten Dateien es im nächsten Lauf ab (E-321). Jeder Lauf steht als `aufbewahrung.loeschen` mit den gelöschten Mengen und den Fristen im Protokoll. Das Protokoll selbst löscht der Job nicht. Ein Auslöser in der Datenbank verhindert jede Änderung und Löschung von Einträgen.

## Konten und Schlüssel

- **Konten.** `POST /api/v1/admin/accounts` legt ein Konto mit E-Mail-Adresse, Namen, Rolle, Sprache und Startpasswort von mindestens 12 Zeichen an. Die Administration gibt das Passwort auf einem sicheren Weg weiter. Es erscheint in keiner Antwort und im Protokoll nur geschwärzt. `PATCH /api/v1/admin/accounts/{id}` ändert Name, Rolle, Sprache und Passwort oder sperrt das Konto. Sperre und neues Passwort beenden alle Sitzungen des Kontos. Das eigene Konto lässt sich weder sperren noch herabstufen.
- **Schlüssel.** `GET /api/v1/admin/api-keys` zeigt alle Schlüssel der Instanz nur mit Präfix, `DELETE /api/v1/admin/api-keys/{id}` widerruft einen. Eigene Schlüssel legt die Administration wie jede andere Person über `POST /api/v1/api-keys` an. Der Klartext erscheint genau einmal.

## Protokoll

`GET /api/v1/admin/audit` liefert Seiten zu 100 Einträgen, neueste zuerst, gefiltert nach Aktion, Objektart, Person (E-Mail-Adresse oder Name) und Zeitraum. `GET /api/v1/admin/audit.csv` liefert dieselbe Auswahl als CSV in UTF-8 mit höchstens 50 000 Zeilen. Zellen, die mit `=`, `+`, `-`, `@`, Tabulator oder Wagenrücklauf beginnen, bekommen ein vorangestelltes Hochkomma, damit Tabellenprogramme sie nicht als Formel ausführen.

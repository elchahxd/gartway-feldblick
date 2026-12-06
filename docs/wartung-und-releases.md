# Wartung und Releases

Dieses Dokument legt fest, wie Feldblick gepflegt, geprüft und ausgeliefert wird. Es richtet sich an die Personen, die den Code weiterentwickeln, und an den Betrieb einer Instanz. Wie eine Instanz installiert, gesichert und aktualisiert wird, beschreibt `docs/betriebshandbuch.md`.

## Wartungsplan

| Aufgabe | Rhythmus | Vorgehen |
|---|---|---|
| Abhängigkeiten aktualisieren | wöchentlich Vorschläge, monatlich gesammelt | Dependabot schlägt jeden Montag neue Fassungen für Python, die Oberfläche, die Actions und die Grundabbilder vor (`.github/dependabot.yml`), kleine Fassungen je Bereich gesammelt. Von Hand mit `uv lock --upgrade` und `pnpm update --recursive`, danach `make check`, `make lizenzen` und `make audit`. Eine neue Lizenz außerhalb der erlaubten Liste bricht `make lint` ab. Größere Sprünge einer Hauptversion kommen in ein eigenes Release. |
| Sicherheitsupdates | wöchentlich prüfen | `make audit` schreibt bekannte Schwachstellen nach `docs/sicherheit-audit.md`. Kritische Lücken werden innerhalb von 7 Tagen behoben, hohe innerhalb von 30 Tagen, jeweils als Patch-Release. Ist eine Lücke im genutzten Code nicht erreichbar, hält das Audit die Begründung fest. |
| Grundabbilder | monatlich und bei Sicherheitsmeldungen | Abbilder mit `docker compose build --pull` neu bauen, damit Python, PostgreSQL und Debian aktuelle Pakete tragen. Das Abbild des Sprachmodells ist über seine Prüfsumme festgelegt und wird nur mit einem Release gewechselt. |
| Betriebssystem des Rechners | wöchentlich | Sicherheitsupdates des Rechners einspielen, etwa mit `unattended-upgrades`. Docker Engine und Compose mindestens in den Versionen aus den Voraussetzungen halten. |
| Prüfung der Sicherung | vierteljährlich | Die letzte Sicherung auf einem Prüfrechner mit `deploy/restore.sh` wiederherstellen, `feldblick pruefen` ausführen und Stichproben von Fotos und Ergebnissen öffnen. Datum und Ergebnis kommen in das Betriebsprotokoll der Instanz. Die Kopie außer Haus prüft monatlich `restic check`. |
| Zertifikate | monatlich | Ablaufdatum prüfen. Caddy erneuert selbst, bei nginx die Erneuerung durch certbot prüfen. |
| Platz und Fristen | monatlich | Seite Betrieb unter System auf freien Platz prüfen, Aufbewahrungsfristen mit dem Datenschutz abgleichen. |
| Kandidatenliste und Geodaten | jährlich | Kandidatenliste mit `feldblick kandidaten bauen` neu erstellen, Schutzgebiete mit `feldblick geodaten schutzgebiete` neu importieren. Eine neue Kandidatenliste verlangt einen neuen Validierungslauf der Artbestimmung. |

## Teststrategie

Kein Test braucht Netz, eine GPU oder echte Modellgewichte. Analysen kommen aus dem Analyse-Simulator, Beschreibungen aus dem Sprachmodell-Simulator, externe Dienste aus Attrappen und Aufzeichnungen. Ein Test, der dennoch eine Verbindung nach außen öffnet, schlägt fehl. Wie viele Tests es je Ebene gibt und wie weit sie die Kernmodule abdecken, steht in `docs/tests.md`, erzeugt von `make testbericht`.

| Ebene | Werkzeug | Inhalt |
|---|---|---|
| Einheit | pytest, Vitest | Rechenregeln wie Kalibrierung, Vorhersagemengen, Dichte, Vorwissen, Belegprüfung, Formate und Bausteine der Oberfläche |
| Integration | pytest mit PostgreSQL 16, PostGIS und pgvector | Schnittstelle, Rechte, Warteschlange, GPU-Steuerung mit simuliertem Anbieter, Export, Löschjob, Protokoll |
| Vertrag | pytest | Beschreibung im Format OpenAPI, Rechte je Operation, Protokoll zwischen Anwendung und Worker |
| End-to-End | Playwright gegen den Entwicklungsbetrieb | Hauptweg vom Upload bis zum Export, Begutachtung, Verwaltung, Fehlerzustände, Netzprüfung im Browser |
| Gestaltung | `make bilder` | Bildschirmfotos der Kernzustände in zwei Breiten und auf dem Telefon, Prüfung auf seitliches Rollen und Überlauf |
| Echte Modelle | `deploy/messpaket/messung.sh`, `feldblick validierung messung` | Laufzeit und Güte mit echten Gewichten auf CPU oder GPU, außerhalb von `make check` |
| Validierung | `feldblick validierung run` | Kennzahlen je Arbeitsablauf auf Prüfsätzen mit Herkunft und zeitlich getrenntem Prüfteil |

`make check` führt Stilprüfung, Typprüfung, alle Tests und die End-to-End-Tests aus und ist Bedingung für jeden Commit auf dem Hauptzweig. Die Kernmodule müssen zu mindestens 85 Prozent der Zeilen abgedeckt sein. Ergebnisse mit echten Modellen stehen nur in abgelegten Berichten unter `docs/validierung` und nennen, ob sie gegen den Simulator, auf der CPU oder auf der GPU entstanden sind.

## Fortlaufende Prüfung

Jeder Push und jeder Pull Request durchläuft `.github/workflows/ci.yml` mit vier Aufgaben, die nebeneinander laufen.

| Aufgabe | Inhalt |
|---|---|
| Lint, Typprüfung, Tests und Validierung | Datenbank aus `deploy/db` mit PostGIS und pgvector, `make lint`, `make typecheck`, `make test` und `make validierung` gegen den Simulator |
| End-to-End in Containern | `make e2e-container` nach `compose.test.yml`, ohne Netz nach außen |
| Abbilder für die CPU | Bau von `feldblick-app`, `feldblick-analyse` mit `VARIANTE=cpu` und `feldblick-db` ohne Veröffentlichung |
| Schwachstellen, Lizenzen und SBOM | `make aktuell` prüft, dass Lizenzliste, SBOM, Schemata, ER-Diagramm und Reifegrad zum Stand passen, `make audit` sucht bekannte Schwachstellen |

Alle Actions sind auf Commit-Hashes festgelegt, die Fassung steht im Kommentar daneben, und Dependabot schlägt neue Hashes vor. Die Abläufe haben nur Leserechte. Ein Tag `v*` startet `.github/workflows/release.yml`. Es baut alle Abbilder einschließlich `feldblick-analyse` mit CUDA (`VARIANTE=cu128`), versieht sie mit Labels nach OCI, SBOM und Herkunftsnachweis und legt sie unter `ghcr.io/<Inhaber>/` ab. Nur dieser Ablauf darf Pakete schreiben. Die Abläufe sind mit actionlint geprüft und durch `app/tests/test_lieferung.py::test_ablaeufe_mit_festen_actions_und_wenig_rechten` abgesichert.

## Modell-Update

Ein Modell, eine neue Revision oder eine neue Kandidatenliste kommen nur über ein Release in eine Instanz. Vorher läuft ein Validierungslauf mit dem neuen Stand auf denselben Prüfsätzen wie der Lauf, der zur aktiven Fassung gehört. Beide Läufe vergleicht

```bash
feldblick validierung vergleich --lauf <bisheriger Lauf> --lauf <neuer Lauf> --ziel vergleich.md
```

Das Update ist nur zulässig, wenn der neue Lauf keine der folgenden Schwellen überschreitet.

| Kennzahl | Größte zulässige Verschlechterung |
|---|---|
| Top-1 der Artbestimmung | 2 Prozentpunkte |
| Top-5 der Artbestimmung | 2 Prozentpunkte |
| Abdeckung der Vorhersagemengen zum Niveau 90 Prozent | 2 Prozentpunkte, und nicht unter 88 Prozent |
| mittlere Größe der Vorhersagemengen | 20 Prozent mehr Arten |
| Kalibrierungsfehler (ECE) | 0,02 |
| F1 der Kronenerkennung und der Blütenzählung | 0,03 |
| Trefferquote der Bildzuordnung | 2 Prozentpunkte |
| Laufzeit je Bild auf derselben Hardware | 50 Prozent |

Liegt eine Kennzahl außerhalb, bleibt das alte Modell. Eine bewusste Ausnahme, etwa ein deutlich schnelleres Modell mit etwas geringerer Güte, braucht eine Entscheidung in `docs/entscheidungen.md` mit dem Vergleich als Beleg. Nach dem Update übernimmt die Administration die Kalibrierung aus dem neuen Lauf, der Reifegrad wird neu bewertet.

## Releaseprozess

**Versionierung.** Feldblick folgt SemVer. Eine Patch-Version behebt Fehler und Sicherheitslücken ohne neue Funktionen. Eine Minor-Version bringt neue Funktionen und Migrationen, die die vorige Version nicht stören. Eine Major-Version entfernt oder ändert Schnittstellen der Version 1 oder verlangt Handgriffe ohne Rückfallmöglichkeit. Die Schnittstelle unter `/api/v1` bleibt innerhalb einer Major-Version abwärtskompatibel.

**Changelog.** Jede Änderung, die Nutzende oder den Betrieb betrifft, kommt beim Zusammenführen in den Abschnitt „Unveröffentlicht“ von `CHANGELOG.md`, gegliedert nach Neu, Geändert, Behoben, Entfernt und Sicherheit. Handgriffe für den Betrieb und Releases ohne Rückfall stehen ausdrücklich darin.

**Ablauf.**

1. Zweig für das Release anlegen, Abschnitt „Unveröffentlicht“ in `CHANGELOG.md` mit Version und Datum versehen, Version in `pyproject.toml`, den Paketen und `.env.example` setzen.
2. `make check`, `make lizenzen` und `make audit` laufen ohne Fehler. Bei einem Modell-Update liegt der Vergleich nach dem vorigen Abschnitt bei.
3. `deploy/probe.sh` läuft durch. Abbilder mit Version und Commit bauen und auf einer Testinstanz mit einer Kopie der Daten der Vorversion starten. Dort laufen `deploy/update.sh`, `feldblick pruefen`, der Hauptweg mit einem neuen Foto und `deploy/rollback.sh` auf die Vorversion.
4. Tag `v<Version>` setzen und pushen. Der Ablauf `release.yml` baut die Abbilder und legt sie mit SBOM in die Registry. Quellarchiv und SBOM aus `deploy/sbom` kommen zum Release.
5. Instanzen nach dem Abschnitt Update im Betriebshandbuch aktualisieren.

**Migrationen nach dem Muster erweitern und zusammenziehen.** Eine Änderung am Schema verteilt sich auf zwei Releases. Das erste Release erweitert nur: neue Tabellen, neue Spalten mit Voreinstellung oder als optional, neue Indizes. Der Code schreibt alt und neu und liest bevorzugt neu. Die vorige Version läuft auf diesem Schema weiter. Erst das folgende Release zieht zusammen und entfernt, was niemand mehr liest. Eine Migration, die Daten umschreibt, läuft in Stapeln und lässt sich wiederholen. Migrationen ohne diesen Weg kennzeichnet der Changelog als nicht rückfallfähig.

**Rückfall.** Die Abbilder jeder Version bleiben unter ihrer Versionsnummer erhalten. `deploy/rollback.sh` setzt `FELDBLICK_VERSION` zurück und startet die vorige Version auf dem erweiterten Schema. Ist das nicht möglich, führt er mit `--mit-sicherung` über die Sicherung vor dem Update. Ein Update, das nicht bereit wird, fällt mit `deploy/update.sh` von selbst so zurück.

## Umgang mit Störungen

| Schweregrad | Beispiel | Reaktion |
|---|---|---|
| 1 kritisch | Instanz nicht erreichbar, Datenverlust, Geheimnis offengelegt, falsche Ergebnisse ohne Kennzeichnung | sofort, Ziel Behebung oder Umgehung innerhalb eines Arbeitstages |
| 2 hoch | Analyse oder Export fällt aus, GPU startet nicht, Budget wird überschritten | am selben Arbeitstag, Behebung innerhalb von drei Arbeitstagen |
| 3 mittel | einzelne Funktion gestört, Umgehung vorhanden | im nächsten Patch-Release |
| 4 niedrig | Darstellungsfehler, Text | im nächsten geplanten Release |

**Reaktion.** Wer die Störung bemerkt, legt einen Eintrag mit Zeit, Anzeichen und Schweregrad an. Bei Schweregrad 1 und 2 übernimmt eine Person die Leitung, informiert die betroffenen Projekte und hält jeden Schritt mit Uhrzeit fest. Zuerst wird der Schaden begrenzt, etwa durch Offline-Betrieb, Stopp der GPU, Sperre eines Kontos, Widerruf von Schlüsseln oder Rückfall auf die vorige Version. Ist ein Geheimnis betroffen, werden Sitzungsgeheimnis, Worker-Token und API-Schlüssel erneuert, bei personenbezogenen Daten wird der Datenschutz einbezogen. Die Fehlersuche folgt der Tabelle im Betriebshandbuch und den Protokollen mit der Kennung der Anfrage oder des Auftrags.

**Nachbereitung.** Nach jeder Störung der Schweregrade 1 und 2 entsteht binnen fünf Arbeitstagen ein Bericht ohne Schuldzuweisung mit Ablauf, Ursache, Wirkung, Maßnahmen und einem Test, der die Ursache künftig erkennt. Maßnahmen werden verfolgt, bis sie umgesetzt sind. Was sich am Betrieb ändert, kommt in das Betriebshandbuch.

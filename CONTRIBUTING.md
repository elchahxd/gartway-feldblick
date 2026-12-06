# Mitarbeit

Diese Datei beschreibt, wie Änderungen an Feldblick entstehen und geprüft werden. Wie eine Instanz betrieben wird, steht in `docs/betriebshandbuch.md`, wie gepflegt und ausgeliefert wird, in `docs/wartung-und-releases.md`.

## Entwicklungsumgebung

Gebraucht werden Python 3.12 mit uv, Node.js 22.12 oder neuer mit pnpm 10, Docker für die Testdatenbank und für `make check` außerdem `shellcheck`. Alle Befehle laufen aus dem Wurzelverzeichnis.

```bash
uv sync --all-packages --frozen
```

```bash
pnpm install --frozen-lockfile
```

```bash
make testdb
```

```bash
make dev
```

`make dev` startet Anwendung, App-Worker, Analyse-Simulator und Sprachmodell-Simulator in einem Prozess. Externe Dienste kommen aus Attrappen, je Rolle gibt es ein Konto `<rolle>@feldblick.test`. Das Passwort entsteht beim ersten Start zufällig und steht dann in `~/feldblick-daten/entwicklung/entwicklung-zugang.txt`, mit `ENTWICKLUNG_PASSWORT` lässt es sich vorgeben. Echte Modelle braucht die Entwicklung nicht. Wer sie trotzdem nutzen will, lädt sie mit `deploy/modelle-laden.sh` und startet einen Analyse-Worker nach `docs/betriebshandbuch.md`.

## Prüfen

`make check` ist die eine Prüfung vor jedem Zusammenführen. Sie umfasst Stil, Typen, Lizenzen der Abhängigkeiten, Einheiten-, Integrations- und Vertragstests, die Oberfläche mit Vitest und die End-to-End-Tests mit Playwright. `make help` nennt alle Ziele.

Für Tests gilt:

- Kein Test braucht Netz, eine GPU oder echte Modellgewichte. Ein Python-Test, der eine Verbindung zu einer anderen Adresse als localhost oder dem Host der Testdatenbank öffnet, schlägt fehl, auch wenn der Code den Fehler abfängt (`conftest.py` im Wurzelverzeichnis).
- Neue Rechenregeln bekommen einen Einheitentest, neue Schnittstellen einen Integrationstest mit Rechten je Rolle.
- Ein behobener Fehler bekommt einen Test, der ihn vorher gezeigt hätte.
- Messungen mit echten Modellen laufen außerhalb von `make check` mit `feldblick validierung run` und werden unter `docs/validierung/laeufe/` abgelegt.

## Ehrliche Angaben

Jede Zahl zur Güte oder Laufzeit stammt aus einem abgelegten Lauf und nennt die Art der Prüfung, also gegen den Simulator geprüft, mit echtem Modell auf CPU gemessen, auf GPU gemessen oder nicht geprüft. Was nicht gemessen ist, steht als nicht gemessen da.

## Änderungen beschreiben

- Entscheidungen mit Folgen für Architektur, Daten oder Betrieb kommen als neuer Eintrag ans Ende von `docs/entscheidungen.md`, mit Datum, Entscheidung und Begründung.
- Änderungen für Nutzende oder Betrieb kommen in den Abschnitt „Unveröffentlicht“ von `CHANGELOG.md`.
- Commit-Nachrichten auf Deutsch, die erste Zeile sagt, was sich ändert.
- Dokumentation und Oberfläche auf Deutsch, sachlich und ohne Emojis. Neue Texte der Oberfläche stehen in `web/src/i18n/de.ts` und `web/src/i18n/en.ts`.

## Neue Abhängigkeiten

Erlaubt sind Lizenzen aus der Liste in `THIRD_PARTY_LICENSES.md`. `make lizenzen` erneuert die Liste, `make lint` bricht bei einer anderen Lizenz ab. Modelle kommen mit Revision und SHA-256 in `deploy/modelle.lock` und mit Begründung in `docs/modellwahl.md`.

## Sicherheitslücken

Lücken bitte nicht öffentlich melden, sondern nach `SECURITY.md`.

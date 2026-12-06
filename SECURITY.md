# Sicherheit melden

Sicherheitslücken in Feldblick bitte vertraulich an **kontakt@gartway.de** melden und nicht in einem öffentlichen Eintrag des Repositorys.

## Was in die Meldung gehört

- betroffene Version oder Commit, zu sehen auf der Seite Betrieb unter System und in `/metrics` als `feldblick_info`
- Art der Lücke und betroffener Teil, etwa Schnittstelle, Oberfläche, Worker-Protokoll, Abbild oder Skript
- Schritte zum Nachvollziehen, möglichst gegen eine Testinstanz oder den Entwicklungsbetrieb mit `make dev`
- Einschätzung der Wirkung und ob die Lücke bereits ausgenutzt wird

Bitte keine echten Fotos, Fundorte oder Zugangsdaten mitschicken. Wo ein Beispiel nötig ist, reichen die Demofotos.

## Ablauf

1. Eingang wird innerhalb von drei Arbeitstagen bestätigt.
2. Die Lücke wird nachvollzogen und nach `docs/wartung-und-releases.md` eingestuft.
3. Kritische Lücken werden innerhalb von 7 Tagen behoben, hohe innerhalb von 30 Tagen, jeweils als Patch-Release mit Eintrag unter „Sicherheit“ in `CHANGELOG.md`.
4. Die meldende Person erfährt vorab, wann die Behebung erscheint, und wird auf Wunsch im Changelog genannt.

## Unterstützte Versionen

Sicherheitsupdates erscheinen für die jeweils neueste Minor-Version. Ältere Versionen erhalten keine Patches, ein Update nach `docs/betriebshandbuch.md` ist der vorgesehene Weg.

## Weitere Unterlagen

- `docs/sicherheit.md` mit Schutzzielen, Vertrauensgrenzen und Bedrohungen
- `docs/sicherheit-audit.md` mit dem letzten Stand der Prüfung der Abhängigkeiten
- `docs/datenschutz.md` zu personenbezogenen Daten, Fristen und Löschung

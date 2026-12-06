# Weitere Artengruppen

Stand 03.12.2026. Neben den Gefäßpflanzen bestimmt Feldblick Bestäuber, Großpilze und Moose gegen eigene Kandidatenlisten (`docs/artengruppen.md`). Für keine dieser Gruppen gibt es einen Prüfsatz. Ihre Artbestimmung ist **nicht gemessen**, weder mit echtem Modell auf der CPU noch auf der GPU. Kennzahlen wie Top-1, Kalibrierung oder Abdeckung der Vorhersagemengen gibt es für sie nicht.

| Artengruppe | Kandidatenliste | Arten | Messung | Gegen den Simulator geprüft |
|---|---|---|---|---|
| Bestäuber (Wildbienen, Schwebfliegen, Tagfalter) | `bestaeuber-de` | 798 | nicht gemessen | Wahl der Liste nach der Markierung, Bestimmung einer Insektenmarkierung als Ausschnitt |
| Großpilze | `grosspilze-de` | 1.495 | nicht gemessen | Wahl der Liste nach dem Motiv der Bildzuordnung |
| Moose | `moose-de` | 499 | nicht gemessen | nur die Regel der Wahl ohne Durchlauf |

Gegen den Simulator und mit kleinen festen Testlisten geprüft sind die Wahl der Liste nach Vorrang, die Festlegung je Projekt und die Bestimmung einer Markierung als Ausschnitt.

- Test `app/tests/test_artengruppen.py::test_listenwahl_nach_vorrang`. Markierung vor Projekt vor Motiv vor Standard, Rückfall bei nicht geladener Liste.
- Test `app/tests/test_artengruppen.py::test_listenwahl_aus_bildzuordnung_und_projekt`. Das Motiv Pilz der Bildzuordnung wählt die Pilzliste, eine Liste des Projekts gilt davor.
- Test `app/tests/test_artengruppen.py::test_insekt_auf_bluete_als_ausschnitt_mit_bestaeuberliste`. Eine Insektenmarkierung wird mit der Bestäuberliste als Ausschnitt bestimmt.
- Test `analyse/tests/test_analysearten.py::test_bildzuordnung_mit_motiven_fuer_die_kandidatenliste`. Der Analyse-Worker liefert mit einem winzigen Ersatzmodell eine Verteilung über die Motive.
- End-to-End-Test `web/e2e/artengruppen.spec.ts`. Im Entwicklungsbetrieb wird ein ergänztes Insekt auf einer Blüte aus der Fotoansicht heraus mit der Bestäuberliste bestimmt, und die Projektleitung legt eine Liste für das Projekt fest.

Nicht geprüft ist, wie gut BioCLIP 2 diese Gruppen bestimmt und wie gut SigLIP 2 die Motive trennt. Die Beschreibungen der Motive sind mit keinem echten Modell erprobt.

## Folgen für Ergebnisse

- Die Kalibrierung aus dem Prüfsatz „Pflanzen Deutschland 2026“ gilt nicht für diese Gruppen. Ihre Bestimmungen tragen den Hinweis „nicht kalibriert“, die Vorhersagemengen enthalten die wahrscheinlichsten Kandidaten ohne Zusage der Abdeckung.
- Die Oberfläche nennt bei jedem Ergebnis die Kandidatenliste und sagt, dass die Gruppe nicht gemessen ist.
- Der Reifegrad der Artbestimmung (`docs/validierung/reifegrad.md`) bezieht sich nur auf die Gefäßpflanzen.

## Was für eine Messung fehlt

- Je Gruppe ein Prüfsatz nach dem Verfahren von Satz 1 (`docs/validierung/pruefsaetze.md`), etwa Fotos mit Forschungsqualität aus GBIF unter CC0 oder CC BY, mit Kalibrier- und Prüfteil, für Bestäuber vorzugsweise Insekten auf Blüten.
- Ein Prüfsatz der Motive aus Nahaufnahmen von Pflanzen, Bestäubern, Pilzen und Moosen.
- Ein Lauf mit echtem Modell auf jedem dieser Sätze und die Übernahme einer Kalibrierung je Gruppe mit `feldblick validierung uebernehmen`.

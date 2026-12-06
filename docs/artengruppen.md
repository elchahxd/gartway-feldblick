# Weitere Artengruppen

Die Artbestimmung wählt standardmäßig unter den Gefäßpflanzen Deutschlands. Für Fotos von Bestäubern, Pilzen und Moosen bringt Feldblick eigene Kandidatenlisten mit. Sie entstehen nach demselben Verfahren wie die Liste der Gefäßpflanzen (`docs/architektur.md`, Abschnitt Artbestimmung). Die Bestimmung selbst ändert sich nicht. BioCLIP 2 vergleicht das Foto mit Texten aus der taxonomischen Kette jeder Art der gewählten Liste (`docs/modellwahl.md`).

## Listen

Jede Liste nennt die nach Zahl der Beobachtungen in GBIF häufigsten Arten einer Gruppe in Deutschland seit dem Jahr 2000, mit Klassifikation aus dem GBIF Backbone und deutschen und englischen Volksnamen aus den Checklisten im GBIF-Artenindex. Liste und Manifest mit Abfrage, Wurzeltaxa, Abrufzeit, Prüfsumme und Quellen liegen in `daten/kandidaten/<kennung>/`. Die Abgrenzung der Gruppen steht in `app/src/feldblick/taxa/candidates.py` (`GROUPS`) und ist in E-249 begründet.

| Artengruppe | Kennung | Abgrenzung über Wurzeltaxa des GBIF Backbone | Arten | Abruf |
|---|---|---|---|---|
| Gefäßpflanzen | `gefaesspflanzen-de` | Tracheophyta | 3.942 | 01.12.2026 |
| Bestäuber | `bestaeuber-de` | Wildbienen als Andrenidae, Apidae, Colletidae, Halictidae, Megachilidae und Melittidae, Schwebfliegen als Syrphidae, Tagfalter als Hesperiidae, Papilionidae, Pieridae, Lycaenidae, Riodinidae und Nymphalidae | 798 | 03.12.2026 |
| Großpilze | `grosspilze-de` | Agaricomycetes, Dacrymycetes, Tremellomycetes und Pezizomycetes | 1.495 | 03.12.2026 |
| Moose | `moose-de` | Bryophyta, Marchantiophyta und Anthocerotophyta | 499 | 03.12.2026 |

Die Bestäuber enthalten die Honigbiene. Sie steht nach Zahl der Beobachtungen an vierter Stelle der Liste, und ohne sie würde jedes Foto einer Honigbiene einer Wildbiene zugeschlagen. Der Namensabgleich von GBIF findet die Superfamilie Papilionoidea nicht im Backbone, deshalb nennt die Liste ihre sechs Familien. Flechten gehören nicht zu den Großpilzen. Gleichnamige Arten unter mehreren Schlüsseln sind wie bei den Gefäßpflanzen zu einem Eintrag zusammengeführt (E-219), deshalb liegen die Zahlen leicht unter der verlangten Größe von 800, 1.500 und 500 Arten.

```bash
feldblick kandidaten bauen --gruppe bestaeuber
feldblick kandidaten laden daten/kandidaten/*/
```

`bauen` nimmt die Gruppen `gefaesspflanzen`, `bestaeuber`, `pilze` und `moose` und ohne `--groesse` die Größe der Gruppe. `laden` übernimmt eine oder mehrere Listen in die Datenbank. Der Entwicklungsbetrieb und die Demo laden alle mitgelieferten Listen.

## Wahl der Liste

Die Regeln stehen in `config/analysewege.yaml` unter `species_lists` (E-250). Für jede Artbestimmung gilt die erste zutreffende Regel.

1. **Markierung.** Stammt der Ausschnitt aus einer Markierung der Objekterkennung, gilt die Liste ihrer Gruppe. Insekten auf Blüten erhalten die Bestäuber, Blüten die Gefäßpflanzen.
2. **Projekt.** Hat die Projektleitung eine Liste festgelegt, gilt sie für alle übrigen Bestimmungen des Projekts, auch für Ausschnitte je Cluster.
3. **Bildzuordnung.** Bei Nahaufnahmen ordnet die Bildzuordnung das Foto mit SigLIP 2 zusätzlich einem Motiv zu (Pflanze, Bestäuber, Pilz, Moos). Erreicht das wahrscheinlichste Motiv mindestens `min_confidence` (Standard 60 Prozent), gilt seine Liste. Die Beschreibungen der Motive stehen deutsch und englisch in der Regeldatei. Das Motiv gilt nur für das ganze Foto, nicht für frei gezogene Ausschnitte.
4. **Standard.** Sonst gilt `default`, die Gefäßpflanzen.

Ist die gewählte Liste nicht geladen, gilt ebenfalls die Standardliste. Auftrag und Ergebnis nennen die Liste, den Grund der Wahl und gegebenenfalls Motiv, Markierung oder die fehlende Liste. Die Fotoansicht zeigt das im Reiter Arten über den Kandidaten.

Eine Liste je Projekt legt die Projektleitung im Projekt unter Artbestimmung fest oder über `PATCH /api/v1/projects/{project_id}` mit `{"candidate_list": "<kennung>"}`. `null` gibt die Wahl an die Bildzuordnung zurück. Die Festlegung gilt für neue Bestimmungen, vorhandene Ergebnisse bleiben. `GET /api/v1/candidate-lists` nennt die geladenen Listen mit Gruppe, Größe, Abruf und den Regeln, die sie wählen.

## Markierung als Ausschnitt bestimmen

Im Reiter Zählung steht in der Tabelle der Markierungen neben jedem Insekt auf einer Blüte der Knopf „Art bestimmen“, allgemein neben jeder Markierung einer Gruppe, deren Liste nicht die Standardliste ist. Er fordert eine Artbestimmung für den Rahmen der Markierung an und wechselt in den Reiter Arten, wo das Ergebnis als Ausschnitt erscheint. Blüten bestimmt wie bisher ein frei gezogener Ausschnitt. Über die Schnittstelle geschieht dasselbe mit `POST /api/v1/photos/{photo_id}/species` und `{"detection_id": "<kennung>"}`.

Der Ausschnitt ist der Rahmen der Markierung mit einem Rand von 10 Prozent je Seite, mindestens 32 Pixel breit und hoch und auf das Foto beschnitten. Verworfene Markierungen lassen sich nicht bestimmen. Das Ergebnis nennt die Markierung mit Kennung, Klasse und Objektsatz.

## Unsicherheit

Für die neuen Gruppen gibt es keinen Prüfsatz. Ihre Wahrscheinlichkeiten sind Modellwerte, die Vorhersagemengen tragen keine Zusage der Abdeckung, und die Oberfläche sagt bei jedem Ergebnis, dass die Gruppe nicht gemessen ist. Eine Kalibrierung gilt nur für die Artengruppe, an deren Prüfsatz sie bestimmt wurde (E-251). Das Vorwissen zählt im Umkreis und im Bundesland die Wurzeltaxa der Liste, sein Gewicht ist die Voreinstellung, solange keine Kalibrierung für die Gruppe vorliegt. Einzelheiten stehen in `docs/unsicherheit.md`, der Stand der Prüfung in `docs/validierung/artengruppen.md`.

## Grenzen

- Arten außerhalb einer Liste schlägt die Bestimmung nicht vor. Die Listen enthalten die häufig beobachteten Arten, seltene Wildbienen und Pilze fehlen.
- Viele Wildbienen, Schwebfliegen, Pilze und Moose lassen sich nach Fotos allein nicht sicher bis zur Art bestimmen. Die Rangstufe Gattung oder Familie ist dort oft der belastbare Vorschlag.
- Ausschnitte kleiner Insekten haben wenige Bildpunkte. Ein Rahmen von 40 Pixeln enthält kaum Merkmale für eine Art.
- Das Motiv der Bildzuordnung ist nicht gemessen. Ein falsches Motiv wählt eine falsche Liste, Fachleute erkennen das an der Angabe über den Kandidaten.

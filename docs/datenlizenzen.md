# Datenlizenzen

Dieses Dokument nennt jede Datenquelle, die Feldblick nutzt, mit Lizenz, Einsatz und der Quellenangabe, die in der Oberfläche, in Belegen und in Exporten erscheint. Lizenzen der Programmpakete stehen in `THIRD_PARTY_LICENSES.md`, die der Modelle in `docs/ki-einsatz.md`.

## Zur Laufzeit

| Quelle | Lizenz | Einsatz | Angezeigte Quellenangabe |
|---|---|---|---|
| ESA WorldCover 10 m 2021 v200 | CC BY 4.0 | Landbedeckung an Fotoorten und Probeflächen | „ESA WorldCover 10 m 2021 v200, CC BY 4.0“ an der Karte, im Beleg die vollständige Zitierweise mit „© ESA WorldCover project 2021, contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium“ und der DOI 10.5281/zenodo.7254221 |
| Grundkarte | nach Wahl des Betreibers, voreingestellt basemap.de unter CC BY 4.0 | Kartendarstellung im Browser | `BASEMAP_ATTRIBUTION`, voreingestellt „© GeoBasis-DE / BKG (Jahr des Datenbezugs) CC BY 4.0“ mit Verweisen auf das BKG und den Lizenztext, immer sichtbar am Kartenrand |
| Zweite Grundkarte, voreingestellt aus | nach Wahl des Betreibers, voreingestellt basemap.world des BKG unter CC BY 4.0, außerhalb Deutschlands mit Daten von OpenStreetMap unter ODbL 1.0 und von Natural Earth | Kartendarstellung im Browser für Ausschnitte außerhalb des Gebiets der ersten Grundkarte, nur mit dem Dienst `basemap_world` | `BASEMAP_WORLD_ATTRIBUTION`, voreingestellt „© basemap.de / BKG (Jahr des Datenbezugs) CC BY 4.0, außerhalb Deutschlands © Open Street Map Mitwirkende ODbL v. 1.0, © OpenMapTiles, Datenquellen“ mit Verweisen auf das BKG, beide Lizenztexte und das Dokument der Datenquellen, immer sichtbar am Kartenrand |
| Umriss Deutschlands als Gebiet von basemap.de | Verwaltungsgebiete 1:250 000 (VG250) des BKG, Datenlizenz Deutschland Namensnennung 2.0 (dl-de/by-2-0) | vereinigt und auf 400 m vereinfacht in `app/src/feldblick/geo/daten/basemap-de.geojson`, entscheidet über Hinweis und zweite Grundkarte | „© BKG (2026) dl-de/by-2-0, Verwaltungsgebiete 1:250 000“ mit dem Vermerk der Bearbeitung in der Datei. Der Umriss wird nicht gezeichnet |
| Schutzgebiete des Bundesamts für Naturschutz | Datenlizenz Deutschland Namensnennung 2.0 (dl-de/by-2-0) | Import der Schutzgebiete, Angabe „laut BfN“ an Fotos und Probeflächen | „Schutzgebiete laut Bundesamt für Naturschutz (BfN), dl-de/by-2-0“ |
| GBIF Backbone Taxonomy | CC BY 4.0 | Kandidatenlisten aller Artengruppen, Abgleich wissenschaftlicher Namen, Artseiten | „GBIF Secretariat. GBIF Backbone Taxonomy“ mit DOI 10.15468/39omei und Abrufdatum |
| Fundmeldungen über GBIF, Zählungen | je Datensatz CC0 1.0, CC BY 4.0 oder CC BY-NC 4.0 | nur Zählungen je Art im Umkreis, im Bundesland und in Deutschland als Vorwissen | „GBIF.org (Abrufdatum) GBIF Occurrence Search“ mit Abfrageadresse im Beleg und als Quelle der Zählungen im Vorwissen |
| Fundmeldungen über GBIF, einzelne Punkte | je Datensatz CC0 1.0 oder CC BY 4.0, gefiltert mit `license=CC0_1_0&license=CC_BY_4_0` | höchstens 100 Meldungen je Art für die drei wahrscheinlichsten Arten als Punkte in der Minikarte, Koordinaten auf vier Nachkommastellen | „Fundmeldungen GBIF.org, CC0 1.0 und CC BY 4.0“ am Kartenrand, im Beleg Abfrageadresse und die Schlüssel der beteiligten Datensätze |
| Gefährdung nach der IUCN Red List über GBIF | CC BY 4.0 | Angabe „laut IUCN Red List über GBIF“ | Kategorie mit Quelle und Abrufdatum |
| Global Biotic Interactions (GloBI) | je Studie | Interaktionen als Verweis mit Zahl der Nachweise | Zitierweise der Studien, bis zu fünf je Partner, und GloBI nach Poelen et al. (2014) |
| Encyclopedia of Life | je Text | nur Verweis auf die Artseite, Texte unter CC BY-SA oder NC werden nicht übernommen | Verweis „Encyclopedia of Life“ |

Fundmeldungen gehen nur als Zahl in die Wahrscheinlichkeiten ein. Einzelne Meldungen zeigt Feldblick nur als Punkte in der Minikarte, und diese Abfrage lässt nur Datensätze unter CC0 1.0 und CC BY 4.0 zu. Eine Meldung mit anderer Lizenz fällt auch dann weg, wenn der Dienst den Filter nicht beachtet. So gelangen Inhalte unter CC BY-NC weder in die Oberfläche noch in Exporte. Die Punkte zeigen deshalb oft nur einen Teil der gezählten Meldungen, die Legende nennt die Zahl der offen lizenzierten Treffer. Wer auch Zählungen aus NC-Datensätzen ausschließen will, braucht denselben Filter in der Umkreissuche.

## Fotos der Nutzerinnen und Nutzer

Jedes Foto trägt Lizenz und Urheber. Zur Wahl stehen CC0 1.0, CC BY 4.0, CC BY-SA 4.0 und „intern“ für Fotos, die die Installation nicht verlassen. Die Voreinstellung legt das Projekt fest. Exporte im Format Darwin Core führen Lizenz und Urheber je Foto in den Medien. Fotos mit „intern“ bleiben auch beim Export mit Fotos im System, der Export nennt ihre Zahl als Hinweis. Bei CC BY und CC BY-SA weist der Upload darauf hin, wenn der Name fehlt.

## Prüfsätze

Die Datenblätter unter `docs/validierung/pruefsaetze/` nennen je Satz Herkunft, Lizenz und Zitierweise. Übernommen werden nur Bilder unter CC0, CC BY oder CC BY-SA, NC und ND werden immer abgewiesen.

| Satz | Quelle | Lizenz |
|---|---|---|
| `pflanzen-de-2026` | iNaturalist Research-grade Observations über GBIF | je Nachweis und Foto, hier nur CC0 1.0 und CC BY 4.0 |
| `baumkronen-neon` | NeonTreeEvaluation Benchmark, Weinstein et al. (2021) | CC BY 4.0 |
| `aufnahmearten` | Satz 1, Satz 2, Eindhoven Wildflower Dataset und Wikimedia Commons | je Datei, nur offene Lizenzen ohne NC und ND |
| `blueten-ewd` | Eindhoven Wildflower Dataset, Schouten et al. (2024) | CC BY 4.0 |
| `belegpakete` | erzeugt aus Satz 1 und den Kontextdiensten | wie die Quellen der Belege |

Der Analyse-Simulator kennt die Beispielfotos der Bildschirmfotos und der Demonstration (`tools/analyse-simulator/src/analyse_simulator/beispiele.json`). Die Tabelle nennt je Foto einen Abdruck, die Art und bei Draufsichten aus dem Eindhoven Wildflower Dataset die Blütenrahmen aus dessen Annotationen. Sie steht deshalb unter CC BY 4.0 mit der Zitierweise des Datensatzes. Die Arten der Nahaufnahmen stammen aus iNaturalist unter CC0 1.0.

## Schriften

Source Sans 3 und Source Code Pro stehen unter der SIL Open Font License 1.1 und werden mit der Oberfläche ausgeliefert. Es gibt keine Schriften von fremden Servern.

## Bilder in diesem Repository

Jedes Bild im Repository gehört zu einer Zeile dieser Tabelle. Die Prüfung vor einer Veröffentlichung vergleicht die Verzeichnisse mit ihr.

| Verzeichnis | Inhalt | Lizenz und Herkunft |
|---|---|---|
| `docs/bilder/` | Bildschirmfotos der Oberfläche aus dem Entwicklungsbetrieb | Apache-2.0 wie der Code. Die gezeigten Fotos stammen aus `web/bildschirmfotos/fotos/` und behalten deren Lizenz. |
| `web/bildschirmfotos/fotos/` | drei Draufsichten aus dem Eindhoven Wildflower Dataset und zwei Nahaufnahmen aus iNaturalist | CC BY 4.0 und CC0 1.0, Urheber und Quelle je Datei in `quellen.json` |
| `docs/validierung/galerie/` | Fotos der Fehlergalerie aus dem Prüfsatz `pflanzen-de-2026` | je Datei in `galerie.json`, nur CC0 1.0 und CC BY 4.0 |
| `docs/validierung/laeufe/` | Diagramme der Validierungsläufe als SVG | Apache-2.0, aus den Kennzahlen des Laufs erzeugt |
| `web/e2e/daten/` | synthetische Fotos der End-to-End-Tests | CC0 1.0, siehe `web/e2e/daten/LIZENZ.md` |
| `web/public/` | Signet und Symbole der installierbaren Web-App | Apache-2.0, eigene Gestaltung |

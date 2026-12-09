# Gartway Feldblick

Feldblick wertet Fotos aus Biodiversitätserhebungen aus. Die Anwendung nimmt Smartphone-Fotos von Wiesen, Blühstreifen, Säumen und Äckern, Draufsichten von Probeflächen und Luftbilder entgegen, ordnet jedes Foto einem passenden Analyseweg zu und bestimmt Pflanzenarten mit kalibrierter Wahrscheinlichkeit und Vorhersagemenge. Sie zählt Blüten und Baumkronen, macht die Feinstruktur der Vegetation mit dichten Bildmerkmalen sichtbar, verknüpft Fundorte mit Geodaten und Biodiversitätsdatenbanken und fasst Erhebungen in einer ökologischen Beschreibung zusammen, deren Aussagen belegt sind. Fachleute prüfen unsichere Ergebnisse, ihre Korrekturen fließen in die Qualitätsmessung ein.

Feldblick wird selbst betrieben, als Webanwendung mit Programmierschnittstelle. Alle Modelle laufen beim Betreiber. Die Bildanalyse nutzt eine GPU, die nur bei Bedarf startet, und läuft ohne GPU auf der CPU. Nur die wahlweise Bildbeschreibung braucht eine GPU.

![Fotoansicht mit Artkandidaten, kalibrierter Wahrscheinlichkeit und Vorhersagemenge](docs/bilder/foto-arten-1440.png)

<sub>Alle Bildschirmfotos stammen aus dem Entwicklungsbetrieb. Ergebnisse kommen dort aus dem Analyse-Simulator, das Band über jeder Seite sagt das. Gemessene Kennzahlen echter Modelle stehen unter [Validierung](#validierung).</sub>

## Was Feldblick kann

| Bereich | Umfang |
|---|---|
| Erhebungen | Projekte, Erhebungen mit Methode und Probeflächen, Upload einzeln und als ZIP mit Prüfung der Fotos, Karte mit Grundkarte, Landbedeckung und Schutzgebieten, Feldmodus für das Telefon ohne Verbindung |
| Fotos | Bildbetrachter mit Zoom, Ebenen und Vergleich per Schieberegler, Aufnahmeart, Artkandidaten mit und ohne Vorwissen aus Fundmeldungen am Ort, Hinweise zur Jahreszeit, Zählung von Blüten und Kronen mit Intervall, Strukturkarte und Cluster, Lebensraumkontext, Belege mit Quelle |
| Begutachtung | Prüfliste nach Unsicherheit und Stichprobe, bestätigen, korrigieren, Zählungen nachbessern, Cluster benennen, ganz mit der Tastatur |
| Auswertung | Artenliste, Dichte mit Konfidenzintervall und ausgewiesenen Annahmen, Zusammensetzung der Vegetation mit Ordination, ökologische Beschreibung mit geprüften Belegen, Export als Darwin-Core-Archiv, CSV und GeoJSON, öffentliche Freigabe mit Schutz sensibler Arten |
| Qualität | Prüfsätze mit Herkunft und Lizenz, Validierungsläufe mit Kalibrierung, Vorhersagemengen und Intervallen, Vergleich von Läufen, Reifegrad je Arbeitsablauf mit Nachweisen |
| Betrieb | GPU nach Bedarf mit Budget und Leerlaufgrenze, Warteschlange, Kosten, Modelle mit Prüfsumme, Systemstatus, Protokoll, Kennzahlen für Prometheus, Benachrichtigung bei Störungen |
| Schnittstelle | REST unter `/api/v1` mit OpenAPI 3.1, API-Schlüssel je Projekt, asynchrone Aufträge mit Idempotenz, Webhooks |

<table>
<tr>
<td width="50%"><img src="docs/bilder/foto-struktur-1440.png" alt="Strukturkarte mit Clustern im Vergleich mit dem Foto"><br><sub>Strukturanalyse. Cluster aus dichten Bildmerkmalen, im Vergleich mit dem Foto und von Fachleuten benannt.</sub></td>
<td width="50%"><img src="docs/bilder/foto-zaehlung-1440.png" alt="Blütenzählung mit Markierungen und Intervall"><br><sub>Zählung. Jede Blüte als Markierung, die sich ergänzen und verwerfen lässt, die Zahl mit Intervall.</sub></td>
</tr>
<tr>
<td><img src="docs/bilder/begutachtung-1440.png" alt="Begutachtung eines unsicheren Ergebnisses"><br><sub>Begutachtung. Unsichere Ergebnisse zuerst, dazu eine Zufallsstichprobe für die Messung im Betrieb.</sub></td>
<td><img src="docs/bilder/auswertung-beschreibung-1440.png" alt="Ökologische Beschreibung mit Belegen"><br><sub>Beschreibung. Jede Aussage verweist auf einen Beleg, die Prüfung markiert Aussagen ohne Beleg.</sub></td>
</tr>
<tr>
<td><img src="docs/bilder/lauf-diagramme-1440.png" alt="Validierungslauf mit Zuverlässigkeitsdiagramm"><br><sub>Validierungslauf. Kalibrierung, Abdeckung der Vorhersagemengen und Genauigkeit gegen Abdeckung.</sub></td>
<td><img src="docs/bilder/betrieb-gpu-1440.png" alt="GPU nach Bedarf mit Warteschlange und Budget"><br><sub>Betrieb. GPU nach Bedarf mit Warteschlange, Kaltstart, Leerlaufgrenze und Budget.</sub></td>
</tr>
</table>

## Schnellstart mit der Demo

Vorausgesetzt sind Docker Engine 25 oder neuer mit Docker Compose 2.24, Make, rund 25 GB freier Platz und eine Verbindung zu Hugging Face für die Modelle. Im Verzeichnis eines Klons dieses Repositorys genügt ein Befehl.

```bash
git clone https://github.com/elchahxd/gartway-feldblick feldblick && cd feldblick
```

```bash
make demo
```

Der erste Start baut die Abbilder, lädt die Modelle mit Prüfsumme und rund 30 Fotos aus offenen Quellen und legt ein Projekt mit drei Erhebungen an. Danach läuft Feldblick unter <http://localhost:8000>. Am Ende nennt `make demo` die Zugänge der drei Demokonten, sie erscheinen nur dort. Die Demo rechnet auf der CPU. Ohne vorberechnetes Demo-Paket brauchen die ersten Ergebnisse deshalb eine Weile, den Fortschritt zeigt die Seite Betrieb. `make demo-ende` hält die Demo an, `make demo-loeschen` entfernt sie samt Daten. Einzelheiten stehen in [docs/installation.md](docs/installation.md#demo).

Führt das Netz über einen Proxy mit eigener Zertifizierungsstelle, scheitert der Bau beim Laden der Pakete. Dann vor `make demo` eine Datei `.env` mit der Zeile `CA_BUNDLE=<Pfad zur PEM-Datei>` anlegen, `make demo` bindet das Zertifikat damit in Bau und Dienste ein (siehe [Betriebshandbuch](docs/betriebshandbuch.md#proxy-und-tls)).

Für die Entwicklung ohne Docker und ohne Modelle startet `make dev` die Anwendung mit Analyse-Simulator und Attrappen der externen Dienste, siehe [CONTRIBUTING.md](CONTRIBUTING.md).

### Rundgang in fünf Minuten

1. **Ein Foto erklärt sich selbst.** Ein Foto der Erhebung „Säume bei Leipzig“ öffnen. Die Ansicht nennt Aufnahmeart, Artkandidaten mit kalibrierter Wahrscheinlichkeit und Vorhersagemenge, Fundmeldungen im Umkreis und die Landbedeckung am Ort, jede Angabe mit Quelle, Modell und Revision. Schutzgebiete kommen erst mit dem Import aus `make geodaten` dazu, die Demo bringt keine mit.
2. **Unsicherheit ist ehrlich.** Unter „Wie die Menge entsteht“ steht, wann die Menge mehr als eine Art enthält. Bei 90 Prozent Niveau ist es meist eine, bei schweren Fotos oder höherem Niveau mehrere. Unsichere Bestimmungen landen in der Begutachtung, statt falscher Gewissheit nennt Feldblick die Menge oder die Gattung.
3. **Struktur wird sichtbar.** Bei einer Draufsicht aus Eindhoven im Reiter Struktur den Vergleich öffnen und den Regler ziehen. Cluster zeigen ihre Flächenanteile und lassen sich benennen.
4. **Zählen ist prüfbar.** Im Reiter Zählung erscheint jede Blüte als Markierung, die Erhebung mit Luftbildern zeigt Baumkronen. Die Auswertung rechnet Dichten mit Konfidenzintervall und nennt ihre Annahmen.
5. **Qualität ist gemessen.** Unter Qualität steht der Reifegrad je Arbeitsablauf mit Nachweisen, die zu den abgelegten Läufen mit echten Modellen führen, dazu Prüfsätze und Validierungsläufe.
6. **Betrieb ist sichtbar.** Die Seite Betrieb zeigt Warteschlange, Modelle mit Prüfsumme, Kosten und den Zustand der GPU.

## Betriebsvarianten

| Variante | Wann sinnvoll | Grundlage |
|---|---|---|
| Ohne GPU | wenige Fotos, Erprobung, Demo, Rechner ohne Grafikkarte | `compose.yml` |
| Eigener Server mit dauerhafter GPU | viele Fotos über das ganze Jahr | `compose.yml` mit `deploy/eigener-server/compose.gpu.yml` |
| GPU nach Bedarf in der Cloud | Erhebungen in Wellen, keine eigene GPU | `deploy/gcp` für Google Compute Engine, `deploy/scaleway` für Scaleway, beide bisher nur im Trockenlauf geprüft |

In allen Varianten läuft die gesamte Anwendung auch ohne GPU. Die GPU startet erst, wenn Aufträge warten, hält ein Budget ein und stoppt nach einer Leerlaufzeit. Installation, Sicherung, Update, Rückfall und Fehlersuche beschreibt das [Betriebshandbuch](docs/betriebshandbuch.md).

## Modelle

| Analyse | Modell | Lizenz |
|---|---|---|
| Bildzuordnung | SigLIP 2 Base, Patch 16, 224 px | Apache-2.0 |
| Artbestimmung | BioCLIP 2, ViT-L/14, mit GPU empfohlen BioCLIP 2.5, ViT-H/14 | MIT |
| Strukturanalyse | DINOv3 ViT-B/16 über vividRGB, ohne Zugang DINOv2 Base | DINOv3 License, DINOv2 Apache-2.0, vividRGB MIT |
| Objekterkennung | OWLv2 Base, Patch 16, Ensemble | Apache-2.0 |
| Baumkronen | DeepForest, RetinaNet mit ResNet-50 | MIT |
| Beschreibung | Qwen3 4B Instruct 2507 in 4 Bit über llama.cpp, oder jedes Modell hinter einem OpenAI-kompatiblen Endpunkt | Apache-2.0 |
| Bildbeschreibung, nur auf Wunsch mit GPU | Qwen3-VL 2B Instruct | Apache-2.0 |

Jede Datei ist mit Revision und SHA-256 in `deploy/modelle.lock` gesperrt. Der Worker prüft beim Start jedes vorhandene und jedes in `ANALYSE_MODELLE` verlangte Modell und startet bei einer Abweichung nicht. Fehlt ein Modell, das nicht verlangt ist, bietet er dessen Analysen nicht an, die Aufträge warten dann auf einen anderen Worker. Gewichte liegen in keinem Abbild und nicht im Repository. Die Wahl begründet [docs/modellwahl.md](docs/modellwahl.md), Einsatz und Grenzen jedes Modells [docs/ki-einsatz.md](docs/ki-einsatz.md).

## Validierung

Jede Zahl stammt aus einem abgelegten Lauf unter [docs/validierung/laeufe](docs/validierung/laeufe) und nennt die Art der Prüfung. Die Zahlen unten sind **mit echtem Modell auf CPU gemessen**. Auf einer GPU ist noch nichts gemessen, das Messpaket dafür liegt unter [deploy/messpaket](deploy/messpaket/README.md).

| Arbeitsablauf | Prüfsatz | Kennzahl | Wert |
|---|---|---|---|
| Artbestimmung mit BioCLIP 2 | 1674 Fotos von 150 Arten aus iNaturalist | Top-1 ohne und mit Vorwissen | 0,920 und 0,968 |
| Artbestimmung mit BioCLIP 2.5 | wie oben | Top-1 ohne und mit Vorwissen | 0,960 und 0,976 |
| Kalibrierung der Artbestimmung | wie oben | ECE vor und nach der Temperaturskalierung | 0,075 und 0,026 |
| Vorhersagemengen nach LAC mit BioCLIP 2 | wie oben | Abdeckung bei 90 % Niveau ohne und mit Vorwissen, mittlere Größe | 0,920 und 0,968, je 1,00 Arten |
| Bildzuordnung mit SigLIP 2 | 166 Fotos in fünf Aufnahmearten, Zuordnung nach Sichtprüfung ohne Fachperson, vorläufig | Genauigkeit | 0,681 |
| Kronenerkennung mit DeepForest | 116 Luftbilder aus NeonTreeEvaluation | F1 bei IoU 0,4 | 0,691 |
| Blütenzählung mit OWLv2 | 36 Draufsichten aus dem Eindhoven Wildflower Dataset | F1 bei IoU 0,4 | 0,385, nur ein grober Hinweis |
| Strukturanalyse mit DINOv3 | 10 Draufsichten aus dem Eindhoven Wildflower Dataset, 2 davon in voller Qualität | Stabilität über Startwerte (ARI), keine Genauigkeit | 0,672 in der Vorschau, 0,852 in voller Qualität |
| Beschreibung mit Qwen3 4B Instruct | 32 konstruierte Belegpakete mit 174 verbotenen Aussagen | belegte Sätze, Zahlentreue, Pakete ohne verbotene Aussage nach der Belegprüfung | 0,963, 1,000 und 1,000, vor der Belegprüfung 5 von 136 Sätzen beanstandet |

Bei einer mittleren Größe von 1,00 Arten entspricht die Abdeckung der Vorhersagemengen der Top-1-Genauigkeit. Der Abgleich über die Kennungen von GBIF und iNaturalist fand kein Bild dieses Prüfsatzes in den Trainingsdaten von BioCLIP 2 oder BioCLIP 2.5. Dasselbe Bild unter anderer Kennung auf einer anderen Plattform erkennt er nicht, die Grenzen nennt [datenueberschneidung.md](docs/validierung/datenueberschneidung.md). Deshalb nennt die Tabelle beide Modelle. BioCLIP 2 ist der Wert ohne GPU, BioCLIP 2.5 der Standard mit GPU. Den Vergleich der Verfahren für Vorhersagemengen zeigt [vorhersagemengen.md](docs/validierung/vorhersagemengen.md).

Die Prüfsätze stammen aus offenen Quellen, Fotos aus Erhebungen im eigenen Einsatzgebiet fehlen noch. Die Genauigkeit im Einsatz liegt deshalb eher darunter, die Begutachtung misst sie je Projekt. Grenzen und Fehlerbilder stehen in [docs/validierung/messung-cpu.md](docs/validierung/messung-cpu.md) und [docs/grenzen.md](docs/grenzen.md), der Reifegrad je Arbeitsablauf in [docs/validierung/reifegrad.md](docs/validierung/reifegrad.md).

## Datenschutz und Sicherheit

- Fotos und Ergebnisse bleiben beim Betreiber. Externe Dienste wie GBIF, GloBI und die Encyclopedia of Life erhalten nur verallgemeinerte Koordinaten und Artnamen, nie Fotos. Der Offline-Betrieb nutzt nur den Zwischenspeicher.
- Beim Upload behält Feldblick nur die Metadaten, die die Auswertung braucht, Seriennummern und Namen fallen weg. Öffentlich freigegebene Fotos erscheinen ohne Metadaten und mit unkenntlich gemachten Personen und Kennzeichen, Orte sensibler Arten nur verallgemeinert. Wie zuverlässig die Erkennung von Personen und Kennzeichen ist, ist mit echtem Modell noch nicht gemessen.
- Rollen je Konto, Zugriff je Projekt über die Mitgliedschaft, API-Schlüssel mit Rechten und Grenze je Minute, Sitzungen mit CSRF-Schutz, Protokoll jeder Änderung.
- Container ohne Root-Rechte mit schreibgeschütztem Dateisystem, Geheimnisse als Dateien statt in der Umgebung, außer dem Schlüssel für Hugging Face im Dienst modelle, Stücklisten im Format CycloneDX.
- Keine Schriften oder Skripte von fremden Servern und keine Telemetrie. Die Grundkarte lädt der Browser vom Kartendienst nach Wahl des Betreibers, voreingestellt basemap.de, oder aus einer lokalen Datei. Außerhalb Deutschlands erklärt ein Hinweis in der Karte die leere Fläche. Wer dort arbeitet, gibt mit `basemap_world` in `EXTERNAL_SERVICES` eine zweite Grundkarte frei, voreingestellt basemap.world des BKG unter CC BY 4.0 mit Daten von OpenStreetMap unter ODbL 1.0. Der Browser sendet dem Kartendienst nur den Kartenausschnitt als Kachelnummern und seine IP-Adresse.

Einzelheiten in [docs/datenschutz.md](docs/datenschutz.md) und [docs/sicherheit.md](docs/sicherheit.md). Sicherheitslücken bitte nach [SECURITY.md](SECURITY.md) melden.

## Dokumentation

| Thema | Datei |
|---|---|
| Bedienung | [docs/anwenderhandbuch.md](docs/anwenderhandbuch.md) |
| Begutachtung | [docs/begutachtungshandbuch.md](docs/begutachtungshandbuch.md) |
| Installation und Demo | [docs/installation.md](docs/installation.md) |
| Betrieb, Sicherung, Update | [docs/betriebshandbuch.md](docs/betriebshandbuch.md) |
| Architektur | [docs/architektur.md](docs/architektur.md) |
| Schnittstelle | [docs/schnittstelle.md](docs/schnittstelle.md), Beschreibung in [docs/openapi.json](docs/openapi.json) |
| Modellwahl und KI-Einsatz | [docs/modellwahl.md](docs/modellwahl.md), [docs/ki-einsatz.md](docs/ki-einsatz.md) |
| Unsicherheit, Kalibrierung, Vorhersagemengen | [docs/unsicherheit.md](docs/unsicherheit.md) |
| Validierung und Messung | [docs/validierung/kennzahlen.md](docs/validierung/kennzahlen.md), [docs/validierung/messung-cpu.md](docs/validierung/messung-cpu.md), [docs/validierung/modellvergleich-artbestimmung.md](docs/validierung/modellvergleich-artbestimmung.md) |
| Grenzen | [docs/grenzen.md](docs/grenzen.md) |
| Datenschutz und Sicherheit | [docs/datenschutz.md](docs/datenschutz.md), [docs/sicherheit.md](docs/sicherheit.md) |
| Datenlizenzen | [docs/datenlizenzen.md](docs/datenlizenzen.md) |
| Gestaltung | [docs/gestaltung.md](docs/gestaltung.md) |
| Wartung und Releases | [docs/wartung-und-releases.md](docs/wartung-und-releases.md) |
| Entscheidungen | [docs/entscheidungen.md](docs/entscheidungen.md) |
| Begriffe | [docs/glossar.md](docs/glossar.md) |

## Prüfstand

Wie viele Tests es je Ebene gibt und wie weit sie die Kernmodule abdecken, steht in [docs/tests.md](docs/tests.md).

`make check` führt Stil, Typen, Lizenzen, Verweise der Dokumente und alle Tests aus. Kein Test braucht Netz, eine GPU oder echte Modelle. Analysen kommen dort aus dem Analyse-Simulator, Beschreibungen aus einem Simulator des Sprachmodells und externe Dienste aus Attrappen. Ein Python-Test, der eine Verbindung nach außen öffnet, schlägt fehl, dafür sorgt `conftest.py` im Wurzelverzeichnis. Die End-to-End-Tests prüfen die Verbindungen des Browsers im Hauptweg.

## Lizenz

Copyright 2026 Chahid El Aaouadi (Gartway)

Feldblick steht unter der [Apache License 2.0](LICENSE). Hinweise zu Bestandteilen Dritter, zur DINOv3 License und zu den Datenquellen stehen in [NOTICE](NOTICE), die Lizenzen aller Pakete in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

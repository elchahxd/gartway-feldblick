# Modellwahl

Dieses Dokument begründet, welche Modelle Feldblick für welche Analyse nutzt. Alle Modelle laufen lokal beim Betreiber. Revision und Prüfsumme jeder Datei stehen in `deploy/modelle.lock`, das Ladeskript `deploy/modelle-laden.sh` lädt nur diese Fassungen. Stand der Recherche ist der 01.12.2026. Lizenzangaben und Revisionen wurden an diesem Tag über die Schnittstelle von Hugging Face abgefragt, alle gesperrten Revisionen entsprachen dem damaligen Hauptzweig.

## Grundsätze

1. **Lizenz.** Gewichte unter Apache-2.0, MIT oder BSD. Einzige Ausnahme sind die DINOv3-Gewichte unter der DINOv3 License. Sie werden nur mit dem Zugang des Betreibers geladen und gelangen weder ins Repository noch in ein Abbild.
2. **Betrieb ohne GPU.** Jedes Modell muss auf der CPU laufen, damit die Demo und kleine Installationen ohne GPU auskommen. Größere Fassungen derselben Familie bleiben eine Option für die GPU.
3. **Offene Schnittstellen.** Jede Analyseart hat eine Schnittstelle in `feldblick_analyse.interfaces`. Eine zweite Umsetzung lässt sich ohne Änderung der Anwendung ergänzen.
4. **Feste Fassungen.** Jede Datei ist mit Revision (Commit auf Hugging Face) und SHA-256 gesperrt. Der Analyse-Worker verweigert den Start bei einer Abweichung.
5. **Rohwerte.** Die Modelle liefern Rohwerte. Kalibrierung, Vorhersagemengen und Hochrechnung rechnet die Anwendung, damit sich diese Schritte ohne neue Bildauswertung ändern lassen.

## Übersicht

| Analyse | Modell | Urheber | Lizenz | Größe der Gewichte | Alternative |
|---|---|---|---|---|---|
| Bildzuordnung | SigLIP 2 Base, Patch 16, 224 px (`google/siglip2-base-patch16-224`) | Google | Apache-2.0 | 1,5 GB | SigLIP 2 So400m (Apache-2.0) für die GPU |
| Artbestimmung | BioCLIP 2, ViT-L/14 (`imageomics/bioclip-2`) | Imageomics Institute | MIT | 1,7 GB | BioCLIP 2.5, ViT-H/14 (MIT, 3,9 GB), genauer und für Worker mit GPU empfohlen |
| Strukturanalyse | DINOv3 ViT-B/16 (`facebook/dinov3-vitb16-pretrain-lvd1689m`) über vividRGB | Meta AI, vividRGB von Masahiro Ryo | DINOv3 License, vividRGB MIT | 0,3 GB | DINOv2 Base (`facebook/dinov2-base`, Apache-2.0) mit derselben Schnittstelle |
| Objekterkennung | OWLv2 Base, Patch 16, Ensemble (`google/owlv2-base-patch16-ensemble`) | Google | Apache-2.0 | 0,6 GB | Grounding DINO Tiny (`IDEA-Research/grounding-dino-tiny`, Apache-2.0) als Vergleich |
| Baumkronen | DeepForest Baumkronen (`weecology/deepforest-tree`), RetinaNet mit ResNet-50 | Weecology Lab | MIT | 0,1 GB | keine mit passender Lizenz und vergleichbarer Prüfung |
| Sprachmodell | Qwen3 4B Instruct 2507, GGUF Q4_K_M (`unsloth/Qwen3-4B-Instruct-2507-GGUF`) | Qwen, Quantisierung von Unsloth | Apache-2.0 | 2,5 GB | jedes Modell hinter einem OpenAI-kompatiblen Endpunkt |

## Begründungen

### Bildzuordnung mit SigLIP 2

Die Bildzuordnung entscheidet, welche Analysen ein Foto erhält, und läuft für jedes Foto auf der CPU. SigLIP 2 ordnet Bilder ohne eigenes Training über Textbeschreibungen zu und versteht Beschreibungen in mehreren Sprachen. Die Basisfassung mit 224 px rechnete im Probelauf auf vier CPU-Kernen 0,31 Sekunden je Bild. Die größere Fassung So400m hat im Bildteil rund 400 statt rund 86 Millionen Parameter und bleibt eine Option für Installationen mit GPU. Hinweise aus den Metadaten (GeoTIFF, Flughöhe, Neigung der Kamera) ergänzen das Modell, weil sie Luftbilder und Draufsichten oft eindeutig kennzeichnen.

### Artbestimmung mit BioCLIP 2

BioCLIP 2 ist ein CLIP-Modell, das auf Bildern des Lebensbaums mit taxonomischen Beschreibungen trainiert wurde. Es bestimmt ohne eigenes Training gegen eine beliebige Kandidatenliste, das passt zur Liste der Gefäßpflanzen Deutschlands. Die Textmerkmale der Liste werden einmal berechnet und zwischengespeichert, je Foto bleibt eine Bildauswertung. Die neuere Fassung BioCLIP 2.5 mit ViT-H/14 steht ebenfalls unter MIT. Im Modellvergleich auf demselben Prüfteil (`docs/validierung/modellvergleich-artbestimmung.md`) bestimmt sie ohne Vorwissen deutlich besser als BioCLIP 2 und ist besser kalibriert, rechnet auf der CPU aber knapp dreimal so lange und braucht gut doppelt so viel Arbeitsspeicher. Entschieden ist seit dem 05.12.2026 BioCLIP 2 auf der CPU und BioCLIP 2.5 auf der GPU (E-284). Die Empfehlung je Einsatz steht unten. Weil BioCLIP 2 auf dem ganzen Lebensbaum trainiert ist, bestimmt dasselbe Modell auch gegen die Listen der Bestäuber, Großpilze und Moose (`docs/artengruppen.md`). Für diese Gruppen ist es nicht gemessen. Welche Liste gilt, wählt unter anderem ein zusätzliches Motiv der Bildzuordnung mit SigLIP 2, das ebenfalls nicht gemessen ist. BioCLIP 2 wird ohne das Paket pybioclip direkt über open_clip geladen, damit keine Abfragen an das Netz entstehen.

### Strukturanalyse mit DINOv3 und vividRGB

Die Strukturanalyse nutzt die Bibliothek vividRGB (MIT, https://github.com/masahiroryo-1988/vividRGB, Fassung 0.1.0). Sie zerlegt Fotos in überlappende Ausschnitte, berechnet dichte Merkmale mit einem festen Encoder, mittelt über Spiegelungen und gruppiert die Merkmale. Die Bibliothek wurde mit DINOv3 ViT-B/16 entwickelt und geprüft. Die DINOv3-Gewichte stehen unter einer eigenen Lizenz mit Zugangsbeschränkung. Feldblick lädt sie deshalb nur mit `HF_TOKEN` des Betreibers. Ohne Token läuft die Strukturanalyse mit DINOv2 Base (Apache-2.0) über dieselbe Schnittstelle, das Ergebnis nennt den genutzten Encoder.

### Objekterkennung mit OWLv2

OWLv2 erkennt Objekte nach Textbeschreibungen wie „gelbe Blüte“ oder „Dolde“ und lässt sich zusätzlich mit Bildbeispielen abfragen. Das passt zur Blütenzählung ohne eigenes Training und zur Erkennung nach Beispielen. Grounding DINO Tiny ist die zweite Umsetzung derselben Schnittstelle und dient dem Vergleich in den Validierungsläufen.

### Baumkronen mit DeepForest

Das Baumkronenmodell von DeepForest ist ein RetinaNet aus torchvision, trainiert auf RGB-Luftbildern mit etwa 10 cm Bodenauflösung. Feldblick lädt die Gewichte direkt in torchvision. Das Paket deepforest selbst wird nicht eingesetzt, weil es GDAL und GEOS mitbringt (siehe E-014).

### Sprachmodell

Die ökologische Beschreibung entsteht über einen OpenAI-kompatiblen Endpunkt. Für den Betrieb ohne externe Dienste nennt die Sperre Qwen3 4B Instruct 2507 in einer 4-Bit-Quantisierung, das mit llama.cpp auf der CPU läuft. Auf dem Prüfsatz der Belegpakete hielt es mit der Belegprüfung alle Regeln ein (`docs/validierung/messung-cpu.md`). Jedes andere Modell hinter einem solchen Endpunkt ist möglich.

## Messungen

Gemessene Kennzahlen stehen ausschließlich in `docs/validierung/`. Der Probelauf in `docs/validierung/probelauf-modelle.md` belegt nur, dass jedes Modell mit den gesperrten Gewichten auf der CPU lädt und rechnet. Er misst keine Qualität.

Die Messung auf der CPU in `docs/validierung/messung-cpu.md` prüft die Wahl gegen die Prüfsätze. Mit echtem Modell auf CPU gemessen ergab sich:

| Analyse | Ergebnis | Folgerung für die Wahl |
|---|---|---|
| Artbestimmung mit BioCLIP 2 | Top-1 0,920, mit Vorwissen 0,968, 0,42 s je Bild mit 4 Threads, 3,7 GB | bleibt Standard, auch ohne GPU tragfähig |
| Artbestimmung mit BioCLIP 2.5 | Top-1 0,960, mit Vorwissen 0,976, 1,17 s je Bild mit 4 Threads, 7,9 GB | genauer, wählbar je Worker und für die GPU empfohlen |
| Artbestimmung mit SigLIP 2 Base als Vergleich | Top-1 0,159, mit Vorwissen 0,427 | für Arten ungeeignet, bleibt Modell der Bildzuordnung |
| Bildzuordnung mit SigLIP 2 Base | Genauigkeit 0,681, Landschaften oft als Schrägaufnahme | bleibt, weil Fehler zu mehr und nicht zu falschen Analysen führen. Die Texte der Klassen sind die erste Stellschraube |
| Kronen mit DeepForest | F1 0,691 bei IoU 0,4 | bleibt, mangels Alternative mit passender Lizenz |
| Blüten mit OWLv2 | F1 0,385, knapp eine Minute je Bild | nur als grober Hinweis geeignet. Bildbeispiele des Projekts oder ein trainiertes Modell sind nötig, bevor Blütenzahlen als Messwert gelten |
| Strukturanalyse mit DINOv3 | Stabilität über Startwerte ARI 0,672 in der Vorschau, 0,852 in voller Qualität, volle Qualität knapp 30 Minuten je Bild auf der CPU | bleibt. Volle Qualität nur auf der GPU, die Vorschau genügt auf der CPU als erster Blick |
| Beschreibung mit Qwen3 4B Instruct | 96,3 Prozent der Sätze belegt, Zahlentreue 1,000, keine verbotene Aussage in 32 Paketen, im Median 73 bis 100 s je Paket mit 2 Threads für das Sprachmodell unter paralleler Last | bleibt für den Betrieb ohne externe Dienste. Die Belegprüfung fängt die fünf beanstandeten Sätze ab, ein größeres Modell ist nicht nötig, um die Regeln einzuhalten |

## Empfehlung je Einsatz

Die Empfehlung gilt für die Artbestimmung. Die übrigen Analysen nutzen in allen Fällen dieselben Modelle. Zeiten auf der GPU sind nicht gemessen, die Einschätzung für die GPU beruht auf der Größe der Modelle und den Zeiten auf der CPU.

| Einsatz | Modell der Artbestimmung | Begründung |
|---|---|---|
| Nur CPU, etwa die Demo oder ein Rechner mit 16 GB | BioCLIP 2 | 0,42 s je Bild und 3,7 GB lassen neben Datenbank, Anwendung und Sprachmodell genug Luft. Mit Vorwissen liegt BioCLIP 2 nur 0,7 Prozentpunkte hinter BioCLIP 2.5, innerhalb der Intervalle |
| Nur CPU mit viel Arbeitsspeicher und ohne Eile | BioCLIP 2.5, wenn 8 GB für den Worker frei sind | höhere Genauigkeit ohne Vorwissen und bessere Kalibrierung, dafür knapp dreimal so lange je Bild und geschätzt rund 18 Minuten beim ersten Auftrag mit einer neuen Liste |
| GPU nach Bedarf | BioCLIP 2.5 auf dem Worker der GPU, BioCLIP 2 auf dem Worker der CPU | die Zeit fällt auf der GPU kaum ins Gewicht. Fotos ohne GPU bestimmt weiter BioCLIP 2. Jedes Ergebnis nennt sein Modell, gemischte Ergebnisse bleiben unterscheidbar |
| GPU im Dauerbetrieb | BioCLIP 2.5 | beste gemessene Genauigkeit und Kalibrierung, die Größe ist auf einer GPU mit 16 GB kein Hindernis |

Entschieden ist die Zeile „GPU nach Bedarf“ und für einen Server mit GPU die Zeile „GPU im Dauerbetrieb“ (E-284). Die Vorlagen setzen dafür `ANALYSE_BEVORZUGT_GPU=bioclip-2.5-vith14`. Mit `deploy/eigener-server/compose.gpu.yml` lädt der Dienst `modelle` die Gewichte von BioCLIP 2.5 mit, auf einer GPU-Instanz in Google Cloud das Startskript.

Für einen Worker auf der CPU lädt der Betreiber die Gewichte ausdrücklich, weil sie nicht zur Grundausstattung gehören. Im Compose geht das über den Dienst `modelle`, ohne Compose mit `deploy/modelle-laden.sh --nur bioclip-2.5-vith14`.

```bash
docker compose run --rm modelle laden --nur bioclip-2.5-vith14
```

Danach setzt er die Einstellung am Worker. Im Compose steht sie in `.env`, für den Worker auf der CPU als `ANALYSE_BEVORZUGT`, für den Worker mit dauerhafter GPU als `ANALYSE_BEVORZUGT_GPU`. Auf einer GPU-Instanz nach Bedarf steht `ANALYSE_BEVORZUGT` in der Datei aus `FELDBLICK_GPU_KONFIG`, und die Gewichte liegen im Modellverzeichnis der Instanz. Fehlen sie, nutzt der Worker den Standard.

```bash
ANALYSE_BEVORZUGT=bioclip-2.5-vith14
```

Eine Kalibrierung für BioCLIP 2.5 bringt die Anwendung mit. Der Server spielt sie beim ersten Start ein, neben der von BioCLIP 2 (`docs/validierung/kalibrierung.md`). Ein eigener Validierungslauf lässt sich danach als neue Fassung übernehmen (`docs/qualitaet.md`). Sie ersetzt nur die Fassung des Modells, das der Lauf gerechnet hat.

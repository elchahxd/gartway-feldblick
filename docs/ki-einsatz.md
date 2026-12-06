# Einsatz von KI-Modellen

Dieses Dokument nennt jedes Modell, das Feldblick zur Laufzeit nutzt, mit Herkunft, Lizenz, Zweck, verarbeiteten Daten, Ort der Verarbeitung und Grenzen. Die Begründung der Wahl steht in `docs/modellwahl.md`.

## Gemeinsame Regeln

- **Ort.** Alle Bildmodelle laufen im Analyse-Worker beim Betreiber, auf der CPU oder auf einer GPU-Instanz des Betreibers. Fotos verlassen die Installation nicht.
- **Kein Training.** Eingaben werden nicht zum Training oder Nachtraining verwendet. Korrekturen von Fachleuten dienen nur der Qualitätsmessung und der Kalibrierung, also der Wahl von Temperatur, Schwellen und Gewichten.
- **Vorschläge.** Jede Modellausgabe ist ein automatisch erstellter Vorschlag mit Wahrscheinlichkeit, Vorhersagemenge oder Intervall. Fachleute bestätigen oder korrigieren.
- **Nachvollziehbarkeit.** Jedes Ergebnis speichert Modell, Revision, Parameter, Startwert, Codeversion und Gerät.
- **Sprachmodell.** Das Sprachmodell erhält nur strukturierte Analyseergebnisse mit Belegen, keine Fotos. Ein Endpunkt außerhalb der Installation ist nur mit `ALLOW_EXTERNAL_LLM=true` zulässig und erscheint dann im Systemstatus.

## Modelle

| Modell | Herkunft und Lizenz | Zweck | Verarbeitete Daten | Ort | Grenzen |
|---|---|---|---|---|---|
| SigLIP 2 Base (`google/siglip2-base-patch16-224`) | Google, Apache-2.0 | Bildzuordnung in Nahaufnahme, Draufsicht, Schrägaufnahme, Landschaft und Luftbild | Foto, auf 224 mal 224 Pixel verkleinert, Textbeschreibungen der Klassen | Analyse-Worker, CPU | Zuordnung ohne eigenes Training. Ungewöhnliche Perspektiven können verwechselt werden, deshalb sind Korrekturen vorgesehen. |
| BioCLIP 2 (`imageomics/bioclip-2`) | Imageomics Institute, MIT | Artbestimmung gegen eine Kandidatenliste | Foto oder Bildausschnitt, wissenschaftliche und volkstümliche Namen der Kandidaten | Analyse-Worker, CPU oder GPU | Kennt nur Arten der Liste. Ähnliche Arten derselben Gattung können verwechselt werden. Ohne Kalibrierung sind die Rohwerte keine Wahrscheinlichkeiten. |
| BioCLIP 2.5 (`imageomics/bioclip-2.5-vith14`) | Imageomics Institute, MIT, für die GPU mitgeladen, sonst auf Wunsch | Artbestimmung auf dem Worker mit GPU (`ANALYSE_BEVORZUGT_GPU`) und auf Workern mit `ANALYSE_BEVORZUGT`, sonst im Modellvergleich | wie BioCLIP 2 | Analyse-Worker, empfohlen auf der GPU | wie BioCLIP 2. Auf der CPU knapp dreimal so langsam und rund 8 GB Arbeitsspeicher. Der Stichtag der Trainingsdaten ist nicht genannt, die Gewichte stammen vom 10.02.2026. |
| DINOv3 ViT-B/16 (`facebook/dinov3-vitb16-pretrain-lvd1689m`) | Meta AI, DINOv3 License, Zugang nur mit Token des Betreibers | Dichte Bildmerkmale für die Strukturanalyse | Ausschnitte des Fotos | Analyse-Worker, GPU, auf der CPU in Vorschauqualität | Farben der Strukturkarte zeigen Bildmerkmale, keine Arten. Cluster brauchen eine Benennung durch Fachleute. |
| DINOv2 Base (`facebook/dinov2-base`) | Meta AI, Apache-2.0 | Alternative für die Strukturanalyse ohne DINOv3-Zugang | wie DINOv3 | wie DINOv3 | wie DINOv3. Die Ergebnisse beider Encoder sind nicht direkt vergleichbar. |
| OWLv2 Base Ensemble (`google/owlv2-base-patch16-ensemble`) | Google, Apache-2.0 | Erkennung von Blüten, Blütenköpfen, Dolden und Insekten nach Beschreibung oder Beispiel | Foto in Kacheln, Textbeschreibungen oder Bildbeispiele | Analyse-Worker, GPU oder CPU | Kleine und verdeckte Blüten können übersehen werden. Die Zählung trägt deshalb ein Intervall und lässt sich korrigieren. |
| Grounding DINO Tiny (`IDEA-Research/grounding-dino-tiny`) | IDEA Research, Apache-2.0 | Vergleich zur Objekterkennung in Validierungsläufen | wie OWLv2 | Analyse-Worker | nur für den Vergleich vorgesehen |
| DeepForest Baumkronen (`weecology/deepforest-tree`) | Weecology Lab, MIT | Baumkronen in RGB-Luftbildern | Ausschnitte von Luftbildern mit 400 mal 400 Pixeln | Analyse-Worker, GPU oder CPU | Trainiert für etwa 10 cm Bodenauflösung. Dichte, sich überlappende Kronen können zu einer Krone zusammenfallen. |
| Qwen3-VL 2B Instruct (`Qwen/Qwen3-VL-2B-Instruct`) | Qwen, Apache-2.0, nur auf Wunsch geladen | Kurze Bildbeschreibung als ungeprüfter Beleg | Foto, auf höchstens 896 Pixel Kantenlänge verkleinert | Analyse-Worker, GPU | Beschreibt, was es sieht, ohne Prüfung. Die Beschreibung trägt in der ökologischen Beschreibung nie allein eine Art oder eine Zahl. |
| Qwen3 4B Instruct 2507, Q4_K_M (`unsloth/Qwen3-4B-Instruct-2507-GGUF`) | Qwen, Apache-2.0, quantisiert von Unsloth | Ökologische Beschreibung aus belegten Analyseergebnissen | strukturierte Ergebnisse mit Belegen, keine Fotos | Sprachmodell-Endpunkt beim Betreiber | Kleines Modell. Jede Aussage wird gegen die Belege geprüft, nicht belegte Sätze werden verworfen. |

## Bibliotheken

| Bibliothek | Lizenz | Einsatz |
|---|---|---|
| PyTorch und torchvision | BSD-3-Clause | Laufzeit der Bildmodelle, RetinaNet für die Baumkronen |
| transformers | Apache-2.0 | SigLIP 2, DINOv2, DINOv3, OWLv2, Grounding DINO |
| open_clip | MIT | BioCLIP 2 und BioCLIP 2.5 |
| vividRGB | MIT | Strukturanalyse mit dichten Merkmalen |
| safetensors | Apache-2.0 | Laden der Gewichte ohne ausführbaren Code |

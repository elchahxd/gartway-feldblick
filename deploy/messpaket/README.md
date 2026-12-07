# Messpaket für einen Rechner mit GPU

Das Messpaket wiederholt die Validierungsläufe der Messung auf der CPU auf einem Rechner mit NVIDIA-GPU. Es misst Laufzeit je Bild und Art, Durchsatz, belegten Speicher der GPU und den Kaltstart des Workers und rechnet bei eingetragenem Stundenpreis die Kosten je 100 Fotos. Ergebnis sind `docs/validierung/messung-gpu.md` mit `messung-gpu.json`, ein Archiv mit allen Berichten und Protokollen und ein Demo-Paket mit vorberechneten Ergebnissen der Demofotos.

Der Stand dieses Skripts ist **gegen den Simulator geprüft**. Ein Lauf auf einer echten GPU steht aus, siehe Abschnitt Offene Schritte.

## Voraussetzungen

- Linux mit NVIDIA-Treiber ab 570 und dem NVIDIA Container Toolkit, `nvidia-smi` muss die GPU zeigen
- Docker mit BuildKit, `uv`, `curl`, `tar` und `git`
- eine Kopie dieses Repositorys, das Skript läuft aus dessen Wurzel
- nach Schätzung etwa 40 GB freier Platz für Abbilder, Modelle, Prüfsatzbilder und Demofotos
- ein Zugangsschlüssel für Hugging Face in `HF_TOKEN`, mit freigegebenem Zugang zu DINOv3

Hinter einem Proxy mit eigener Zertifizierungsstelle nennt `CA_BUNDLE` die Datei des Zertifikats. Das Skript gibt sie beim Bau als Build-Geheimnis weiter.

## Aufruf

```bash
read -rs HF_TOKEN && export HF_TOKEN
deploy/messpaket/messung.sh --preis 0,98
```

Der Preis ist der Stundenpreis der GPU-Instanz in Euro laut Preisliste des Anbieters zum Zeitpunkt der Messung. Ohne `--preis` bleibt die Spalte der Kosten leer. Weitere Schalter zeigt `--hilfe`.

Eine größere Beschreibung als mit Qwen3-4B auf der CPU ist möglich, wenn ein OpenAI-kompatibler Endpunkt mit einem größeren Modell läuft, etwa vLLM auf derselben GPU:

```bash
deploy/messpaket/messung.sh --sprachmodell-url http://127.0.0.1:8000/v1 --sprachmodell-name qwen3-14b
```

Ein Trockenlauf ohne GPU und ohne Modelle prüft, dass alle Schritte durchlaufen:

```bash
deploy/messpaket/messung.sh --simulator
```

Er schreibt `docs/validierung/messung-gpu-simulator.md`. Titel, Tabellen und JSON tragen dort den Vermerk Simulator-Lauf. Keine Zahl daraus beschreibt ein Modell oder eine GPU.

## Ablauf

1. Voraussetzungen prüfen. Ohne `nvidia-smi` oder ohne `HF_TOKEN` bricht das Skript ab.
2. Python-Umgebung aus `uv.lock` einrichten.
3. Abbild `feldblick-analyse:gpu` mit PyTorch für CUDA 12.8 bauen und prüfen, dass PyTorch darin die GPU sieht. Das Abbild der Datenbank entsteht nur, wenn es fehlt.
4. Modelle mit dem Befehl `laden` des Analyse-Abbilds in das Volume `feldblick-messung-modelle` laden. Jede Datei wird gegen die Prüfsumme aus `deploy/modelle.lock` geprüft.
5. Eine leere Datenbank in einem eigenen Container starten, Passwort, Sitzungsgeheimnis und Worker-Token zufällig erzeugen und migrieren.
6. Bilder der Prüfsätze mit `feldblick pruefsaetze holen` genau nach den Manifesten im Repository laden. Jede Datei braucht die Prüfsumme aus dem Manifest. Danach Prüfsätze und Kandidatenliste in die Datenbank übernehmen.
7. Anwendung, App-Worker und Sprachmodell starten. Das Sprachmodell ist dasselbe gepinnte Abbild von llama.cpp wie in `compose.yml`.
8. Den Analyse-Worker dreimal starten und je Start die Zeit bis zur Meldung `worker_bereit` messen. Ab hier zeichnet `nvidia-smi` einmal je Sekunde den belegten Speicher auf.
9. Die Validierungsläufe der Messung auf der CPU mit `config/validierung/standard.yaml` wiederholen, dazu die Strukturanalyse in voller Qualität auf allen Bildern mit `config/validierung/gpu-struktur-voll.yaml`.
10. Die Demo in derselben Datenbank einrichten, warten, bis alle Demofotos gerechnet sind, und das Demo-Paket schreiben. Auf der GPU rechnet die Strukturanalyse der Demofotos in voller Qualität.
11. `feldblick validierung messung` schreibt den Bericht aus den abgelegten Läufen, der Aufzeichnung von `nvidia-smi` und den gemessenen Starts.
12. Berichte, Läufe und Protokolle als Archiv ablegen.

## Ergebnisse

| Datei | Inhalt |
|---|---|
| `docs/validierung/messung-gpu.md` und `.json` | Bericht mit Läufen, Laufzeit je Bild, Durchsatz, Speicher, Kaltstart und Kosten |
| `~/feldblick-messpaket/messpaket-<Zeit>-gpu.tar.gz` | Bericht, Berichte aller Läufe mit Diagrammen, Speicheraufzeichnung und Protokolle |
| `~/feldblick-messpaket/demo-paket-<Zeit>-gpu.tar.gz` | Demo-Paket mit den Ergebnissen der Worker für die Demofotos |

Das Demo-Paket übernimmt eine eingerichtete Demo mit diesen zwei Befehlen. Der erste reicht das Archiv in den Container, der zweite übernimmt es.

```bash
docker compose -p feldblick-demo -f compose.yml -f compose.demo.yml exec -T app sh -c 'cat > /tmp/demo-paket.tar.gz' < demo-paket.tar.gz
```

```bash
docker compose -p feldblick-demo -f compose.yml -f compose.demo.yml exec app feldblick demo-paket importieren /tmp/demo-paket.tar.gz
```

Danach zeigt die Demo die Ergebnisse, ohne selbst zu rechnen. Alternativ liegt der entpackte Ordner `demo-paket` unter `daten/demo/paket`, dann übernimmt ihn schon die Einrichtung.

Der Arbeitsordner unter `~/feldblick-messpaket/<Zeit>-gpu` enthält zusätzlich den Ordner `geheim` mit Passwörtern und Worker-Token dieses Laufs. Er gehört nicht in das Archiv und kann nach dem Lauf gelöscht werden.

## Wiederholbarkeit

Jeder Lauf beginnt mit einer neuen, leeren Datenbank und räumt Container und Prozesse auch nach einem Abbruch ab. Modelle, Prüfsatzbilder, Demofotos und der Zwischenspeicher der Textmerkmale bleiben in ihren Volumes und Ordnern, ein zweiter Lauf prüft sie nur. Konfiguration, Startwerte, Modellrevisionen und Code-Version stehen in jedem Lauf.

## Offene Schritte

In der Entwicklungsumgebung gab es keine GPU. Gegen den Simulator geprüft sind alle Schritte bis auf diese, die erst auf einem Rechner mit GPU laufen.

| Schritt | Stand |
|---|---|
| Bau von `feldblick-analyse:gpu` mit CUDA 12.8 und Prüfung von `torch.cuda` | nicht geprüft |
| Laden der Modelle mit `HF_TOKEN`, darunter DINOv3 | auf der CPU geprüft, im Volume des Messpakets nicht geprüft |
| Validierungsläufe mit echten Modellen auf der GPU | nicht geprüft |
| Aufzeichnung von `nvidia-smi` und Speicher im Bericht | nicht geprüft, das Einlesen der Aufzeichnung prüft ein Test |
| Kaltstart des Workers mit Prüfung der Modelldateien | nicht geprüft, im Trockenlauf misst er den Simulator |
| Beschreibung mit einem größeren Modell über `--sprachmodell-url` | nicht geprüft |
| Demo-Paket mit Ergebnissen der GPU | nicht geprüft, im Trockenlauf mit Ergebnissen des Simulators |
| Kosten je 100 Fotos | nicht geprüft, sie hängen vom eingetragenen Preis ab |

# Installation mit Docker Compose

Feldblick läuft in Containern. Schritt für Schritt mit allen Einstellungen, Sicherung, Update und Fehlersuche beschreibt `docs/betriebshandbuch.md` den Betrieb. Dieses Dokument beschreibt den Betrieb nach `compose.yml`, die Demo nach `compose.demo.yml` und die End-to-End-Tests nach `compose.test.yml`. Vorausgesetzt sind Docker Engine 25 oder neuer und Docker Compose 2.24 oder neuer.

## Abbilder

| Abbild | Inhalt | Bau |
|---|---|---|
| `feldblick-app:<Version>` | Schnittstelle mit gebauter Oberfläche, App-Worker, Befehlszeile | `deploy/app/Dockerfile` |
| `feldblick-analyse:<Version>-cpu` | Analyse-Worker mit PyTorch für die CPU | `deploy/analyse/Dockerfile` |
| `feldblick-analyse:<Version>-gpu` | Analyse-Worker mit PyTorch für CUDA, `--build-arg VARIANTE=cu128` | `deploy/analyse/Dockerfile` |
| `feldblick-db:16-<Version>` | PostgreSQL 16 mit PostGIS und pgvector | `deploy/db/Dockerfile` |
| llama.cpp-Server | Sprachmodell auf der CPU, Abbild mit fester Prüfsumme | `ghcr.io/ggml-org/llama.cpp:server@sha256:…` |

Jedes eigene Abbild trägt die Version im Tag und Version und Commit als Label `org.opencontainers.image.version` und `org.opencontainers.image.revision`. Compose setzt sie aus `FELDBLICK_VERSION` und `FELDBLICK_COMMIT`, `make demo` nimmt den Commit aus Git. Jedes Abbild baut genau ein Dienst, `geheimnisse` die Anwendung und `modelle` den Analyse-Worker, die übrigen Dienste nutzen es. Hinter einem Proxy mit eigener Zertifizierungsstelle reicht `deploy/ca-bundle.yml` das Zertifikat aus `CA_BUNDLE` an den Bau weiter. Modellgewichte gehören nicht in ein Abbild. Sie liegen im Volume `modelle` und werden bei jedem Start gegen `deploy/modelle.lock` geprüft.

Alle Container laufen ohne Root-Rechte und mit schreibgeschütztem Dateisystem. Die Anwendung und der Analyse-Worker laufen als Nutzer 10001, die Datenbank als `postgres`, das Sprachmodell als `nobody`. Beschreibbar sind nur die Volumes und `/tmp`.

## Betrieb

```bash
docker compose up -d --build
```

startet Datenbank, Anwendung und App-Worker. Der Analyse-Worker auf der CPU und das Sprachmodell kommen mit Profilen dazu.

```bash
docker compose --profile analyse --profile sprachmodell up -d --build
```

Beim ersten Start legt der Dienst `geheimnisse` Datenbankpasswort, Adresse der Datenbank, Sitzungsgeheimnis, Worker-Token und dessen Hash als Dateien im Volume `geheim` an. Die Dienste lesen sie über die Variablen `NAME_FILE`, etwa `SESSION_SECRET_FILE`. In der Umgebung der Container, in `docker inspect` und im Protokoll stehen sie nicht. Ein zweiter Start ändert vorhandene Dateien nicht. Jede Variable der Konfiguration lässt sich so aus einer Datei lesen.

Die Anwendung prüft beim Start ihre Konfiguration, wartet auf die Datenbank und führt die Migrationen aus. `/health/live` antwortet, sobald der Prozess läuft, `/health/ready` erst, wenn die Datenbank erreichbar ist. Compose startet App-Worker und Analyse-Worker erst, wenn `/health/ready` antwortet.

Der Dienst `modelle` lädt fehlende Modellgewichte nach der Sperre und prüft jede Datei mit SHA-256. Modelle mit eingeschränktem Zugang wie DINOv3 lädt er nur mit `HF_TOKEN`, ohne Schlüssel bleiben sie aus und der Worker nutzt die übrigen.

Einstellungen stehen in einer Datei `.env` neben `compose.yml`.

| Variable | Voreinstellung | Bedeutung |
|---|---|---|
| `APP_URL` | `http://localhost:8000` | Adresse, unter der die Oberfläche erreichbar ist |
| `FELDBLICK_PORT` | `8000` | Port auf localhost |
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_CONTEXT_TOKENS` | Sprachmodell aus dem Profil | Endpunkt des Sprachmodells |
| `GPU_PROVIDER` | `none` | `gce` oder `scaleway` für eine GPU nach Bedarf |
| `ANALYSE_QUEUES` | `CPU,GPU` | Ohne GPU übernimmt der Worker auf der CPU auch die Aufträge für die GPU |
| `ANALYSE_THREADS`, `LLM_THREADS` | `4` | Kerne für Analyse und Sprachmodell |
| `OFFLINE_MODE` | `false` | Externe Dienste nur aus dem Zwischenspeicher |
| `HF_TOKEN` | leer | Schlüssel für Modelle mit eingeschränktem Zugang |

Das erste Konto der Administration entsteht mit

```bash
docker compose exec app feldblick konto anlegen --email admin@example.org --rolle administration
```

Das Passwort fragt der Befehl ab, es erscheint nicht auf dem Bildschirm.

Einen Analyse-Worker auf einem anderen Rechner verbindet das Worker-Token aus dem Volume.

```bash
docker compose exec app cat /geheim/worker_token
```

## Proxy

Alle Ports sind nur an localhost gebunden. Von außen führt ein Proxy mit TLS zur Anwendung. `deploy/proxy/Caddyfile` und `deploy/proxy/nginx.conf` sind Beispiele mit Weiterleitung auf HTTPS, HSTS, 200 MB für Uploads und langen Zeitgrenzen. Der Proxy setzt `X-Forwarded-For` selbst und übernimmt keinen Wert des Browsers. Die Anwendung vertraut diesem Kopf, weil nur Prozesse auf demselben Rechner den Port erreichen.

## Daten und Sicherung

| Volume | Inhalt |
|---|---|
| `db` | Datenbank |
| `daten` | Fotos, Ableitungen, Ergebnisse der Worker, Exporte |
| `geheim` | Geheimnisse aus dem Dienst `geheimnisse` |
| `modelle` | Modellgewichte nach der Sperre |

Die Volumes überstehen `docker compose down` und jeden Neustart. Eine Sicherung umfasst einen Abzug der Datenbank mit `pg_dump` und das Volume `daten`. Das Volume `geheim` gehört in eine getrennte Sicherung mit eingeschränktem Zugriff.

## Demo

```bash
make demo
```

startet die Demo aus einem frischen Klon mit einem Befehl. Sie nutzt `compose.yml` mit der Ergänzung `compose.demo.yml` unter dem festen Projektnamen `feldblick-demo`, mit eigenen Volumes und mit Analyse und Sprachmodell auf der CPU. Die Ziele der Demo übergeben den Namen mit `docker compose -p`, ein `COMPOSE_PROJECT_NAME` in Umgebung oder `.env` ändert daran nichts. `make demo-loeschen` trifft deshalb nie die Volumes einer Instanz. Der Dienst `demo` lädt etwa 30 Fotos aus offenen Quellen nach `daten/demo/manifest.json` mit Prüfsumme, übernimmt die Kandidatenliste und legt ein Projekt mit drei Erhebungen an. Das Manifest stellt `tools/demo/manifest_bauen.py` aus den Manifesten der Prüfsätze zusammen, die Auswahl ist fest.

| Erhebung | Fotos | Quelle |
|---|---|---|
| Säume bei Leipzig | 14 Nahaufnahmen blühender Pflanzen | iNaturalist, je Foto Lizenz und Urheber |
| Blühflächen im Raum Eindhoven | 8 Draufsichten | Eindhoven Wildflower Dataset |
| Baumkronen am Standort San Joaquin | 8 Luftbilder als GeoTIFF mit Probeflächen | NeonTreeEvaluation Benchmark |

Zwei der drei Erhebungen liegen außerhalb Deutschlands. Die Demo gibt deshalb die zweite Grundkarte frei (`basemap_world`, voreingestellt basemap.world des BKG), solange `EXTERNAL_SERVICES` in `.env` nichts anderes nennt. Ohne sie steht in diesen Karten der Hinweis, dass basemap.de nur Deutschland abdeckt.

Jedes Foto zeigt Lizenz und Urheber. Über jeder Seite steht das Band „Demonstration mit Fotos aus offenen Quellen“. Die Orte stehen so, wie die Quelle sie liefert. Nennt sie nur ein Gebiet, steht der Ort verallgemeinert auf der Mitte einer Rasterzelle, die Genauigkeit sagt, wie grob.

Es gibt drei Demokonten mit zufälligen Passwörtern.

| Konto | Rollen |
|---|---|
| `erfassung@example.org` | Erfassung und Begutachtung |
| `projektleitung@example.org` | Projektleitung |
| `administration@example.org` | Administration |

Die Passwörter erscheinen nur einmal am Ende von `make demo` auf der Konsole. Im Protokoll eines Containers stehen sie nicht, die Einrichtung schreibt sie in eine Datei im Volume `geheim`. Neue Passwörter gibt `docker compose -p feldblick-demo -f compose.yml -f compose.demo.yml exec app feldblick demo zugaenge`.

Liegt in `daten/demo/paket` ein Demo-Paket mit vorberechneten Ergebnissen, übernimmt die Einrichtung dessen Ergebnisse über dieselbe Übernahme wie die Lieferung eines Workers, mit Modell, Revision, Parametern, Startwert und Codeversion des Laufs, der sie erzeugt hat. Sonst rechnet der Analyse-Worker die Fotos im Hintergrund. Den Fortschritt zeigt die Ansicht Betrieb unter Warteschlange, jedes Foto zeigt seinen Stand. `make demo-paket` schreibt die Ergebnisse einer laufenden Demo als Paket.

`make demo-ende` hält die Demo an, die Daten bleiben. `make demo-loeschen` entfernt sie samt Volumes.

## End-to-End-Tests in Containern

```bash
make e2e-container
```

baut eine Prüfumgebung mit Playwright, Chromium und den Paketen des Arbeitsbereichs ohne die Bildmodelle und führt die End-to-End-Tests gegen den Entwicklungsbetrieb aus. Analyse-Simulator, Sprachmodell-Simulator und Dienst-Attrappen laufen darin, die Datenbank kommt als eigener Container. Nichts verlässt die Container.

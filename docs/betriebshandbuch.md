# Betriebshandbuch

Dieses Handbuch richtet sich an Personen, die Feldblick installieren und betreiben. Es setzt Erfahrung mit Linux und Docker voraus, aber keine Kenntnis des Codes. Jede Variante führt Schritt für Schritt von einem leeren Verzeichnis bis zur geprüften Instanz. Die Befehle stehen so da, wie sie in einer Shell auf dem Rechner laufen, Werte in spitzen Klammern sind zu ersetzen.

Wie Wartung, Tests und Releases ablaufen, beschreibt `docs/wartung-und-releases.md`. Die Bedienung der Seite Betrieb beschreibt `docs/betrieb.md`.

## Bausteine

Feldblick besteht aus Diensten nach `compose.yml`. Profile schalten die rechenintensiven Dienste dazu.

| Dienst | Aufgabe | Profil |
|---|---|---|
| `geheimnisse` | legt beim ersten Start Datenbankpasswort, Sitzungsgeheimnis und Worker-Token als Dateien im Volume `geheim` an und endet | immer |
| `db` | PostgreSQL 16 mit PostGIS und pgvector | immer |
| `app` | Oberfläche und Schnittstelle auf Port 8000, prüft beim Start die Konfiguration und führt die Migrationen aus | immer |
| `app-worker` | leichte Aufträge wie Lebensraumkontext, Exporte, GPU-Steuerung und Löschjob | immer |
| `modelle` | lädt fehlende Modellgewichte nach `deploy/modelle.lock`, prüft jede Datei mit SHA-256, meldet die Zahl der geprüften Dateien und endet | `analyse` oder `sprachmodell` |
| `analyse` | Analyse-Worker auf der CPU | `analyse` |
| `sprachmodell` | llama.cpp-Server mit Qwen3 4B für Beschreibungen | `sprachmodell` |
| `analyse-gpu` | Analyse-Worker mit CUDA, nur mit `deploy/eigener-server/compose.gpu.yml` | `analyse` |

Alle Container laufen ohne Root-Rechte mit schreibgeschütztem Dateisystem. Beschreibbar sind nur die Volumes und `/tmp`. Die Anwendung ist nur an `127.0.0.1` gebunden, von außen führt ein Proxy mit TLS zu ihr.

Das Compose-Projekt heißt immer `feldblick`, gleich in welchem Verzeichnis `compose.yml` liegt. Ein neues Verzeichnis mit derselben `.env` nutzt deshalb dieselben Container und Volumes, darauf beruht das Update. Eine zweite Instanz auf demselben Rechner, etwa zum Testen, braucht in ihrer `.env` einen eigenen Namen mit `COMPOSE_PROJECT_NAME=<Name>` und einen eigenen `FELDBLICK_PORT`. Ohne eigenen Namen liefe sie auf den Daten des Betriebs. Die Abbilder heißen `feldblick-app:<Version>`, `feldblick-analyse:<Version>-cpu` und `feldblick-db:16-<Version>`. Alle Instanzen eines Rechners mit derselben Version teilen sie sich.

## Voraussetzungen

| | Ohne GPU | Eigener Server mit GPU | GPU nach Bedarf |
|---|---|---|---|
| Rechner der Anwendung | Linux x86-64, 4 Kerne, 16 GB Arbeitsspeicher, 40 GB freier Platz | wie ohne GPU, dazu eine NVIDIA-GPU mit mindestens 16 GB Speicher | Web-Instanz wie ohne GPU, die GPU-Instanz mit NVIDIA L4 startet nur bei Bedarf |
| Software | Docker Engine 25 oder neuer, Docker Compose 2.24 oder neuer, `curl`, `git` oder `tar` | dazu NVIDIA-Treiber und NVIDIA Container Toolkit | dazu `gcloud` oder `scw` auf dem Rechner, von dem aus eingerichtet wird |
| Netz beim ersten Start | Docker Hub und `ghcr.io` für Grundabbilder, PyPI und npm für den Bau, `huggingface.co` für die Modelle. Hinter einem Proxy mit eigener Zertifizierungsstelle siehe Schritt 3 der Variante ohne GPU | wie ohne GPU | wie ohne GPU, dazu die Schnittstellen des Anbieters |
| Netz im Betrieb | nur die freigegebenen Informationsdienste, siehe Abschnitt Externe Dienste | wie ohne GPU | wie ohne GPU, dazu die Schnittstelle des Anbieters für Start und Stopp |
| Name und Zertifikat | ein DNS-Name für den Proxy, etwa `feldblick.example.org` | wie ohne GPU | wie ohne GPU |

Der Platzbedarf setzt sich zusammen aus etwa 5 GB für die Abbilder, etwa 7,9 GB für die Gewichte der Modelle, die `modelle` von selbst lädt, und bis zu 16,1 GB mit allen Modellen der Sperrdatei, also auch BioCLIP 2.5 und Qwen3-VL, etwa 8 GB für den Bau-Zwischenspeicher von Docker nach dem ersten Bau und den Fotos. Unter etwa 12 GB freiem Platz scheitert schon der erste Bau mit `no space left on device`. Jedes Update braucht beim Bau vorübergehend weitere 8 bis 10 GB, wenn der Zwischenspeicher vorher geleert wurde, mit Zwischenspeicher deutlich weniger. `docker builder prune -f` gibt den Zwischenspeicher frei, macht aber das nächste Update länger und größer. Der Befehl leert den Zwischenspeicher aller Projekte des Rechners. Auf einem Rechner, auf dem noch andere bauen, schränkt `docker builder prune -f --filter until=24h` ihn auf ältere Einträge ein. Ein Foto mit seinen Ableitungen braucht etwa das Dreifache seiner Dateigröße. Die Modelle brauchen im laufenden Betrieb etwa 8 GB Arbeitsspeicher, das Sprachmodell davon etwa 3 GB.

## Betriebsvarianten

| Variante | `GPU_PROVIDER` | Wann sinnvoll | Grundlage |
|---|---|---|---|
| Ohne GPU | `none` | wenige Fotos, Erprobung, Demo, Rechner ohne Grafikkarte | `compose.yml` |
| Eigener Server mit dauerhafter GPU | `none` | viele Fotos über das ganze Jahr, eigene Hardware | `compose.yml` mit `deploy/eigener-server/compose.gpu.yml` |
| GPU nach Bedarf in der Cloud | `gce` oder `scaleway` | Erhebungen in Wellen, keine eigene GPU | `deploy/gcp` oder `deploy/scaleway` |

In allen Varianten läuft die gesamte Anwendung auch ohne GPU. Leichte Analysen wie Aufnahmeart und Lebensraumkontext laufen immer auf der CPU. Artbestimmung, Zählung und Strukturanalyse stehen in der Warteschlange GPU. Ohne GPU übernimmt sie der Worker auf der CPU, deutlich langsamer. Wie lange ein Foto auf der CPU braucht, steht in `docs/validierung/messung-cpu.md`.

Die Anzeige im Kopf der Anwendung nennt die Variante. Ohne GPU steht dort „Analyse auf der CPU“, mit dauerhafter GPU „GPU ohne Steuerung“ oder „GPU arbeitet“ und mit GPU nach Bedarf der Zustand der Instanz. „Analyse ohne Worker“ heißt, dass kein Worker die Warteschlange GPU bedient. Hinter dem Zustand steht die Zahl der wartenden Aufträge dieser Warteschlange, dieselbe wie unter Betrieb. Die Zuordnung beschreibt `docs/betrieb.md` im Abschnitt „Anzeige der Analyse“.

### Variante ohne GPU

1. Ein leeres Verzeichnis anlegen und den Quellstand eines Releases hineinlegen, entweder als Archiv

   ```bash
   mkdir feldblick && tar xzf feldblick-<version>.tar.gz -C feldblick && cd feldblick
   ```

   oder mit git

   ```bash
   git clone --branch v<version> https://github.com/elchahxd/gartway-feldblick feldblick && cd feldblick
   ```

   Gibt es für den gewünschten Stand noch keinen Tag, den Zweig klonen und den Commit mit `git rev-parse --short HEAD` notieren. Er gehört in Schritt 2 nach `FELDBLICK_COMMIT` in `.env`. Für Wiederherstellung und Rückfall wird genau dieser Commit mit `git checkout <Commit>` ausgecheckt, denn der Zweig kann inzwischen weitergezogen sein.

2. Die Einstellungen aus der Vorlage übernehmen.

   ```bash
   cp .env.example .env
   ```

   In `.env` mindestens `APP_URL` auf die Adresse setzen, unter der Browser die Anwendung aufrufen, etwa `https://feldblick.example.org`. Für einen Versuch nur auf diesem Rechner bleibt `http://localhost:8000`, ein Proxy ist dann nicht nötig. Ist Port 8000 belegt, `FELDBLICK_PORT` ändern und `APP_URL` mitziehen. Alle übrigen Zeilen dürfen bleiben, wie sie sind. Der Abschnitt Konfiguration erklärt jede Variable.

3. Zwei Lagen brauchen eine Ergänzung zu `compose.yml`. Sie steht in `.env` in der Zeile `COMPOSE_FILE`, mehrere Dateien durch Doppelpunkte getrennt. Compose liest die Zeile bei jedem Befehl, alle Befehle dieses Handbuchs gelten dann unverändert.

   - **Modellgewichte liegen schon in einem Ordner**, etwa von einer anderen Installation übernommen. In `.env` `MODELLE_ORDNER=<absoluter Pfad>` setzen und `deploy/modelle-ordner.yml` in `COMPOSE_FILE` aufnehmen. Der Dienst `modelle` prüft dann die vorhandenen Dateien und lädt nur fehlende in diesen Ordner nach. Der Ordner muss für alle Nutzer lesbar sein, denn `modelle` und `analyse` laufen als Nutzer 10001, `sprachmodell` als Nutzer 65534. Zum Nachladen muss er außerdem dem Nutzer 10001 gehören. Beides richtet `sudo chown -R 10001:10001 <Ordner> && sudo chmod -R a+rX <Ordner>` ein. Fehlt das Leserecht, startet `sprachmodell` in einer Schleife neu und meldet `failed to open GGUF file … (Permission denied)`. Ohne Ordner lädt `modelle` die Gewichte beim ersten Start aus dem Netz in ein Volume.
   - **Das Netz führt über einen Proxy mit eigener Zertifizierungsstelle**, wie in manchen Firmennetzen. In `.env` `CA_BUNDLE=<Pfad zur PEM-Datei>` setzen und `deploy/ca-bundle.yml` in `COMPOSE_FILE` aufnehmen. Die Datei muss alle nötigen Wurzelzertifikate enthalten, auch das des Proxys, und für alle Nutzer lesbar sein. Am einfachsten ist die Sammlung des Systems, nachdem das Zertifikat des Proxys dort aufgenommen wurde, unter Debian und Ubuntu `/etc/ssl/certs/ca-certificates.crt`. Die Ergänzung reicht die Datei an die Bauschritte weiter und im Betrieb an `modelle`, `app` und `app-worker`, die damit Modellgewichte nachladen und die Informationsdienste abrufen. In den Schichten der Abbilder landet sie nicht. `make demo` nimmt mit `CA_BUNDLE` in `.env` zusätzlich `deploy/ca-bundle-demo.yml` auf, damit auch der Dienst `demo` seine Fotos laden kann. Ohne diese Angabe bricht der Bau mit `invalid peer certificate: UnknownIssuer` ab, und im Betrieb meldet `modelle` `CERTIFICATE_VERIFY_FAILED`, während unter Externe Dienste alle Dienste „nicht erreichbar“ zeigen.
   - **Das Netz verlangt einen Proxy mit Adresse.** Docker nimmt ihn aus `~/.docker/config.json` unter `proxies` und reicht `HTTP_PROXY`, `HTTPS_PROXY` und `NO_PROXY` an Bau und Container weiter. `NO_PROXY` muss die Dienste untereinander ausnehmen, also mindestens `localhost,127.0.0.1,app,db,sprachmodell`. Ein Proxy, der ohne Adresse im Netz mitliest, braucht nur die Zertifizierungsstelle aus dem Punkt davor.

   Mit beiden Ergänzungen lautet die Zeile

   ```bash
   COMPOSE_FILE=compose.yml:deploy/modelle-ordner.yml:deploy/ca-bundle.yml
   ```

   Wer die Profile nicht in jeden Befehl schreiben will, setzt zusätzlich `COMPOSE_PROFILES=analyse,sprachmodell`. Die Befehle unten nennen die Profile trotzdem, doppelt schadet nicht. Modelle mit eingeschränktem Zugang wie DINOv3 lädt `modelle` nur mit `HF_TOKEN`. Ohne Schlüssel nutzt die Strukturanalyse DINOv2.

4. Abbilder bauen und alle Dienste starten.

   ```bash
   docker compose --profile analyse --profile sprachmodell up -d --build
   ```

   Der erste Bau dauert je nach Rechner und Netz 10 bis 30 Minuten, das Laden der Modelle ebenso lange. Jedes Abbild baut genau ein Dienst, die übrigen nutzen es. Den Fortschritt der Modelle zeigt

   ```bash
   docker compose logs -f modelle
   ```

   Der Befehl endet mit Strg+C, die Dienste laufen weiter. Zum Schluss nennt `modelle` in einer Zeile, wie viele Dateien der Sperrdatei neu geladen wurden, schon vorhanden waren, mangels `HF_TOKEN` übersprungen wurden oder fehlerhaft sind, alle mit SHA-256 geprüft, und endet. Gezählt werden Dateien, nicht Modelle, ein Modell besteht meist aus mehreren Dateien. Mit vorhandenem Modellordner geschieht das nach wenigen Sekunden. Analyse-Worker und Sprachmodell starten erst, wenn `modelle` erfolgreich geendet hat.

5. Warten, bis alle Dienste laufen.

   ```bash
   docker compose --profile analyse --profile sprachmodell ps
   ```

   `app`, `db` und `sprachmodell` stehen dann auf `healthy`, `app-worker` und `analyse` auf `running`. `geheimnisse` und `modelle` sind mit `exited (0)` beendet und erscheinen nur mit `ps -a`.

6. Das erste Konto der Administration anlegen. Der Befehl fragt das Passwort zweimal ab, es erscheint nicht auf dem Bildschirm und muss mindestens 12 Zeichen haben. Gibt es das Konto schon, endet der Befehl mit Code 2 und ändert nichts.

   ```bash
   docker compose exec app feldblick konto anlegen --email <E-Mail-Adresse> --rolle administration --name "<Name>"
   ```

   Ohne Terminal, etwa in einem Skript, kommt das Passwort aus der Umgebungsvariable `FELDBLICK_PASSWORT` der aufrufenden Shell.

   ```bash
   docker compose exec -T -e FELDBLICK_PASSWORT app feldblick konto anlegen --email <E-Mail-Adresse> --rolle administration --name "<Name>"
   ```

7. Die Kandidatenlisten der Artbestimmung übernehmen. Sie liegen im Abbild. Die Liste der Gefäßpflanzen nennt etwa 4000 Arten, dazu kommen Listen für Bestäuber, Großpilze und Moose (`docs/artengruppen.md`).

   ```bash
   docker compose exec app feldblick kandidaten laden /app/daten/kandidaten/gefaesspflanzen-de /app/daten/kandidaten/bestaeuber-de /app/daten/kandidaten/grosspilze-de /app/daten/kandidaten/moose-de
   ```

8. Die Instanz prüfen.

   ```bash
   curl -fsS http://127.0.0.1:8000/health/ready
   ```

   antwortet mit `{"status":"ok"}`, bei geändertem `FELDBLICK_PORT` unter diesem Port.

   ```bash
   docker compose exec app feldblick pruefen
   ```

   zeigt je Baustein „in Ordnung“, „Hinweis“ oder „fehlt“ und nennt bei „fehlt“ den nächsten Schritt. Der Befehl endet mit dem Code 1, solange etwas fehlt. Ein „Hinweis“ beim Sprachmodell heißt, dass Beschreibungen noch nicht entstehen können, alles andere läuft. Direkt nach dem Start steht dieser Hinweis etwa eine Minute lang da, bis das Sprachmodell sein Modell geladen hat.

9. Den Proxy mit TLS einrichten, wie im Abschnitt Proxy und TLS beschrieben. Für einen Versuch unter `localhost` entfällt dieser Teil. Danach im Browser `APP_URL` aufrufen, mit dem Konto aus Schritt 6 anmelden, unter Projekte ein Projekt und darin eine Erhebung anlegen und ein Foto hochladen. Die Fotoansicht zeigt zuerst die Aufnahmeart, dann nach und nach Artkandidaten und Zählung.

   Auf der CPU braucht das Zeit. Die Aufnahmeart erscheint nach etwa einer Minute. Der erste Auftrag der Artbestimmung nach dem Start berechnet einmalig die Textmerkmale aller Arten der Kandidatenliste, die folgenden gehen schneller. Wie viel Rechenzeit das auf vier freien Kernen kostet, steht in `docs/validierung/messung-cpu.md`. Teilen sich andere Programme die Kerne, dauert es ein Vielfaches. Dass der Auftrag arbeitet und nicht hängt, zeigt `docker compose logs -f analyse`. Dauert ein Schritt länger als 30 Sekunden, schreibt der Worker alle 30 Sekunden eine Zeile wie `textmerkmale modell=bioclip-2 fertig=1536 von=3942 sekunden=95`. Bis der Worker einen Auftrag übernimmt, zeigt die Fotoansicht dessen Position in der Warteschlange. Die Strukturkarte entsteht von selbst nur bei Draufsichten und Luftbildern, der Lebensraumkontext nur für Fotos mit Aufnahmeort.

   Ohne Bildschirm, etwa auf einem Server, gelingt dieselbe Prüfung über die Schnittstelle. `deploy/beispiele/api-beispiel.py` legt mit einem API-Schlüssel Projekt und Erhebung an, lädt ein Foto hoch und wartet auf die Ergebnisse. Den Schlüssel legt das Konto der Administration unter Konten an, der Abschnitt Konten und API-Schlüssel beschreibt das.

### Variante eigener Server mit dauerhafter GPU

1. Prüfen, dass Docker die GPU sieht.

   ```bash
   nvidia-smi
   ```

   ```bash
   docker info --format '{{json .Runtimes}}'
   ```

   Die zweite Ausgabe enthält `nvidia`. Fehlt sie, ist das NVIDIA Container Toolkit nicht eingerichtet.

2. Schritte 1 bis 3 der Variante ohne GPU ausführen. In `.env` zusätzlich `ANALYSE_QUEUES=CPU` setzen, damit der Worker auf der CPU die Aufträge der GPU nicht vorwegnimmt, und `deploy/eigener-server/compose.gpu.yml` in `COMPOSE_FILE` aufnehmen, etwa

   ```bash
   COMPOSE_FILE=compose.yml:deploy/eigener-server/compose.gpu.yml
   ```

3. Abbilder bauen und starten, mit dem zusätzlichen Worker für die GPU.

   ```bash
   docker compose --profile analyse --profile sprachmodell up -d --build
   ```

4. Schritte 5 bis 9 der Variante ohne GPU ausführen. `feldblick pruefen` zeigt die Warteschlange GPU dann bedient von `analyse-gpu`.

Die GPU läuft in dieser Variante dauernd. Die Anwendung startet und stoppt nichts und zählt keine Kosten für die GPU, `GPU_PRICE_EUR_HOUR` bleibt 0. Weitere Hinweise stehen in `deploy/eigener-server/README.md`.

### Variante GPU nach Bedarf in der Cloud

Eine kleine Web-Instanz läuft dauernd mit allen Diensten der Variante ohne GPU, aber mit `ANALYSE_QUEUES=CPU`. Eine GPU-Instanz startet nur, wenn Aufträge für die GPU warten. Die Anwendung startet sie über die Schnittstelle des Anbieters, der Worker darauf holt die Aufträge über HTTPS und meldet nach `ANALYSE_LEERLAUF_MINUTEN` Leerlauf, danach fährt die Instanz herunter. Unabhängig davon stoppt die Anwendung die Instanz nach `GPU_IDLE_MINUTES` ohne Auftrag, nach `GPU_HEARTBEAT_TIMEOUT_MINUTES` ohne Herzschlag und nach `GPU_MAX_SESSION_MINUTES`.

**Google Cloud.** Die Einrichtung übernehmen sechs Skripte in `deploy/gcp`, die ohne Schalter nur ihre Befehle ausgeben.

1. Die Vorlage der Einstellungen kopieren und ausfüllen, mit Projekt, Abrechnungskonto, Region, DNS-Name, Maschinentypen, Leerlauf, Budget und dem Stundenpreis der GPU-Instanz laut Preisliste.

   ```bash
   cp deploy/gcp/einstellungen.beispiel.env deploy/gcp/einstellungen.env
   ```

2. Die ganze Befehlsfolge ansehen.

   ```bash
   deploy/gcp/alle.sh
   ```

3. Ausführen. Das Skript hält vor dem Anlegen der GPU-Instanz an, bis der Stapel auf der Web-Instanz läuft.

   ```bash
   deploy/gcp/alle.sh --ausfuehren
   ```

4. Den DNS-Eintrag auf die ausgegebene Adresse setzen. Caddy auf der Web-Instanz holt das Zertifikat selbst. Das erste Konto der Administration legt der letzte Befehl von Schritt 4 der Skripte an.

5. Auf der Web-Instanz die Kandidatenliste übernehmen und prüfen, wie in Schritt 7 und 8 der Variante ohne GPU, mit `-f compose.yml -f compose.gcp.yml` nach `docker compose`. `feldblick pruefen` zeigt die Warteschlange GPU als „GPU nach Bedarf über gce“.

Was jedes Skript anlegt und welche Rechte die Dienstkonten bekommen, steht in `deploy/gcp/README.md`.

**Scaleway.** Dieselbe Arbeitsweise mit einer Instanz mit NVIDIA L4. Die Schritte mit der Befehlszeile `scw` stehen in `deploy/scaleway/README.md`. Die Anwendung braucht dort `GPU_PROVIDER=scaleway`, `SCALEWAY_ZONE`, `SCALEWAY_SERVER_ID` und den geheimen Schlüssel als Datei, siehe Abschnitt Schlüssel als Datei.

Die Skripte für beide Anbieter sind mit shellcheck und im Trockenlauf geprüft, gegen echte Konten der Anbieter nicht.

## Konfiguration

### Wo Einstellungen stehen

Einstellungen stehen in der Datei `.env` neben `compose.yml`. Die Vorlage `.env.example` nennt jede Variable mit Erläuterung. Compose liest `.env` bei jedem Befehl. Eine Änderung wirkt nach

```bash
docker compose --profile analyse --profile sprachmodell up -d
```

Compose startet dabei nur die Dienste neu, deren Einstellungen sich geändert haben.

Datenbankadresse, Sitzungsgeheimnis und Worker-Token setzt `compose.yml` selbst aus dem Volume `geheim`. Die Zeilen `DATABASE_URL`, `SESSION_SECRET`, `WORKER_TOKENS` und `DATA_DIR` in `.env` gelten nur für einen Betrieb ohne Container und haben mit Compose keine Wirkung. Jede andere Variable der Anwendung gelangt nur dann in den Container, wenn sie in `.env` steht. Sonst gilt die Voreinstellung der Anwendung.

Die Anwendung prüft ihre Konfiguration beim Start. Ist ein Wert ungültig, startet sie nicht und nennt im Protokoll die Variable und den erlaubten Bereich, nie den Wert.

### Schlüssel als Datei

Jede Variable `NAME` lässt sich statt aus der Umgebung aus einer Datei lesen, deren Pfad `NAME_FILE` nennt. Schlüssel wie `SCALEWAY_SECRET_KEY` und `LLM_API_KEY` gehören nicht in `.env`, sondern als Datei in das Volume `geheim`. Der folgende Befehl liest den Schlüssel von der Eingabe und legt ihn mit den Rechten der Anwendung ab.

```bash
docker compose run --rm --no-deps -T --entrypoint sh geheimnisse -c 'umask 027 && cat > /geheim/scaleway_secret_key' < <Datei mit dem Schlüssel>
```

Danach in `.env` die Zeile `SCALEWAY_SECRET_KEY_FILE=/geheim/scaleway_secret_key` setzen und die Dienste neu starten. Für einen Schlüssel des Sprachmodells gilt dasselbe mit `llm_api_key` und `LLM_API_KEY_FILE`.

### Geheimnisse nicht ausgeben

Einige Befehle zeigen Passwörter und Schlüssel im Klartext, in der Konsole, im Protokoll einer CI oder in einem Fehlerbericht. `docker compose config` setzt alle Werte aus `.env` ein, deshalb immer mit `--no-interpolate` aufrufen. `env`, `printenv`, `export -p` und `set -x` geben alle Umgebungsvariablen oder jeden eingesetzten Wert aus. Für die Fehlersuche genügen die Namen, etwa `grep -o '^[A-Z_]*' .env`. Ein Schlüssel in der Befehlszeile, etwa `curl -H "Authorization: Bearer …"` mit eingesetztem Wert, steht für die Dauer des Aufrufs in der Prozessliste. Kopfzeilen mit Schlüssel gehen deshalb über die Standardeingabe (`-H @-`) oder eine Datei mit engen Rechten. Die Prüfung `tools/sicherheit/ausgaben.py` läuft in `make lint` und in der CI und scheitert, wenn ein Skript, eine Compose-Datei, ein Workflow oder ein Codeblock der Anleitungen einen solchen Befehl oder eine Kopfzeile mit Schlüssel aus einer Variable enthält.

### Variablen für Docker Compose

Diese Variablen wertet nur Compose aus, die Anwendung sieht sie nicht.

| Variable | Voreinstellung | Bedeutung |
|---|---|---|
| `FELDBLICK_PORT` | `8000` | Port auf `127.0.0.1`, an den die Anwendung gebunden ist |
| `FELDBLICK_VERSION` | `0.1.2` | Version im Namen und Label der Abbilder, Grundlage für Update und Rückfall. Die Seite Betrieb und `/metrics` zeigen diesen Wert |
| `FELDBLICK_COMMIT` | `unbekannt` | Commit als Label der Abbilder, angezeigt auf der Seite Betrieb. `deploy/update.sh` und `deploy/rollback.sh` setzen ihn selbst. Bei der ersten Installation `git rev-parse --short HEAD` eintragen |
| `ANALYSE_THREADS` | `4` | Kerne für den Analyse-Worker auf der CPU |
| `ANALYSE_QUEUES` | `CPU,GPU` | Warteschlangen des Workers auf der CPU, mit GPU nach Bedarf oder eigenem GPU-Worker `CPU` |
| `ANALYSE_BEVORZUGT` | leer | Modelle, die der Worker auf der CPU statt des Standards nutzt, etwa `bioclip-2.5-vith14` (`docs/modellwahl.md`) |
| `ANALYSE_BEVORZUGT_GPU` | `bioclip-2.5-vith14` | dasselbe für den Worker mit GPU aus `deploy/eigener-server/compose.gpu.yml`. Der Dienst `modelle` lädt dieses Modell mit |
| `LLM_THREADS` | `4` | Kerne für das Sprachmodell |
| `FORWARDED_ALLOW_IPS` | `gateway` | Absender, deren `X-Forwarded-For` die Anwendung übernimmt. `gateway` steht für das Gateway der Brücke von Docker, über das der Proxy auf demselben Rechner ankommt. Läuft der Proxy in einem Container im selben Netz, seine Adresse oder sein Netz angeben |
| `HF_TOKEN` | leer | Schlüssel für Modelle mit eingeschränktem Zugang, nur für den Dienst `modelle` |
| `COMPOSE_FILE` | `compose.yml` | Compose-Dateien durch Doppelpunkte getrennt, etwa `compose.yml:deploy/modelle-ordner.yml` |
| `COMPOSE_PROFILES` | keine | Profile durch Kommas getrennt, etwa `analyse,sprachmodell` |
| `COMPOSE_PROJECT_NAME` | `feldblick` | Name des Compose-Projekts, nur für eine zweite Instanz auf demselben Rechner ändern |
| `MODELLE_ORDNER` | keine | absoluter Pfad der Modellgewichte, nur mit `deploy/modelle-ordner.yml` |
| `CA_BUNDLE` | keine | PEM-Datei einer eigenen Zertifizierungsstelle für den Bau, nur mit `deploy/ca-bundle.yml` |
| `REGISTRY` | keine | Registry der Abbilder, nur mit `deploy/gcp/compose.gcp.yml` |

### Variablen der Anwendung

Grundlagen

| Variable | Voreinstellung | Bedeutung |
|---|---|---|
| `APP_URL` | `http://localhost:8000` | öffentliche Adresse, so wie Browser sie aufrufen. Grundlage für Verweise, Cookies und die Prüfung der Herkunft von Anfragen |
| `DATABASE_URL` | aus `geheim` | Verbindung zu PostgreSQL 16 mit PostGIS und pgvector |
| `SESSION_SECRET` | aus `geheim` | Geheimnis für Sitzungen und signierte Adressen, mindestens 32 Zeichen |
| `DATA_DIR` | `/daten` | Verzeichnis für Originale, Ableitungen, Ergebnisse und Exporte |
| `WORKER_TOKENS` | aus `geheim` | SHA-256-Hashes der Worker-Token, durch Kommas getrennt |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` oder `ERROR` |
| `INSTANCE_CONFIG_FILE` | Voreinstellungen im Code | Startwerte der fachlichen Einstellungen als YAML, Vorlage `config/instanz.example.yaml` |
| `ANALYSIS_PATHWAYS_FILE` | `config/analysewege.yaml` | Regeln der Analysewege je Aufnahmeart |
| `OBJECT_SETS_FILE` | `config/objekte.yaml` | Objektsätze der Objekterkennung |
| `PRUEFSAETZE_DIR` | `DATA_DIR/pruefsaetze` | Bilddateien der Prüfsätze für Validierungsläufe |

GPU

| Variable | Voreinstellung | Bedeutung |
|---|---|---|
| `GPU_PROVIDER` | `none` | `none` für keinen oder einen dauernd laufenden GPU-Worker, `gce`, `scaleway`, `simulator` nur für Tests |
| `GPU_IDLE_MINUTES` | `10` | Minuten ohne Auftrag bis zum Stopp der GPU-Instanz, 1 bis 240 |
| `GPU_BUDGET_EUR_MONTH` | `30` | Monatsbudget in Euro, danach startet keine GPU mehr |
| `GPU_PRICE_EUR_HOUR` | `0` | Stundenpreis der GPU-Instanz, Grundlage der Kosten. Ohne Preis gibt es keine Budgetsperre |
| `GPU_MAX_SESSION_MINUTES` | `240` | Höchstdauer einer GPU-Sitzung, 5 bis 1440 |
| `GPU_HEARTBEAT_TIMEOUT_MINUTES` | `15` | Frist ohne Herzschlag, nach der ein Worker als getrennt gilt und die Instanz stoppt |
| `GPU_SIMULATOR_START_SECONDS` | `5` | Startzeit der simulierten Instanz, nur mit `simulator` |
| `GCE_PROJECT`, `GCE_ZONE`, `GCE_INSTANCE` | keine | Projekt, Zone und Name der GPU-Instanz in Google Cloud |
| `GCE_CREDENTIALS_FILE` | keine | Schlüsseldatei eines Dienstkontos. Auf einer Instanz in Google Cloud entfällt sie, die Anmeldung läuft über den Metadatendienst |
| `SCALEWAY_ZONE`, `SCALEWAY_SERVER_ID` | keine | Zone und ID der GPU-Instanz bei Scaleway |
| `SCALEWAY_SECRET_KEY` | keine | geheimer Schlüssel der IAM-Anwendung, nur als Datei über `SCALEWAY_SECRET_KEY_FILE` |

Sprachmodell

| Variable | Voreinstellung | Bedeutung |
|---|---|---|
| `LLM_BASE_URL` | `http://sprachmodell:8080/v1` | OpenAI-kompatibler Endpunkt |
| `LLM_MODEL` | `qwen3-4b-instruct-2507` | Name des Modells am Endpunkt |
| `LLM_CONTEXT_TOKENS` | `8192` | Kontextlänge des Modells, 1024 bis 1048576 |
| `LLM_EMBEDDING_MODEL` | keine | Modell für Einbettungen am selben Endpunkt, für die Suche in Berichten. Ohne Modell sucht sie nur im Volltext. |
| `LLM_API_KEY` | keine | Schlüssel des Endpunkts, nur als Datei über `LLM_API_KEY_FILE` |
| `LLM_MAX_CONCURRENCY` | `1` | gleichzeitige Anfragen an den Endpunkt |
| `LLM_TIMEOUT_SECONDS` | `600` mit Compose, sonst `180` | Zeitgrenze je Anfrage |
| `ALLOW_EXTERNAL_LLM` | `false` | Ein Endpunkt außerhalb des eigenen Netzes ist nur mit `true` erlaubt. Dann verlassen Belegpakete mit Analyseergebnissen die Instanz, nie Fotos |

Externe Dienste und Grenzen

| Variable | Voreinstellung | Bedeutung |
|---|---|---|
| `EXTERNAL_SERVICES` | alle außer `basemap_world` | erlaubte Dienste aus `gbif`, `globi`, `eol`, `worldcover`, `basemap`, `basemap_world`, `bfn`, `webhooks`, durch Kommas getrennt, oder `keine` |
| `OFFLINE_MODE` | `false` | nur der Zwischenspeicher wird genutzt, lässt sich auf der Seite Betrieb nicht abschalten |
| `WEBHOOK_HOSTS` | leer | Hosts, an die Webhooks gehen dürfen. Leer heißt keine Webhooks |
| `BETREIBER_KONTAKT` | leer | Kontakt des Betreibers im User-Agent aller Anfragen an externe Dienste, etwa eine E-Mail-Adresse. Leer nennt der User-Agent nur das Projekt |
| `GBIF_API_URL` | `https://api.gbif.org/v1` | Adresse der GBIF-API |
| `WORLDCOVER_URL` | ESA WorldCover 2021 auf AWS | Kacheln der Landbedeckung, `{tile}` steht für die Kachel |
| `BFN_WFS_URL` | WFS des BfN | Schutzgebiete, nur für den Import |
| `BASEMAP_URL` | Stil von basemap.de | Stil der Grundkarte oder eine lokale Datei als `pmtiles://` |
| `BASEMAP_ATTRIBUTION` | Angabe für basemap.de | Quellenangabe einer anderen Grundkarte. `[Text](https://…)` wird zu einem Verweis, `{jahr}` zum laufenden Jahr |
| `BASEMAP_COVERAGE` | für basemap.de der Umriss Deutschlands, sonst keine Grenze | Gebiet der Grundkarte: `deutschland`, `welt`, vier Zahlen `West,Süd,Ost,Nord` in Grad oder der Pfad einer GeoJSON-Datei mit einem Polygon in WGS 84, höchstens 2 MB und 20 000 Punkte |
| `BASEMAP_WORLD_URL` | Stil von basemap.world | zweite Grundkarte für Ausschnitte außerhalb des Gebiets der ersten, als Stildatei oder als Vorlage für Rasterkacheln mit `{z}`, `{x}` und `{y}`. Sie wirkt nur mit `basemap_world` in `EXTERNAL_SERVICES` |
| `BASEMAP_WORLD_ATTRIBUTION` | Angabe für basemap.world | Quellenangabe einer anderen zweiten Grundkarte, dann Pflicht |
| `BASEMAP_WORLD_MAXZOOM` | `19` | höchste Zoomstufe der Rasterkacheln einer anderen zweiten Grundkarte, 0 bis 22 |
| `UPLOAD_MAX_BYTES` | `209715200` | größte Datei beim Upload in Byte |
| `UPLOAD_MAX_PIXELS` | `400000000` | größte Pixelzahl je Bild |
| `REQUEST_LIMIT_PER_MINUTE` | `600` | Anfragen je Minute und Adresse, 0 schaltet die Grenze ab |
| `SESSION_IDLE_MINUTES` | `60` | Leerlauf bis zur Abmeldung, 5 bis 1440 |
| `SESSION_MAX_HOURS` | `12` | Höchstdauer einer Anmeldung, 1 bis 168 |

### Variablen des Analyse-Workers

Die Worker in den Diensten `analyse` und `analyse-gpu` und auf einer GPU-Instanz lesen eigene Variablen. Compose setzt die nötigen selbst.

| Variable | Voreinstellung | Bedeutung |
|---|---|---|
| `FELDBLICK_URL` | keine | Adresse der Anwendung, im Compose `http://app:8000`, auf einer GPU-Instanz die öffentliche Adresse mit HTTPS |
| `WORKER_TOKEN` | keine | Worker-Token im Klartext, besser als Datei über `WORKER_TOKEN_FILE` |
| `WORKER_ID` | Name des Rechners | Name, unter dem der Worker auf der Seite Betrieb erscheint |
| `ANALYSE_QUEUES` | `CPU,GPU` | Warteschlangen, die der Worker bedient |
| `ANALYSE_GERAET` | `auto` | `auto`, `cpu` oder `cuda` |
| `ANALYSE_PRAEZISION` | `auto` | `fp32`, auf der GPU auch `fp16` oder `bf16`, `auto` wählt `fp32` |
| `ANALYSE_THREADS` | alle Kerne | Kerne für PyTorch auf der CPU |
| `ANALYSE_GPU_SPEICHER` | ganz | Anteil des GPU-Speichers zwischen 0,05 und 1 |
| `ANALYSE_MODELLE` | alle vorhandenen | Modelle, die der Worker lädt, durch Kommas getrennt |
| `ANALYSE_BEVORZUGT` | keine | Modelle, die der Worker für ihre Analyseart statt des Standards nutzt, durch Kommas getrennt. `bioclip-2.5-vith14` bestimmt Arten mit BioCLIP 2.5 statt BioCLIP 2, die Empfehlung je Einsatz steht in `docs/modellwahl.md` |
| `ANALYSE_LEERLAUF_MINUTEN` | keine | Minuten ohne Auftrag, nach denen der Worker Leerlauf meldet und endet, nur auf einer GPU-Instanz |
| `ANALYSE_ZWISCHENSPEICHER` | `~/.cache/feldblick` | Zwischenspeicher für Ableitungen |
| `MODELLE_VERZEICHNIS` | `/modelle` im Compose | Ort der Modellgewichte |
| `MODELLE_SPERRE` | `deploy/modelle.lock` im Abbild | Modellsperre mit Revision und Prüfsumme je Datei |
| `MODELLE_AUSWAHL` | keine | Modelle mit Zugang „auswahl“, die `laden` zusätzlich zur Grundausstattung lädt, durch Kommas getrennt |
| `MODELLE_QUELLE` | `https://huggingface.co` | Quelle der Gewichte, etwa ein eigener Spiegel mit derselben Pfadstruktur |
| `HF_TOKEN` | keine | Schlüssel für Modelle mit eingeschränktem Zugang |

Das Startskript `deploy/gpu/instanz-start.sh` einer GPU-Instanz liest dazu `FELDBLICK_GPU_KONFIG` (Datei mit den Variablen des Workers, voreingestellt `/etc/feldblick/gpu.env`), `FELDBLICK_ANALYSE_ABBILD` (Abbild des Workers mit Registry), `FELDBLICK_GEHEIM` (Verzeichnis mit dem Worker-Token), `MODELLE_VERZEICHNIS` (Ort der Gewichte auf der Instanz) und `FELDBLICK_HERUNTERFAHREN` (`ja` fährt die Instanz nach dem Ende des Workers herunter).

### Variablen nur für Entwicklung und Tests

`make dev` und die Tests setzen `ENTWICKLUNG_PORT`, `ENTWICKLUNG_PASSWORT`, `ENTWICKLUNG_NEU`, `ENTWICKLUNG_KANDIDATEN`, `ENTWICKLUNG_AUFZEICHNUNG`, `SIM_SZENARIO`, `SIM_KALTSTART_SEKUNDEN`, `SIM_LEERLAUF_SEKUNDEN`, `SIM_GPU_NACH_BEDARF` und `WEB_DIST`. Im Betrieb bleiben sie ungesetzt. `COMMIT_SHA` gilt nur, wenn `FELDBLICK_COMMIT` fehlt, `FELDBLICK_PASSWORT` dient nur dem Befehl `konto anlegen`.

### Fachliche Einstellungen

Name der Instanz, Hinweisband, Akzentfarbe, Logo, Raster der Abfragen, Vorwissen, Aufbewahrungsfristen, Lizenz der Fotos, Regeln der Beschreibung und die Schwellen der Begutachtung stehen nicht in `.env`, sondern in der Datenbank. Die Administration ändert sie auf der Seite Betrieb unter Einstellungen und Modelle. `INSTANCE_CONFIG_FILE` liefert nur die Startwerte einer neuen Instanz.

## Proxy und TLS

Die Anwendung ist nur an `127.0.0.1` gebunden. Ein Proxy auf demselben Rechner nimmt Anfragen über HTTPS an und leitet sie weiter. Beispiele liegen in `deploy/proxy`.

| Datei | Proxy | Zertifikat |
|---|---|---|
| `deploy/proxy/Caddyfile` | Caddy 2 | holt und erneuert Caddy selbst über ACME |
| `deploy/proxy/nginx.conf` | nginx, geprüft mit 1.22 aus Debian 12, 1.24 aus Ubuntu 24.04 und 1.27 | von außen, etwa mit certbot |

Beide Beispiele leiten HTTP auf HTTPS um, setzen HSTS, erlauben Uploads bis `UPLOAD_MAX_BYTES` (Voreinstellung 200 MiB) und 1 MiB für die übrigen Felder des Formulars, lassen lange Antwortzeiten für Exporte zu und setzen `X-Forwarded-For` selbst, ohne einen Wert des Browsers zu übernehmen. In beiden Dateien `feldblick.example.org` durch den eigenen Namen ersetzen und den Port anpassen, wenn `FELDBLICK_PORT` nicht 8000 ist. `APP_URL` muss genau die Adresse mit `https://` sein, unter der der Proxy erreichbar ist. Sonst weist die Anwendung schreibende Anfragen der Oberfläche als fremde Herkunft ab.

Der Proxy läuft auf dem Rechner selbst und nicht als Container im Netz von Compose, weil die Anwendung nur an `127.0.0.1` gebunden ist. Vorher muss der DNS-Eintrag des Namens auf den Rechner zeigen, und die Ports 80 und 443 müssen von außen erreichbar sein. Über beide holt der Proxy das Zertifikat.

**Caddy in fünf Schritten**, auf Debian oder Ubuntu.

1. Caddy aus den Paketquellen installieren. Der Dienst startet danach von selbst.

   ```bash
   sudo apt install caddy
   ```

2. Das Beispiel übernehmen.

   ```bash
   sudo cp deploy/proxy/Caddyfile /etc/caddy/Caddyfile
   ```

3. In `/etc/caddy/Caddyfile` `feldblick.example.org` durch den eigenen Namen ersetzen, bei geändertem `FELDBLICK_PORT` auch den Port in der Zeile `reverse_proxy`. Dann neu laden. Caddy holt das Zertifikat beim Laden.

   ```bash
   sudo systemctl reload caddy
   ```

4. In `.env` `APP_URL=https://<Name>` setzen und die Dienste neu starten, damit die Anwendung die Adresse übernimmt.

   ```bash
   docker compose --profile analyse --profile sprachmodell up -d
   ```

5. Von einem anderen Rechner aus prüfen. Die Antwort ist `{"status":"ok"}`.

   ```bash
   curl -fsS https://<Name>/health/ready
   ```

   Gelingt das nicht, nennt `sudo journalctl -u caddy --since "10 min ago"` den Grund, meist einen DNS-Eintrag, der noch nicht auf den Rechner zeigt, oder einen gesperrten Port.

Für nginx gilt derselbe Ablauf mit `deploy/proxy/nginx.conf` unter `/etc/nginx/conf.d/feldblick.conf`. Das Beispiel erwartet das Zertifikat unter `/etc/letsencrypt/live/<Name>/`. Dort legt es certbot ab, auf Debian und Ubuntu mit `sudo apt install certbot` und vor dem ersten Start von nginx `sudo certbot certonly --standalone -d <Name>`. Danach `sudo nginx -t` und `sudo systemctl reload nginx`.

HSTS legt den Namen in jedem Browser, der ihn einmal aufgerufen hat, für ein Jahr auf HTTPS fest. Den Namen deshalb erst eintragen, wenn er dauerhaft für Feldblick bestimmt ist. Ohne öffentlichen Namen, etwa nur im lokalen Netz, kann Caddy kein Zertifikat über ACME holen. Dann im Caddyfile innerhalb des Blocks die Zeile `tls internal` ergänzen und das Stammzertifikat von Caddy in den Browsern einrichten, oder ein Zertifikat der eigenen Zertifizierungsstelle mit `tls <Zertifikat> <Schlüssel>` angeben. Für einen Versuch nur auf diesem Rechner entfällt der Proxy ganz, mit `APP_URL=http://localhost:<Port>` gelingt die Anmeldung unter `localhost` auch ohne HTTPS.

Die Anwendung setzt selbst eine Content Security Policy, `X-Content-Type-Options`, `Referrer-Policy` und `Permissions-Policy`. Sitzungscookies sind `Secure`, `HttpOnly` und `SameSite=Strict`, deshalb funktioniert die Anmeldung im Browser nur über HTTPS oder unter `localhost`.

### Zugänge von Freigaben in Protokollen

Die Adresse einer öffentlichen Freigabe enthält ihren Zugang. Das Protokoll von `app` nennt für diese Adressen nur die Vorlagen `/oeffentlich/{zugang}` und `/api/v1/public/{token}`, auch für fehlgeschlagene Aufrufe. `deploy/proxy/nginx.conf` nimmt beide Pfade aus dem Zugriffsprotokoll von nginx. Caddy schreibt mit `deploy/proxy/Caddyfile` kein Zugriffsprotokoll. Wer eines einschaltet, nimmt die Pfade wie im Kommentar des Caddyfile aus. Das Fehlerprotokoll von nginx nennt die Anfragezeile, wenn die Anwendung nicht antwortet. Es gehört deshalb nur in die Hände des Betriebs.

Mit der Vorlage aus Version 0.1.1 oder neuer enthält das Zugriffsprotokoll von nginx keine Zugänge. Ob Protokolle aus der Zeit davor Zugänge gültiger Freigaben enthalten, zeigt `feldblick freigaben im-protokoll`. Der Befehl liest beliebigen Text von der Standardeingabe, sucht darin Pfade von Freigaben und nennt jede Freigabe dieser Instanz, deren Zugang vorkommt, mit Kennung, Stand, Tag der Anlage und Erhebung. Den Zugang selbst gibt er nicht aus.

```bash
sudo zcat -f /var/log/nginx/access.log* /var/log/nginx/error.log* | docker compose exec -T app feldblick freigaben im-protokoll
```

`zcat -f` liest auch die Dateien, die `logrotate` mit gzip verdichtet hat. Protokolle einer Protokollsammlung, eines anderen Proxys oder einer Sicherung lassen sich auf demselben Weg prüfen. Nennt der Befehl gültige Freigaben und konnten andere Personen oder Dienste diese Protokolle lesen, widerruft die Projektleitung die Freigaben in der Erhebung und legt neue an. Die neue Adresse geht an die bisherigen Empfänger. Danach die alten Protokolle löschen oder auf den Betrieb beschränken.

## GPU-Steuerung und Budget

Die Steuerung läuft im App-Worker. Sie prüft regelmäßig, ob Aufträge für die GPU warten, und startet dann die Instanz, sofern das Budget es zulässt. Die Seite Betrieb unter GPU zeigt den Zustand mit erwarteter Bereitschaft, den Countdown bis zum Stopp, die Sitzungen und die Kosten je Monat, Projekt und Auftrag.

- **Budget.** `GPU_BUDGET_EUR_MONTH` ist die Vorgabe. Die Administration kann sie auf der Seite überschreiben, der eigene Wert gilt sofort. Ab 80 Prozent erscheint eine Warnung, bei 100 Prozent startet keine GPU mehr und eine laufende Sitzung endet. Aufträge für die GPU warten dann, bis das Budget erhöht wird oder der Monat wechselt.
- **Kosten.** Alle Beträge sind Schätzungen aus Laufzeit und `GPU_PRICE_EUR_HOUR`. Jeder Auftrag trägt den Anteil seiner GPU-Zeit an den Kosten seiner Sitzung, bei laufender Sitzung vorläufig. Die Rechnung des Anbieters kann abweichen. Deshalb gehört beim Anbieter eine eigene Budgetwarnung dazu, `deploy/gcp/6-budget.sh` richtet sie in Google Cloud ein.
- **Von Hand.** Start und Stopp auf der Seite gehen denselben Weg wie die Steuerung und stehen im Protokoll.
- **Kosten vorab abschätzen.** `feldblick kosten --annahmen <Datei>` rechnet aus eingetragenen Preisen und Messwerten die Kosten im Monat nach Bedarf gegen Dauerbetrieb. Vorlage ist `deploy/kosten.beispiel.toml`.

## Modelle und ihr Wechsel

Welche Gewichte geladen werden, legt die Modellsperre `deploy/modelle.lock` fest, mit Quelle, Revision, Datei, SHA-256, Größe, Lizenz und Zugang je Datei. Der Dienst `modelle` lädt fehlende Dateien und prüft alle. Der Worker prüft beim Start erneut und lehnt abweichende Dateien ab. Jedes Ergebnis nennt Modell, Revision, Parameter, Startwert und Codeversion.

Ein Modell wechselt nur mit einem neuen Release, das eine geänderte Sperre mitbringt und die Bedingungen in `docs/wartung-und-releases.md` erfüllt. Nach dem Update lädt `modelle` die neuen Gewichte beim nächsten Start.

```bash
docker compose --profile analyse --profile sprachmodell up -d
```

Getrennt davon wechselt die Kalibrierung. Jedes Modell hat seine eigene aktive Fassung, BioCLIP 2 und BioCLIP 2.5 rechnen also mit ihrer eigenen Temperatur. Beim ersten Start spielt der Server die mitgelieferte Kalibrierung beider Modelle aus `config/kalibrierung/artbestimmung.json` ein (`docs/validierung/kalibrierung.md`). Die Seite Betrieb unter Modelle zeigt die Fassungen je Aufgabe und Modell. Eine neue Fassung entsteht aus einem Validierungslauf, siehe `docs/qualitaet.md`, eine frühere lässt sich mit Begründung wieder aktivieren. Laufende und abgeschlossene Ergebnisse behalten ihre Fassung. Nach jedem Wechsel nennt die Seite den passenden Nachtest als Befehl.

Ohne Netz zur Quelle der Gewichte lassen sie sich von einer anderen Installation übernehmen. Den Ordner mit den Gewichten kopieren und mit `deploy/modelle-ordner.yml` einbinden, wie in Schritt 3 der Variante ohne GPU.

## Externe Dienste und Offline-Betrieb

Feldblick fragt nur freigegebene Informationsdienste an. Jeder Dienst lässt sich abschalten, erscheint im Systemstatus und wird zwischengespeichert. Koordinaten verlassen die Instanz nur auf eine Rasterzelle verallgemeinert, Fotos nie.

| Dienst | Zweck | Gesendet |
|---|---|---|
| `gbif` | Vorwissen, Fundmeldungen, Namen | verallgemeinerte Rasterzelle, Taxonnamen |
| `globi` | Wechselwirkungen zwischen Arten | Taxonnamen |
| `eol` | Beschreibungen von Arten | Taxonnamen |
| `worldcover` | Landbedeckung | Name der 3-Grad-Kachel |
| `basemap` | Grundkarte im Browser | Kachelnummern, aus dem Browser der Person |
| `basemap_world` | zweite Grundkarte im Browser außerhalb des Gebiets der ersten | Kachelnummern, aus dem Browser der Person |
| `bfn` | Schutzgebiete, nur beim Import | Abfrage des ganzen Datensatzes |
| `webhooks` | Benachrichtigung eigener Systeme | Ereignis mit Kennungen, nur an `WEBHOOK_HOSTS` |

`EXTERNAL_SERVICES` legt beim Start fest, welche Dienste überhaupt erlaubt sind. Innerhalb dieser Auswahl schaltet die Administration jeden Dienst auf der Seite Betrieb unter Externe Dienste ab und an. Der Offline-Betrieb sperrt alle auf einmal und zeigt über jeder Seite ein Band. Abgeschaltete Dienste liefern nur Einträge aus dem Zwischenspeicher, auch abgelaufene. Fehlt ein Eintrag, nennt das Ergebnis „Dienst abgeschaltet“.

Die Grundkarte basemap.de deckt nur Deutschland ab. Liegt ein Kartenausschnitt nicht ganz in diesem Gebiet, steht in der Karte der Hinweis „Die Grundkarte basemap.de deckt nur Deutschland ab.“, und Gebiet, Fotos und Probeflächen erscheinen vor einer leeren Fläche. Für Erhebungen außerhalb Deutschlands gibt `basemap_world` in `EXTERNAL_SERVICES` die zweite Grundkarte frei. Voreingestellt ist basemap.world des BKG, ohne Schlüssel und vom selben Anbieter und Host wie basemap.de. Die Karte lädt sie nur für Ausschnitte, die nicht ganz im Gebiet der ersten Grundkarte liegen, und nennt am Kartenrand die Quellen mit Verweisen auf die Lizenzen (CC BY 4.0, außerhalb Deutschlands Daten von OpenStreetMap unter ODbL 1.0). Der Browser sendet dem Dienst dabei die Nummern der Kacheln des Ausschnitts und wie bei jedem Abruf seine IP-Adresse. Die Adresse der Instanz geht nicht mit, weil die Anwendung den Verweis auf die Herkunftsseite unterdrückt. Ohne die Freigabe sperrt auch die Richtlinie des Browsers jede Anfrage an eine andere zweite Grundkarte. Eine eigene Grundkarte mit anderem Gebiet beschreibt `BASEMAP_COVERAGE`, eine andere zweite Grundkarte `BASEMAP_WORLD_URL` mit `BASEMAP_WORLD_ATTRIBUTION`.

Für einen Betrieb ganz ohne Netz `OFFLINE_MODE=true` setzen, die Modelle wie im Abschnitt Modelle übernehmen und als Grundkarte eine lokale Datei über `BASEMAP_URL=pmtiles://…` angeben. Schutzgebiete importiert `docker compose exec app feldblick geodaten schutzgebiete` einmalig mit Netz, das Manifest mit Quelle und Abrufzeit liegt danach unter `DATA_DIR/geodaten/schutzgebiete/manifest.json`. Welche Daten welcher Dienst erhält, beschreibt `docs/datenschutz.md` ausführlich.

## Konten und API-Schlüssel

Das erste Konto der Administration entsteht auf der Befehlszeile, wie in Schritt 6 der Variante ohne GPU. Alle weiteren Konten legt die Administration auf der Seite Betrieb unter Konten an, mit Rolle Erfassung, Begutachtung, Projektleitung oder Administration und einem Startpasswort, das sie auf einem sicheren Weg weitergibt. Projekte und ihre Mitglieder verwaltet die Projektleitung.

API-Schlüssel legt jede Person für sich auf der Seite Entwickler an. Ein Schlüssel gilt für ausgewählte Projekte, trägt die Rechte `lesen` und `auftraege`, hat eine Laufzeit und eine Grenze je Minute und erbt die Rolle seines Kontos. Der Klartext erscheint genau einmal. Die Administration sieht alle Schlüssel nur mit Präfix und kann jeden widerrufen. Ein gesperrtes Konto und ein neues Passwort beenden alle Sitzungen dieses Kontos.

Einen Worker auf einem anderen Rechner verbindet das Worker-Token. Es steht als Datei im Volume `geheim` und gelangt auf dem sicheren Weg zum Rechner des Workers.

```bash
docker compose exec app cat /geheim/worker_token
```

## Sicherung und Wiederherstellung

Sicherung, Wiederherstellung, Update und Rückfall übernehmen vier Skripte unter `deploy/`. Sie arbeiten im Verzeichnis mit `compose.yml`, gleich von wo aus sie aufgerufen werden, und lesen dort `.env` wie jeder Befehl von Compose. Jedes Skript nennt mit `--hilfe` Aufruf und Ablauf und meldet jeden Schritt mit Uhrzeit. `deploy/probe.sh` spielt alle vier mit einer eigenen Instanz durch, siehe Abschnitt Probe von Sicherung und Rückfall.

### Sicherung

```bash
deploy/backup.sh
```

legt die Sicherung in einem neuen Verzeichnis `sicherungen/<Datum>_<Uhrzeit>` neben `compose.yml` an. Ein anderes Ziel steht als Argument dahinter, es darf noch nicht bestehen. Nur die eigene Kennung kann die Dateien lesen, denn sie enthalten die Konten mit ihren Passwort-Hashes und die Geheimnisse der Instanz.

| Datei | Inhalt |
|---|---|
| `datenbank.dump` | Abzug der Datenbank im eigenen Format von PostgreSQL, also Konten, Projekte, Fotos, Ergebnisse, Begutachtungen und Protokoll |
| `daten.tar` | Volume `daten` mit Originalen, Ergebnisdateien wie Strukturkarten, Validierung und Kandidatenlisten |
| `geheim.tar` | Volume `geheim` mit Datenbankpasswort, Sitzungsgeheimnis, Worker-Token und Schlüsseln |
| `einstellungen.env` | die Datei `.env` |
| `abbilder.txt` | je Container Dienst, Abbild und dessen Kennung |
| `modelle.lock` | Sperre der Modellgewichte mit Prüfsummen |
| `stand.env` | Version, Commit, Fassung des Schemas und Zeitpunkt |
| `SHA256SUMS` | Prüfsummen aller übrigen Dateien |

Während der Sicherung stehen Anwendung, App-Worker und Analyse-Worker still, damit Datenbank und Dateien denselben Stand haben. Die Datenbank läuft weiter. Danach laufen wieder genau die Dienste, die vorher liefen, auch wenn die Sicherung scheitert. Ein Auftrag, der während der Sicherung lief, beginnt danach neu. Jeder solche Neustart zählt als Versuch. Nach drei Versuchen endet der Auftrag als fehlgeschlagen und lässt sich in der Fotoansicht mit „Erneut versuchen“ neu anstoßen. Zum Schluss vermerkt das Skript die Sicherung mit `feldblick sicherung vermerken`. Die Überwachung meldet eine Sicherung, die älter als 26 Stunden ist.

Nicht in der Sicherung sind die Vorschaubilder und Kachelpyramiden unter `abgeleitet/`, Exportarchive, der Zwischenspeicher externer Dienste und die Modellgewichte. Vorschaubilder und Kachelpyramiden schreibt die Wiederherstellung mit `feldblick ableitungen erneuern` aus den Originalen neu, Byte für Byte gleich. Exporte lassen sich neu anstoßen, der Zwischenspeicher füllt sich von selbst, und `modelle` lädt die Gewichte nach `modelle.lock`. Eine Sicherung braucht deshalb etwa so viel Platz wie Datenbank und Originale zusammen, ein Foto mit Ableitungen auf der Instanz dagegen etwa das Dreifache seiner Größe.

Eine tägliche Sicherung richtet ein Eintrag in der crontab der Kennung ein, die Docker bedienen darf, etwa für eine Installation unter `/srv/feldblick`

```bash
15 3 * * * cd /srv/feldblick && mkdir -p sicherungen && deploy/backup.sh >> sicherungen/backup.log 2>&1
```

Alte Sicherungen löscht das Skript nicht. Wie viele auf dem Rechner bleiben, legt der Betrieb fest, etwa die letzten sieben.

### Wiederherstellung

```bash
deploy/restore.sh sicherungen/<Datum>_<Uhrzeit>
```

prüft zuerst alle Prüfsummen und bricht bei einer Abweichung ab, bevor es etwas ändert. Danach legt es fehlende Volumes und Container an, hält Anwendung, App-Worker und Analyse-Worker an und spielt das Volume `geheim` zurück. Erst dann startet die Datenbank, damit eine neue Datenbank sich mit dem Passwort der Sicherung einrichtet. Läuft schon eine Datenbank mit einem anderen Passwort, setzt das Skript das Passwort aus der Sicherung. Es ersetzt die Datenbank und das Volume `daten` vollständig durch die Sicherung, schreibt die abgeleiteten Dateien neu, startet alle Dienste, die vorher liefen, und führt `feldblick pruefen` aus. Alles, was die Instanz nach der Sicherung gespeichert hat, geht dabei verloren.

Der Quellstand sollte die Version der Sicherung haben, sie steht in `stand.env`. Weicht sie ab, nennt das Skript beide Versionen und fährt fort. Eine neuere Version migriert beim Start, eine ältere läuft auf dem Schema der neueren wie beim Rückfall.

**Auf einem neuen Rechner.** Den Quellstand derselben Version nach Schritt 1 der Variante ohne GPU bereitstellen, das Verzeichnis der Sicherung nach `sicherungen/` kopieren und `.env` aus der Sicherung übernehmen.

```bash
cp sicherungen/<Datum>_<Uhrzeit>/einstellungen.env .env
```

```bash
deploy/restore.sh sicherungen/<Datum>_<Uhrzeit>
```

Nennt `.env` einen `MODELLE_ORDNER` oder ein `CA_BUNDLE`, müssen die Pfade auf dem neuen Rechner bestehen. Sonst die Zeilen und die Ergänzungen in `COMPOSE_FILE` vorher entfernen. Das Skript baut fehlende Abbilder. Auf einem neuen Rechner startet es nur Datenbank, Anwendung und App-Worker, außer `COMPOSE_PROFILES` nennt weitere Profile. Analyse-Worker und Sprachmodell kommen danach mit Schritt 4 der Variante ohne GPU dazu, `modelle` lädt dabei die Gewichte.

### Kopie außer Haus mit restic

Eine Sicherung auf demselben Rechner hilft nicht, wenn der Rechner ausfällt. [restic](https://restic.net) (BSD-2-Clause) überträgt die Sicherungen verschlüsselt an einen anderen Ort, etwa einen Server mit SFTP oder einen S3-kompatiblen Speicher, und speichert gleiche Teile nur einmal. `daten.tar` ist deshalb nicht komprimiert, so erkennt restic die unveränderten Originale in der nächsten Sicherung wieder und überträgt nur Neues. Die folgenden Befehle sind ein Beispiel für restic 0.16 oder neuer. Sie sind beschrieben, aber nicht mit Feldblick erprobt.

1. Einmal ein Repository anlegen. Das Passwort steht in einer Datei, die nur die sichernde Kennung lesen kann, und zusätzlich an einem zweiten Ort außerhalb des Rechners. Ohne dieses Passwort lässt sich keine Kopie lesen.

   ```bash
   export RESTIC_REPOSITORY=sftp:sicherung@backup.example.org:/srv/restic/feldblick
   export RESTIC_PASSWORD_FILE=/root/.config/restic/feldblick-passwort
   restic init
   ```

2. Nach jeder Sicherung die neue Sicherung kopieren und alte Kopien ausdünnen, etwa in derselben Zeile der crontab nach `deploy/backup.sh`. Die Kopien haben verschiedene Pfade, `--group-by host,tags` fasst sie für die Aufbewahrungsregel zusammen.

   ```bash
   restic backup --tag feldblick "$(ls -d sicherungen/*/ | tail -n 1)"
   restic forget --tag feldblick --group-by host,tags --keep-daily 7 --keep-weekly 5 --keep-monthly 12 --prune
   ```

3. Monatlich prüfen, ob die Kopien vollständig und lesbar sind. Der Befehl liest jedes Mal einen anderen Teil der Daten.

   ```bash
   restic check --read-data-subset=10%
   ```

4. Zur Wiederherstellung die letzte Kopie zurückholen. restic legt sie unter ihrem ursprünglichen Pfad im Ziel ab. Danach wie oben mit `deploy/restore.sh` wiederherstellen.

   ```bash
   restic restore latest --tag feldblick --target /tmp/feldblick-kopie
   ```

Jede Kopie enthält mit `geheim.tar` und `einstellungen.env` die Geheimnisse der Instanz. restic verschlüsselt sie, bevor sie den Rechner verlassen. Wer `geheim.tar` getrennt aufbewahren will, nimmt es mit `--exclude geheim.tar` aus und legt es an einen eigenen Ort mit eingeschränktem Zugriff.

### Sicherung und Wiederherstellung von Hand

Die Skripte führen im Kern die folgenden Befehle aus. Sie stehen hier als Hintergrund, etwa für eine Fehlersuche. Alle laufen nacheinander in derselben Shell im Verzeichnis mit `compose.yml`. `docker compose start` startet am Ende der Sicherung nur, was `stop` angehalten hat. Ohne Profil `analyse` entfällt `analyse` in beiden Befehlen.

```bash
S=sicherungen/$(date +%F_%H%M%S) && (umask 077 && mkdir -p "$S")
docker compose stop app app-worker analyse
docker compose exec -T db pg_dump -U feldblick -d feldblick -Fc > "$S/datenbank.dump"
docker compose run --rm --no-deps -T --entrypoint tar app -C /daten --exclude=./abgeleitet --exclude=./exporte --exclude=./zwischenspeicher --exclude=./tmp -cf - . > "$S/daten.tar"
docker compose run --rm --no-deps -T --entrypoint tar geheimnisse -C /geheim -cf - . > "$S/geheim.tar"
docker compose start app app-worker analyse
docker compose exec -T app feldblick sicherung vermerken --ort "$S" --groesse "$(du -sb "$S" | cut -f1)"
```

Die Wiederherstellung von Hand erwartet die Sicherung im Verzeichnis, das `S` nennt. `dropdb` und `createdb` sorgen dafür, dass keine Tabelle einer späteren Version übrig bleibt.

```bash
docker compose up --no-start
docker compose stop app app-worker analyse
docker compose run --rm --no-deps -T --entrypoint sh geheimnisse -c 'find /geheim -mindepth 1 -delete && tar -C /geheim -xf -' < "$S/geheim.tar"
docker compose up -d --wait db
docker compose exec -T db dropdb -U feldblick --if-exists --force feldblick
docker compose exec -T db createdb -U feldblick feldblick
docker compose exec -T db pg_restore -U feldblick -d feldblick --no-owner --exit-on-error --single-transaction < "$S/datenbank.dump"
docker compose run --rm --no-deps -T --entrypoint sh app -c 'find /daten -mindepth 1 -delete && tar -C /daten -xf -' < "$S/daten.tar"
docker compose run --rm --no-deps -T app ableitungen erneuern
docker compose --profile analyse --profile sprachmodell up -d --wait
docker compose exec app feldblick pruefen
```

Auf einem neuen Volume richtet sich die Datenbank beim ersten Start ein und startet dabei einmal neu. Meldet `dropdb` „the database system is shutting down“, einige Sekunden warten und den Befehl wiederholen, `deploy/restore.sh` tut das selbst.

## Update und Rückfall

Releases folgen der Versionierung nach SemVer. Was ein Release ändert und ob es Handgriffe braucht, steht in `CHANGELOG.md`. Ein Update auf eine neue Version läuft mit zwei Befehlen.

```bash
git fetch --tags
```

```bash
deploy/update.sh v<neue Version>
```

1. Das Skript prüft, ob der Quellstand ohne lokale Änderungen ist, die Anwendung läuft und kein Auftrag läuft. Sonst bricht es ab, bevor es etwas ändert. Laufen Aufträge, warten, bis die Seite Betrieb keine laufenden Aufträge mehr zeigt. Wartende Aufträge bleiben in der Warteschlange und laufen nach dem Update weiter.
2. Es legt eine Sicherung `sicherungen/<Datum>_<Uhrzeit>-vor-<Version>` an.
3. Es schreibt den Rückfallstand nach `sicherungen/rueckfall.env`, also vorigen Commit, vorige Version, Sicherung und laufende Profile.
4. Es checkt den neuen Stand aus und setzt `FELDBLICK_VERSION` und `FELDBLICK_COMMIT` in `.env`. Die Version ist der Tag ohne das `v`. Für einen Zweig oder Commit steht sie als zweites Argument dahinter, etwa `deploy/update.sh main 0.3.0-rc1`.
5. Compose baut die Abbilder der neuen Version und startet alle Dienste, die vorher liefen. Die Anwendung migriert beim Start.
6. Bereit ist die Instanz, wenn alle Dienste innerhalb von `FELDBLICK_WARTEZEIT` Sekunden gesund sind, Voreinstellung 600, und `feldblick pruefen` keine Lücke meldet, die vor dem Update nicht bestand.
7. Scheitert Schritt 4, 5 oder 6, zeigt das Skript die letzten Zeilen des Protokolls von `app`, fällt von selbst auf den vorigen Stand zurück, spielt die Sicherung aus Schritt 2 zurück und endet mit Code 1.

Alle Abbilder tragen die Version im Namen, die der vorigen Version bleiben für den Rückfall erhalten. Deshalb lehnt das Skript einen neuen Commit unter der Version ab, die gerade läuft, und verlangt eine eigene Version, etwa `deploy/update.sh main 0.1.1-1`. Nach einem gelungenen Update gibt `docker builder prune -f` den Bau-Zwischenspeicher frei. Bauen auf dem Rechner noch andere Projekte, trifft das auch deren Zwischenspeicher.

Die Abbilder setzen die Leserechte ihrer Dateien selbst. Ein Quellstand, der unter `umask 077` ausgecheckt oder ausgepackt wurde, ergibt deshalb kein Abbild mehr, in dem die Anwendung ihren Code nicht lesen kann.

**Ohne git.** Wer aus Archiven installiert, sichert mit `deploy/backup.sh`, entpackt das Archiv der neuen Version in ein neues Verzeichnis, übernimmt `.env` und `sicherungen/` dorthin, setzt dort `FELDBLICK_VERSION` auf die neue Version und startet mit `docker compose --profile analyse --profile sprachmodell up -d --build --wait`. Wegen des festen Projektnamens nutzt das neue Verzeichnis dieselben Volumes. Der Rückfall ist derselbe Befehl ohne `--build` im alten Verzeichnis.

**Rückfall.** Migrationen folgen dem Muster erweitern und zusammenziehen. Ein Release fügt nur hinzu, was die vorige Version nicht stört, und entfernt Altes frühestens im folgenden Release. Die vorige Version läuft deshalb auf dem Schema der neuen weiter. Sie erkennt beim Start die unbekannte Revision, migriert nicht und meldet im Protokoll von `app`, dass sie auf dem Schema einer neueren Version läuft.

```bash
deploy/rollback.sh
```

liest `sicherungen/rueckfall.env`, checkt den vorigen Stand aus, setzt Version und Commit in `.env` zurück und startet die Dienste mit den Abbildern der vorigen Version, gebaut wird nur, was fehlt. Datenbank und Dateien bleiben, wie sie sind. Alles, was seit dem Update erfasst wurde, bleibt also erhalten. Nennt der Changelog ein Release als nicht rückfallfähig, spielt

```bash
deploy/rollback.sh --mit-sicherung
```

zusätzlich die Sicherung vor dem Update zurück. Was seit dem Update gespeichert wurde, geht dann verloren. Von Hand entspricht der Rückfall `git checkout` des vorigen Stands, `FELDBLICK_VERSION` in `.env` auf die vorige Version und `docker compose --profile analyse --profile sprachmodell up -d --wait`.

### Originale nach einem Update nachbereinigen

Ändert ein Release die Bereinigung der Fotos, nennt der Changelog diesen Befehl.

```bash
docker compose exec app feldblick originale bereinigen
```

Er schreibt jedes abgelegte Original von JPEG, PNG und WebP nach den Regeln der laufenden Version neu, wenn sich dabei etwas ändert. Ein geändertes Original erhält einen neuen Schlüssel für alle Fotos, die es nutzen, Vorschaubilder und Kacheln ziehen mit, und die alte Fassung wird gelöscht. Ein zweiter Lauf ändert nichts mehr. Ein Original, das die Prüfung der Bereinigung nicht besteht, bleibt unverändert und wird genannt, der Befehl endet dann mit Code 1. Am besten läuft der Befehl, während kein Auftrag läuft. Sicherungen aus der Zeit vor dem Lauf enthalten die alten Fassungen weiter.

### Probe von Sicherung und Rückfall

```bash
deploy/probe.sh
```

prüft Sicherung, Update, Rückfall und Wiederherstellung mit einer eigenen Instanz. Die Probe kopiert den Quellstand in ein leeres Verzeichnis mit eigenem git und legt drei Commits an. A ist der aktuelle Stand, B fügt eine Migration mit einer neuen Tabelle hinzu, C eine Migration, die scheitert. A läuft als Compose-Projekt `feldblick-probe` auf Port 8590. Diesen Namen übergibt die Probe jedem Compose-Befehl, auch den Skripten, die sie aufruft. Ein `COMPOSE_PROJECT_NAME` der laufenden Instanz in Shell oder `.env` lenkt sie deshalb nie auf die Instanz um. Testfotos kommen über die Schnittstelle, der Analyse-Simulator wertet sie aus, und eine Artbestimmung wird begutachtet. Danach folgen das Update auf B mit einer weiteren Begutachtung, der Rückfall auf A ohne Sicherung, das Update auf C, das scheitert und von selbst mit der Sicherung zurückfällt, und eine Wiederherstellung auf leeren Volumes. Vor und nach jedem Schritt vergleicht die Probe Zahl und Prüfsumme der Zeilen von Fotos, Ergebnissen, Aufträgen und Begutachtungen sowie SHA-256 jeder Datei im Volume `daten`, die abgeleiteten Dateien eingeschlossen. Die Abbilder von B und C entfernt sie direkt nach ihrem Schritt, zum Schluss Container, Volumes, Abbilder und Verzeichnis der Probe. Andere Projekte auf dem Rechner bleiben unberührt. Den Bau-Zwischenspeicher lässt sie stehen, `docker builder prune` gibt ihn frei.

Die Probe braucht `docker` mit Compose, `git`, `curl`, `jq` und `uv` nach `uv sync --all-packages` im Repository, für den Bau Netz und freien Platz. Unter 2 GB baut sie nicht, `PROBE_MIN_FREI_MB` ändert die Grenze. `PROBE_PORT` wählt einen anderen Port, `PROBE_ORDNER` ein Arbeitsverzeichnis, das leer sein oder noch nicht bestehen muss, `PROBE_BEHALTEN=1` lässt alles für eine Fehlersuche stehen, `CA_BUNDLE` gilt wie in Schritt 3 der Variante ohne GPU. Sie endet mit Code 0, wenn alle Vergleiche gleich ausgehen.

## Aufbewahrung

Der Löschjob im App-Worker läuft einmal am Tag und löscht nach den Fristen, die die Administration auf der Seite Betrieb unter Einstellungen festlegt.

| Daten | Standard |
|---|---|
| abgelaufene und seit der Frist unbenutzte Anmeldungen | 30 Tage |
| Anmeldeversuche und Worker ohne Herzschlag | 90 Tage |
| Einträge und Dateien des Zwischenspeichers externer Dienste | 180 Tage |
| Exportarchive | 30 Tage |
| Fotos mit allen Ergebnissen | unbegrenzt |
| Dateien der Ablage ohne Foto, etwa nach einem abgebrochenen Upload | 1 Tag |

Jeder Lauf steht mit den gelöschten Mengen im Protokoll. Das Protokoll selbst ist unveränderlich und wird nicht gelöscht. Sicherungen unterliegen den Fristen nicht, sie brauchen eine eigene Regel des Betriebs. Was eine Frist für personenbezogene Daten bedeutet, beschreibt `docs/datenschutz.md`.

## Überwachung

| Quelle | Inhalt | Abfrage |
|---|---|---|
| `/health/live` | Prozess läuft | `curl -fsS http://127.0.0.1:8000/health/live` |
| `/health/ready` | Datenbank erreichbar, Anfragen werden bedient | `curl -fsS http://127.0.0.1:8000/health/ready` |
| `feldblick pruefen` | Bausteine mit nächstem Schritt, Code 1 bei Lücken | `docker compose exec -T app feldblick pruefen` |
| Seite Betrieb, System | Version, Commit, Datenbank, freier Platz mit Warnung unter 10 Prozent, Worker, offene und gescheiterte Aufträge | Browser oder `GET /api/v1/operations/system` mit Sitzung |
| Seite Betrieb, GPU | Zustand, Budget mit Warnung ab 80 Prozent, Kosten | Browser |
| Protokolle der Container | `app` und `app-worker` schreiben eine JSON-Zeile je Ereignis mit Zeit, Stufe, Kennung der Anfrage oder des Auftrags, Geheimnisse geschwärzt, Koordinaten verallgemeinert. `analyse` schreibt eine Textzeile mit Zeit, Quelle und Ereignis, etwa `worker_bereit` oder `textmerkmale`. `app` schreibt je Anfrage eine Zeile `http_request` mit Methode, Vorlage des Pfads, Status und Dauer. Dieselbe Kennung steht in der Antwort im Kopf `X-Request-Id` | `docker compose logs --since 1h app app-worker analyse` |

Ein externer Prüfdienst fragt `/health/ready` über den Proxy ab und ruft `feldblick pruefen` regelmäßig auf, etwa stündlich über cron. Compose startet Dienste mit `restart: unless-stopped` nach einem Absturz selbst neu.

### Kennzahlen für Prometheus

`GET /metrics` liefert die Kennzahlen des Betriebs im Textformat von Prometheus: Aufträge je Warteschlange und Status, Wartezeit des ältesten Auftrags, Dauer erfolgreicher Aufträge der letzten 24 Stunden als Median und 90. Perzentil, Fehlschläge je Auftragsart und je Dienst, verbundene Worker, GPU-Sitzungen, geschätzte Kosten und Budget des Monats, belegter Anteil der Platte, Alter der letzten vermerkten Sicherung und bestehende Störungen je Regel. Abfragen darf nur ein API-Schlüssel eines Kontos der Administration mit dem Recht `lesen`. Prometheus schickt ihn als Bearer-Token.

```yaml
scrape_configs:
  - job_name: feldblick
    scheme: https
    metrics_path: /metrics
    authorization:
      type: Bearer
      credentials_file: /etc/prometheus/feldblick-schluessel
    static_configs:
      - targets: ["feldblick.example.org"]
```

### Benachrichtigung bei Störungen

Der App-Worker prüft jede Minute sechs Regeln und meldet jede Störung einmal, nach einem Tag erneut und einmal als behoben. Die Seite Betrieb zeigt unter System die bestehenden und die in den letzten sieben Tagen behobenen Störungen.

| Regel | Auslöser |
|---|---|
| `fehlschlaege` | mindestens 5 fehlgeschlagene Aufträge in 15 Minuten |
| `gpu_budget_80`, `gpu_budget_100` | geschätzte GPU-Kosten des Monats bei 80 und 100 Prozent des Budgets |
| `gpu_herzschlag` | GPU-Instanz länger als `GPU_HEARTBEAT_TIMEOUT_MINUTES` ohne Herzschlag des Workers |
| `platte` | Dateisystem mit dem Datenverzeichnis zu mehr als 85 Prozent belegt |
| `dienst` | die letzten drei Aufträge, die GBIF, GloBI, EoL, ESA WorldCover, das Sprachmodell oder Webhooks brauchen, sind fehlgeschlagen, oder Aufträge warten seit 15 Minuten auf der CPU ohne verbundenen Analyse-Worker |
| `sicherung` | letzte vermerkte Sicherung älter als 26 Stunden, bei einer neuen Instanz ab dem zweiten Tag |

Gemeldet wird per E-Mail, per Webhook oder beidem. Ohne die Variablen bleibt die Benachrichtigung aus, die Störungen stehen trotzdem auf der Seite Betrieb.

| Variable | Bedeutung |
|---|---|
| `ALERT_EMAILS` | Empfänger, durch Kommas getrennt |
| `SMTP_HOST`, `SMTP_PORT` | Mailserver, Voreinstellung Port 587 |
| `SMTP_SECURITY` | `starttls` (Voreinstellung), `tls` für Port 465 oder `keine` für einen Server im eigenen Netz |
| `SMTP_USER`, `SMTP_PASSWORD_FILE` | Anmeldung am Mailserver, das Passwort als Datei im Volume `geheim` wie unter „Schlüssel als Datei“ |
| `SMTP_FROM` | Absender |
| `ALERT_WEBHOOK_URL` | Ziel für eine JSON-Nachricht mit Regel, Schwere und Text, signiert im Kopf `Feldblick-Signature` wie die Webhooks der Schnittstelle |

Eine Sicherung zählt für die Regel `sicherung`, wenn sie im Protokoll vermerkt ist. `deploy/backup.sh` vermerkt jede Sicherung selbst, eine Sicherung von Hand vermerkt `feldblick sicherung vermerken` wie im Abschnitt Sicherung von Hand.

## Fehlersuche

| Anzeichen | Ursache | Abhilfe |
|---|---|---|
| `app` startet nicht, im Protokoll steht eine Variable mit erlaubtem Bereich | ungültiger Wert in `.env` | Wert nach dem Abschnitt Konfiguration korrigieren, `up -d` erneut ausführen |
| `app` startet nicht, Meldung zum Sprachmodell-Endpunkt „extern“ | `LLM_BASE_URL` zeigt aus dem eigenen Netz | internen Endpunkt eintragen oder bewusst `ALLOW_EXTERNAL_LLM=true` setzen |
| Bau bricht mit `invalid peer certificate: UnknownIssuer`, `Error when performing the request` von corepack oder einem anderen Fehler des Zertifikats ab | Proxy mit eigener Zertifizierungsstelle im Netz | `CA_BUNDLE` und `deploy/ca-bundle.yml` wie in Schritt 3 der Variante ohne GPU ergänzen |
| Bau meldet `429 Too Many Requests` von `registry-1.docker.io` | Grenze für Abrufe von Docker Hub | einige Minuten warten oder vorher `docker login` ausführen |
| Bau meldet `no space left on device` | Abbilder und Bau-Zwischenspeicher füllen die Platte | `docker system df` ansehen, `docker builder prune` ausführen, Platz nach dem Abschnitt Voraussetzungen schaffen |
| `docker compose up` meldet, dass der Port belegt ist | ein anderer Dienst nutzt `FELDBLICK_PORT` | `FELDBLICK_PORT` und `APP_URL` ändern |
| `modelle` endet mit `CERTIFICATE_VERIFY_FAILED`, unter Externe Dienste ist alles „nicht erreichbar“ | Proxy mit eigener Zertifizierungsstelle, die Container kennen sie nicht | `CA_BUNDLE` und `deploy/ca-bundle.yml` wie in Schritt 3 der Variante ohne GPU ergänzen, dann `docker compose --profile analyse --profile sprachmodell up -d` |
| `sprachmodell` startet immer wieder neu, Protokoll meldet `Permission denied` | Modellordner für den Nutzer 65534 nicht lesbar | `sudo chmod -R a+rX <Ordner>` wie in Schritt 3 |
| `modelle` endet mit Fehler, Prüfsumme weicht ab | Download abgebrochen oder Datei verändert | `docker compose --profile analyse up modelle` lädt die Datei erneut |
| `modelle` meldet fehlenden Zugang zu DINOv3 | kein oder ungültiges `HF_TOKEN`, Bedingungen nicht akzeptiert | ohne Schlüssel läuft die Strukturanalyse mit DINOv2, sonst Schlüssel prüfen |
| Fotos bleiben auf „Analyse wartet“ oder „Wartet auf die GPU“ | kein Worker bedient die Warteschlange GPU, oder die GPU nach Bedarf startet nicht | Die Fotoansicht nennt den Grund. Ohne Anbieter steht im Kopf dann „Analyse ohne Worker“. `feldblick pruefen` aufrufen. Ohne GPU `ANALYSE_QUEUES=CPU,GPU` setzen, mit GPU nach Bedarf Budget und Zustand auf der Seite GPU prüfen. Bedient ein Worker die Warteschlange, zeigt die Fotoansicht nur die Position in der Warteschlange |
| Analyse fehlgeschlagen mit „Der Worker hat sich nicht rechtzeitig gemeldet“ | Analyse-Worker während des Auftrags neu gestartet, etwa durch ein Update | in der Fotoansicht „Erneut versuchen“ wählen |
| GPU startet nicht, Seite zeigt Budget erreicht | Monatsbudget verbraucht | Budget auf der Seite GPU erhöhen oder Monatswechsel abwarten |
| GPU startet, Worker meldet sich nicht | Worker-Token falsch, Adresse nicht erreichbar, Abbild fehlt | auf der GPU-Instanz das Protokoll von `feldblick-instanz-start` prüfen, Token und `FELDBLICK_URL` abgleichen |
| Analyse dauert auf der CPU sehr lange | Artbestimmung und Strukturanalyse auf der CPU, wenige Kerne | `ANALYSE_THREADS` erhöhen, weniger gleichzeitige Uploads oder eine GPU nutzen |
| Beschreibung bricht mit Zeitüberschreitung ab | Sprachmodell auf der CPU zu langsam | `LLM_TIMEOUT_SECONDS` erhöhen, `LLM_THREADS` erhöhen |
| `feldblick pruefen` meldet „Sprachmodell nicht erreichbar“ | Profil `sprachmodell` nicht gestartet oder Modell noch nicht geladen, das dauert nach dem Start etwa eine Minute | eine Minute warten, sonst mit `--profile sprachmodell` starten und `docker compose logs sprachmodell` prüfen |
| Anmeldung im Browser schlägt ohne Meldung fehl, schreibende Aktionen werden abgewiesen | `APP_URL` stimmt nicht mit der Adresse im Browser überein, oder Aufruf über HTTP statt HTTPS | `APP_URL` exakt auf die Adresse des Proxys mit `https://` setzen |
| Upload bricht bei großen Dateien ab | Grenze des Proxys oder `UPLOAD_MAX_BYTES` | `UPLOAD_MAX_BYTES` anheben und die Grenze im Proxy auf mindestens denselben Wert plus 1 MiB setzen |
| Karte zeigt „Grundkarte abgeschaltet“ | Dienst `basemap` abgeschaltet oder Offline-Betrieb | Dienst einschalten oder lokale Grundkarte über `BASEMAP_URL` |
| Karte zeigt „Die Grundkarte basemap.de deckt nur Deutschland ab.“ und eine leere Fläche | Der Ausschnitt liegt nicht ganz im Gebiet der Grundkarte, und die zweite Grundkarte ist nicht freigegeben | `basemap_world` in `EXTERNAL_SERVICES` aufnehmen und die Anwendung neu starten, oder eine Grundkarte für das Gebiet über `BASEMAP_URL` mit `BASEMAP_COVERAGE` einstellen |
| Karte zeigt „Grundkarte nicht erreichbar“ | Der Browser erreicht die Adresse aus `BASEMAP_URL` nicht, etwa weil ein Proxy sie sperrt oder der Browser dessen Zertifizierungsstelle nicht kennt | Adresse im Browser aufrufen, Freigabe im Proxy oder lokale Grundkarte über `BASEMAP_URL` |
| Lebensraumkontext zeigt „Dienst abgeschaltet“ | Offline-Betrieb ohne Eintrag im Zwischenspeicher | Dienst einschalten und auf der Fotoseite „Neu erheben“ wählen |
| Seite Betrieb warnt vor wenig Platz | Fotos, Exporte oder Zwischenspeicher füllen die Platte | Fristen der Aufbewahrung prüfen, `docker system df` ansehen, Platte erweitern |
| `pg_restore` meldet „the database system is shutting down“ | Datenbank richtet sich auf dem neuen Volume noch ein | einige Sekunden warten und wiederholen |
| Wiederherstellung meldet falsches Passwort der Datenbank | Volume `geheim` nach dem ersten Start der Datenbank zurückgespielt | Volumes `db` und `geheim` entfernen und die Wiederherstellung in der beschriebenen Reihenfolge wiederholen |

## Bekannte Grenzen

- Eine Instanz läuft auf einem Rechner. Hochverfügbarkeit und Verteilung der Anwendung auf mehrere Rechner sind nicht vorgesehen, Analyse-Worker lassen sich aber auf weiteren Rechnern verbinden.
- Ohne GPU dauert eine Artbestimmung je Foto Sekunden bis Minuten, der erste Auftrag nach einem Start deutlich länger. Die Strukturanalyse läuft in einer gekennzeichneten Vorschauqualität. Gemessene Zeiten stehen nur in den abgelegten Messberichten unter `docs/validierung`.
- Die Skripte für Google Cloud und Scaleway sind nur im Trockenlauf geprüft. Kosten der GPU sind Schätzungen aus Laufzeit und eingetragenem Preis.
- Sicherungen laufen nicht von selbst. Der Betrieb plant sie mit den Befehlen aus diesem Handbuch.
- Die Kandidatenliste umfasst häufige Gefäßpflanzen Deutschlands. Arten außerhalb der Liste schlägt die Artbestimmung nicht vor.
- Fachliche Grenzen der Ergebnisse beschreibt `docs/grenzen.md`.

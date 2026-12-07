# Google Cloud mit GPU nach Bedarf

Diese Anleitung richtet Feldblick in Google Cloud ein. Eine kleine Web-Instanz läuft dauernd mit Anwendung, Datenbank, App-Worker, Analyse auf der CPU, Sprachmodell und Caddy. Eine GPU-Instanz mit einer NVIDIA L4 startet nur, wenn Aufträge für die GPU warten, und fährt nach dem Leerlauf wieder herunter. Die Anwendung startet und stoppt sie über die Compute-Schnittstelle und hält ein Budget ein.

Die Skripte sind mit shellcheck und im Trockenlauf geprüft. Gegen ein echtes Projekt in Google Cloud sind sie nicht geprüft.

## Voraussetzungen

- Ein Projekt in Google Cloud mit Abrechnungskonto und der Rolle Inhaber oder gleichwertigen Rechten für die Einrichtung.
- Google Cloud CLI (`gcloud`) mit `gcloud auth login`, Docker und ein Klon des öffentlichen Repositorys (`git clone https://github.com/elchahxd/gartway-feldblick`). Schritt 3 baut die Abbilder aus diesem Klon, die Instanzen brauchen keinen Zugang zu GitHub.
- Ein DNS-Name für die Anwendung, im Beispiel `feldblick.example.org`.
- Kontingent für mindestens eine NVIDIA L4 in der Region. Schritt 5 prüft es vor dem Anlegen.

## Ablauf

```bash
cp deploy/gcp/einstellungen.beispiel.env deploy/gcp/einstellungen.env
```

In `einstellungen.env` stehen Projekt, Abrechnungskonto, Region, Name, Maschinentypen, Leerlauf (Standard 10 Minuten), Budget (Standard 30 Euro im Monat), das Modell der Artbestimmung auf der GPU (Standard BioCLIP 2.5) und der Stundenpreis der GPU-Instanz laut Preisliste. Ohne Preis verweigert Schritt 4 die Einrichtung, weil die Anwendung sonst keine Kosten zählt.

Jedes Skript läuft ohne Schalter als Trockenlauf. Es gibt die Befehle aus und führt nichts aus. Erst `--ausfuehren` führt sie aus.

```bash
deploy/gcp/alle.sh
```

zeigt die ganze Befehlsfolge.

```bash
deploy/gcp/alle.sh --ausfuehren
```

richtet alles ein und hält vor Schritt 5 an, bis der Stapel auf der Web-Instanz läuft.

| Schritt | Skript | Ergebnis |
|---|---|---|
| 1 | `1-projekt.sh` | Schnittstellen, eigenes Netz ohne offene Standardregeln, Firewall für 80 und 443 an der Web-Instanz, SSH nur über Identity-Aware Proxy, Artifact Registry |
| 2 | `2-dienstkonten.sh` | Rolle `feldblickGpuSteuerung` nur mit `compute.instances.get`, `start` und `stop`, Dienstkonten `feldblick-app` und `feldblick-gpu` mit Leserecht auf die Abbilder |
| 3 | `3-abbilder.sh` | Abbilder `feldblick-app`, `feldblick-db` und `feldblick-analyse` für CPU und GPU mit der Version im Tag und Commit als Label in der Artifact Registry. Die GPU-Instanz holt das Abbild mit dem Tag `gpu` |
| 4 | `4-web-instanz.sh` | feste Adresse, Web-Instanz mit Debian 13, Docker, Compose und Caddy mit automatischem TLS, Stapel nach `compose.yml` und `compose.gcp.yml` |
| 5 | `5-gpu-instanz.sh` | Prüfung des Kontingents, Worker-Token und gegebenenfalls `HF_TOKEN` im Secret Manager, Datenträger für Modelle, GPU-Instanz, Recht der Anwendung nur auf diese Instanz |
| 6 | `6-budget.sh` | Budgetwarnung der Abrechnung bei 50, 90 und 100 Prozent |

Nach Schritt 4 zeigt der DNS-Eintrag von `DOMAIN` auf die ausgegebene Adresse. Caddy holt das Zertifikat, sobald der Name auflöst. Das erste Konto der Administration legt der letzte Befehl von Schritt 4 an, das Passwort fragt er ab.

## Was wo liegt

| Ort | Inhalt |
|---|---|
| Web-Instanz `/opt/feldblick` | `compose.yml`, `compose.gcp.yml`, `.env` mit Adresse, Registry, Projekt, Zone, Name der GPU-Instanz, Leerlauf, Budget und Preis |
| Volume `geheim` der Web-Instanz | Datenbankpasswort, Sitzungsgeheimnis, Worker-Token, wie in `docs/installation.md` |
| Secret Manager | `feldblick-worker-token` und `feldblick-hf-token`, lesbar nur für `feldblick-gpu` |
| Datenträger `feldblick-modelle` | Modellgewichte der GPU-Instanz, bleibt beim Stopp erhalten |

Die Anwendung meldet sich ohne Schlüsseldatei über den Metadatendienst der Web-Instanz mit `feldblick-app` an. Dieses Konto darf genau die GPU-Instanz abfragen, starten und stoppen und Abbilder lesen. Die GPU-Instanz hat keine eingehenden Regeln außer SSH über Identity-Aware Proxy. Ihr Worker verbindet sich von innen mit der Web-Instanz über HTTPS.

## GPU nach Bedarf

Warten Aufträge für die GPU, startet die Anwendung die Instanz und zeigt „GPU startet“ mit der erwarteten Bereitschaft. `gpu-start.sh` hängt den Datenträger der Modelle ein, holt Abbild und Token, lädt fehlende Modelle mit Prüfsumme und startet über `deploy/gpu/instanz-start.sh` den Worker. Nach `LEERLAUF_MINUTEN` ohne Auftrag endet der Worker, und die Instanz fährt herunter. Unabhängig davon stoppt die Anwendung die Instanz nach `GPU_IDLE_MINUTES` ohne Auftrag, nach `GPU_HEARTBEAT_TIMEOUT_MINUTES` ohne Herzschlag und nach `GPU_MAX_SESSION_MINUTES`.

Die erste Sicherung gegen Kosten ist das Budget der Anwendung (`GPU_BUDGET_EUR_MONTH`). Ist es erreicht, startet sie die GPU nicht mehr und zeigt das in der Ansicht Betrieb. Die Budgetwarnung aus Schritt 6 zählt die tatsächlich abgerechneten Kosten des Projekts und schreibt an die Abrechnungsverantwortlichen. Sie hält nichts an.

## Kosten

`feldblick kosten --annahmen kosten.toml` rechnet aus eingetragenen Preisen und Messwerten die Kosten im Monat für 100, 1.000 und 10.000 Fotos, nach Bedarf gegen Dauerbetrieb. Vorlage ist `deploy/kosten.beispiel.toml`. Das Werkzeug enthält keine Preise. Rechenzeit je Foto und Kaltstart stammen aus `docs/validierung/messung-gpu.md`, sobald das Messpaket auf der GPU gelaufen ist.

## Abbauen

```bash
gcloud compute instances delete feldblick-gpu feldblick-web --zone=europe-west3-a
```

löscht beide Instanzen. Datenträger der Modelle, Adresse, Geheimnisse, Abbilder und Budget bleiben und werden einzeln gelöscht. Vorher gehört die Datenbank gesichert, wie in `docs/installation.md` beschrieben.

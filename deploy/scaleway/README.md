# Scaleway mit GPU nach Bedarf

Dieselbe Arbeitsweise wie in `deploy/gcp`, mit einer Instanz mit NVIDIA L4 bei Scaleway. Die Web-Instanz läuft dauernd, bei Scaleway oder an einem anderen Ort. Die GPU-Instanz startet nur bei Bedarf. Die Anwendung schaltet sie mit `GPU_PROVIDER=scaleway` über die Schnittstelle der Instanzen ein und aus.

Diese Anleitung ist nicht gegen ein Konto bei Scaleway geprüft.

## Voraussetzungen

- Konto bei Scaleway mit der Befehlszeile `scw`, eingerichtet mit `scw init`.
- Ein eigenes Projekt nur für die GPU-Instanz, im Beispiel `feldblick-gpu`. Die Rechte von Scaleway lassen sich auf Projekte begrenzen, nicht auf einzelne Server. Ein eigenes Projekt hält den Schlüssel der Anwendung von allen anderen Servern fern.
- Die Web-Instanz nach `docs/installation.md` mit erreichbarem Namen über HTTPS, Abbild `feldblick-analyse:gpu` in einer Registry, die die GPU-Instanz erreicht, etwa der Container Registry von Scaleway.

## Schlüssel der Anwendung

Eine IAM-Anwendung `feldblick-app` bekommt eine Richtlinie mit dem Rechtesatz `InstancesFullAccess` nur für das Projekt `feldblick-gpu`. Ihr API-Schlüssel ist der einzige Zugang der Anwendung zu Scaleway.

```bash
scw iam application create name=feldblick-app
```

```bash
scw iam policy create name=feldblick-gpu-steuerung application-id=<ID der Anwendung> rules.0.permission-set-names.0=InstancesFullAccess rules.0.project-ids.0=<ID des Projekts feldblick-gpu>
```

```bash
scw iam api-key create application-id=<ID der Anwendung> default-project-id=<ID des Projekts feldblick-gpu>
```

Der geheime Schlüssel kommt als Datei in das Volume `geheim` der Web-Instanz und wird über `SCALEWAY_SECRET_KEY_FILE=/geheim/scaleway_secret_key` gelesen. In der Umgebung des Containers steht er so nicht.

## GPU-Instanz

Der Typ `L4-1-24G` steht nicht in jeder Zone bereit. Die verfügbaren Typen zeigt `scw instance server-type list zone=fr-par-2`. Das Abbild „Ubuntu Jammy GPU OS“ von Scaleway bringt NVIDIA-Treiber, Docker und das Container Toolkit mit.

```bash
scw instance server create type=L4-1-24G zone=fr-par-2 image=<Label des GPU OS aus scw marketplace image list> name=feldblick-gpu project-id=<ID des Projekts feldblick-gpu> root-volume=sbs:100GB ip=dynamic
```

Auf der Instanz, einmal nach dem Anlegen:

1. `deploy/gpu/instanz-start.sh` nach `/usr/local/bin/feldblick-instanz-start` kopieren und als systemd-Dienst beim Hochfahren starten lassen, mit `FELDBLICK_GEHEIM=/etc/feldblick/geheim`, `MODELLE_VERZEICHNIS=/var/lib/feldblick/modelle` und `FELDBLICK_ANALYSE_ABBILD` auf das Abbild in der Registry.
2. Das Worker-Token der Web-Instanz (`docker compose exec app cat /geheim/worker_token`) nach `/etc/feldblick/geheim/worker_token` kopieren, Rechte 0640 und Gruppe 10001.
3. `/etc/feldblick/gpu.env` mit `FELDBLICK_URL=https://feldblick.example.org`, `WORKER_TOKEN_FILE=/geheim/worker_token`, `ANALYSE_LEERLAUF_MINUTEN=10` und `MODELLE_VERZEICHNIS=/modelle` anlegen.
4. Modelle einmal laden, sie bleiben auf dem Datenträger.

```bash
docker run --rm --read-only --tmpfs /tmp --env HOME=/tmp --env MODELLE_VERZEICHNIS=/modelle --volume /var/lib/feldblick/modelle:/modelle <Registry>/feldblick-analyse:gpu laden
```

Die Instanz bekommt keine eingehenden Regeln außer SSH. Ihr Worker verbindet sich von innen mit der Web-Instanz.

## Einstellungen der Anwendung

| Variable | Wert |
|---|---|
| `GPU_PROVIDER` | `scaleway` |
| `SCALEWAY_ZONE` | Zone der Instanz, etwa `fr-par-2` |
| `SCALEWAY_SERVER_ID` | ID aus `scw instance server list` |
| `SCALEWAY_SECRET_KEY_FILE` | `/geheim/scaleway_secret_key` |
| `GPU_PRICE_EUR_HOUR` | Stundenpreis laut Preisliste von Scaleway |
| `GPU_BUDGET_EUR_MONTH`, `GPU_IDLE_MINUTES` | wie in `deploy/gcp` |

Die Anwendung schaltet die Instanz mit `poweron` ein und mit `poweroff` aus. Ausgeschaltet gibt Scaleway die GPU frei, berechnet werden dann nur Datenträger und Adresse. Eine Budgetwarnung bietet die Abrechnung von Scaleway unter Abrechnung, Budget und Warnungen. Sie ist wie in Google Cloud die zweite Sicherung neben dem Budget der Anwendung.

#!/usr/bin/env bash
# Startskript der GPU-Instanz für GPU_PROVIDER=gce oder scaleway.
#
# Die Instanz führt das Skript beim Hochfahren aus, etwa als systemd-Dienst oder als
# Startskript in den Metadaten der Instanz. Es startet den Analyse-Worker im Container.
# Der Worker holt Aufträge, bis die Warteschlange leer ist, meldet nach
# ANALYSE_LEERLAUF_MINUTEN Leerlauf bei der Anwendung und endet. Danach fährt das
# Skript die Instanz herunter. Endet der Worker mit einem Fehler, fährt die Instanz
# ebenfalls herunter, die Steuerung startet sie bei Bedarf neu.
#
# Einstellungen in /etc/feldblick/gpu.env (Pfad über FELDBLICK_GPU_KONFIG):
#   FELDBLICK_URL, WORKER_TOKEN, ANALYSE_LEERLAUF_MINUTEN und weitere Variablen des Workers.
# Nennt FELDBLICK_GEHEIM ein Verzeichnis, wird es schreibgeschützt unter /geheim eingebunden.
# Das Token steht dann als Datei darin, und gpu.env nennt WORKER_TOKEN_FILE=/geheim/worker_token.
set -euo pipefail

konfig="${FELDBLICK_GPU_KONFIG:-/etc/feldblick/gpu.env}"
abbild="${FELDBLICK_ANALYSE_ABBILD:-feldblick-analyse:gpu}"
modelle="${MODELLE_VERZEICHNIS:-/var/lib/feldblick/modelle}"
herunterfahren="${FELDBLICK_HERUNTERFAHREN:-ja}"
geheim="${FELDBLICK_GEHEIM:-}"

if [[ ! -r "$konfig" ]]; then
    echo "Konfiguration $konfig fehlt oder ist nicht lesbar." >&2
    exit 2
fi

geheim_volume=()
if [[ -n "$geheim" ]]; then
    geheim_volume=(--volume "$geheim:/geheim:ro")
fi

status=0
docker run --rm --gpus all \
    --read-only --tmpfs /tmp --env HOME=/tmp \
    --env-file "$konfig" \
    --env ANALYSE_QUEUES=GPU \
    --volume "$modelle:/modelle:ro" "${geheim_volume[@]}" \
    --volume feldblick-zwischenspeicher:/zwischenspeicher \
    "$abbild" worker || status=$?

echo "Analyse-Worker beendet mit Status $status."
if [[ "$herunterfahren" == "ja" ]]; then
    shutdown -h now
fi
exit "$status"

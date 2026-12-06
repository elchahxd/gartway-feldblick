#!/usr/bin/env bash
# Startskript der GPU-Instanz in Google Cloud. 5-gpu-instanz.sh legt es als startup-script in
# die Metadaten, die Instanz führt es bei jedem Hochfahren als root aus.
#
# Es hängt den Datenträger der Modelle ein, richtet bei Bedarf das NVIDIA Container Toolkit
# ein, holt das GPU-Abbild und das Worker-Token, lädt fehlende Modelle nach der Sperre mit
# Prüfsumme und übergibt an deploy/gpu/instanz-start.sh. Dieses startet den Worker und fährt
# die Instanz nach dem Leerlauf herunter.
set -euo pipefail

meta() {
    curl -fsS -H "Metadata-Flavor: Google" \
        "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1"
}

modelle=/var/lib/feldblick/modelle
geheim=/etc/feldblick/geheim
geraet=/dev/disk/by-id/google-modelle

# Datenträger der Modelle, beim ersten Start formatiert. Er bleibt beim Stopp erhalten.
if ! blkid "$geraet" >/dev/null 2>&1; then
    mkfs.ext4 -q -L modelle "$geraet"
fi
mkdir -p "$modelle"
mountpoint -q "$modelle" || mount -o discard,defaults "$geraet" "$modelle"
chown 10001:10001 "$modelle"

# Das Abbild für Deep Learning bringt Treiber und Docker mit, das Toolkit nicht immer.
if ! command -v nvidia-ctk >/dev/null 2>&1; then
    apt-get update
    apt-get install -y nvidia-container-toolkit
    nvidia-ctk runtime configure --runtime=docker
    systemctl restart docker
fi

registry="$(meta feldblick-registry)"
gcloud auth configure-docker "${registry%%/*}" --quiet
docker pull "$registry/feldblick-analyse:gpu"

# Geheimnisse als Dateien, lesbar für root und die Gruppe des Workers. In der Umgebung des
# Containers und in docker inspect stehen sie so nicht.
install -d -m 0750 -g 10001 "$geheim"
(
    umask 027
    gcloud secrets versions access latest --secret=feldblick-worker-token > "$geheim/worker_token"
    if gcloud secrets versions access latest --secret=feldblick-hf-token \
        > "$geheim/hf_token" 2>/dev/null; then
        :
    else
        rm -f "$geheim/hf_token"
    fi
)
chgrp 10001 "$geheim"/*

install -d -m 0750 /etc/feldblick
cat > /etc/feldblick/gpu.env <<EOF
FELDBLICK_URL=$(meta feldblick-url)
WORKER_TOKEN_FILE=/geheim/worker_token
WORKER_ID=$(hostname)
ANALYSE_LEERLAUF_MINUTEN=$(meta feldblick-leerlauf)
ANALYSE_BEVORZUGT=$(meta feldblick-bevorzugt)
MODELLE_VERZEICHNIS=/modelle
EOF

# Fehlende Modelle laden. Modelle mit Schlüssel lädt der Lader nur, wenn hf_token existiert.
hf_datei=()
if [[ -f "$geheim/hf_token" ]]; then
    hf_datei=(--env HF_TOKEN_FILE=/geheim/hf_token)
fi
docker run --rm --read-only --tmpfs /tmp --env HOME=/tmp \
    --env MODELLE_VERZEICHNIS=/modelle --env MODELLE_AUSWAHL="$(meta feldblick-bevorzugt)" \
    "${hf_datei[@]}" \
    --volume "$modelle:/modelle" --volume "$geheim:/geheim:ro" \
    "$registry/feldblick-analyse:gpu" laden

meta feldblick-instanz-start > /usr/local/bin/feldblick-instanz-start
chmod 0755 /usr/local/bin/feldblick-instanz-start
FELDBLICK_ANALYSE_ABBILD="$registry/feldblick-analyse:gpu" MODELLE_VERZEICHNIS="$modelle" \
    FELDBLICK_GEHEIM="$geheim" exec /usr/local/bin/feldblick-instanz-start

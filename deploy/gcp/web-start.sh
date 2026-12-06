#!/usr/bin/env bash
# Startskript der Web-Instanz in Google Cloud. 4-web-instanz.sh legt es als startup-script in
# die Metadaten, die Instanz führt es bei jedem Hochfahren als root aus.
#
# Beim ersten Start installiert es Docker, Compose und Caddy aus den Paketen von Debian, legt
# compose.yml, compose.gcp.yml und .env aus den Metadaten unter /opt/feldblick ab und schreibt
# den Caddyfile für den eigenen Namen. Caddy holt das Zertifikat selbst. Danach holt es die
# Abbilder aus der Artifact Registry und startet den Stapel. Eine vorhandene .env bleibt.
set -euo pipefail

meta() {
    curl -fsS -H "Metadata-Flavor: Google" \
        "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1"
}

ziel=/opt/feldblick

if ! command -v docker >/dev/null 2>&1 || ! command -v caddy >/dev/null 2>&1; then
    apt-get update
    apt-get install -y docker.io docker-compose caddy
fi

install -d -m 0750 "$ziel"
meta feldblick-compose > "$ziel/compose.yml"
meta feldblick-compose-gcp > "$ziel/compose.gcp.yml"
if [[ ! -f "$ziel/.env" ]]; then
    (umask 077 && meta feldblick-env > "$ziel/.env")
fi

domain="$(meta feldblick-domain)"
meta feldblick-caddyfile | sed "s/feldblick\.example\.org/$domain/g" > /etc/caddy/Caddyfile
systemctl reload-or-restart caddy

registry="$(meta feldblick-registry)"
gcloud auth configure-docker "${registry%%/*}" --quiet

cd "$ziel"
stapel=(docker compose -f compose.yml -f compose.gcp.yml --profile analyse --profile sprachmodell)
"${stapel[@]}" pull
"${stapel[@]}" up -d --no-build

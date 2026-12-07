#!/usr/bin/env bash
# Schritt 4. Web-Instanz mit fester Adresse, Docker, Compose und Caddy.
#
# Die Instanz läuft mit dem Dienstkonto feldblick-app. compose.yml, compose.gcp.yml, eine .env
# und der Caddyfile gehen über die Metadaten auf die Instanz, web-start.sh richtet sie ein.
# Danach zeigt der DNS-Eintrag für DOMAIN auf die ausgegebene Adresse.
# shellcheck source=gemeinsam.sh
source "$(dirname "${BASH_SOURCE[0]}")/gemeinsam.sh"

if ((!trockenlauf)) && [[ -z "${GPU_PREIS_EUR_STUNDE:-}" ]]; then
    echo "GPU_PREIS_EUR_STUNDE fehlt in den Einstellungen. Ohne Preis kann die Anwendung das Budget nicht einhalten." >&2
    exit 2
fi

# Die .env für die Instanz entsteht als Datei, die gcloud über die Metadaten überträgt. Der
# Trockenlauf nennt statt der vorübergehenden Datei feldblick-web.env und gibt den Befehl aus,
# der sie mit diesem Inhalt anlegt.
inhalt="$(mktemp)"
trap 'rm -f "$inhalt"' EXIT
cat > "$inhalt" <<EOF
APP_URL=https://$DOMAIN
REGISTRY=$registry
FELDBLICK_VERSION=$VERSION
GCE_PROJECT=$PROJEKT
GCE_ZONE=$ZONE
GCE_INSTANCE=$GPU_INSTANZ
GPU_IDLE_MINUTES=$LEERLAUF_MINUTEN
GPU_BUDGET_EUR_MONTH=$BUDGET_EUR
GPU_PRICE_EUR_HOUR=${GPU_PREIS_EUR_STUNDE:-0}
EOF

abschnitt "Feste Adresse für den DNS-Eintrag"
befehl gcloud compute addresses create "$WEB_INSTANZ" --region="$REGION"

abschnitt "Inhalt der .env auf der Instanz"
if ((trockenlauf)); then
    umgebung=feldblick-web.env
    echo "cat > $umgebung <<'ENDE'"
    cat "$inhalt"
    echo "ENDE"
else
    umgebung="$inhalt"
    sed 's/^/#   /' "$inhalt"
fi

abschnitt "Web-Instanz"
befehl gcloud compute instances create "$WEB_INSTANZ" --zone="$ZONE" \
    --machine-type="$WEB_MASCHINE" \
    --image-family=debian-13 --image-project=debian-cloud \
    --boot-disk-size="${WEB_DISK_GB}GB" --boot-disk-type=pd-balanced \
    --subnet="feldblick-$REGION" --address="$WEB_INSTANZ" --tags=feldblick-web \
    --service-account="$konto_app" --scopes=cloud-platform \
    --shielded-secure-boot --shielded-vtpm --shielded-integrity-monitoring \
    --metadata="feldblick-domain=$DOMAIN,feldblick-registry=$registry,enable-oslogin=TRUE" \
    --metadata-from-file="startup-script=$gcp_ordner/web-start.sh,feldblick-compose=$wurzel/compose.yml,feldblick-compose-gcp=$gcp_ordner/compose.gcp.yml,feldblick-caddyfile=$wurzel/deploy/proxy/Caddyfile,feldblick-env=$umgebung"

abschnitt "Adresse für den DNS-Eintrag von $DOMAIN"
befehl gcloud compute addresses describe "$WEB_INSTANZ" --region="$REGION" --format="value(address)"

abschnitt "Erstes Konto der Administration, nach dem Start des Stapels"
befehl gcloud compute ssh "$WEB_INSTANZ" --zone="$ZONE" --tunnel-through-iap \
    --command="sudo docker compose -f /opt/feldblick/compose.yml -f /opt/feldblick/compose.gcp.yml exec app feldblick konto anlegen --email admin@example.org --rolle administration"

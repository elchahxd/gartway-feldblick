# Gemeinsame Teile der Skripte in deploy/gcp. Wird nur eingebunden, nie direkt aufgerufen.
#
# Jedes Skript läuft ohne Schalter als Trockenlauf. Es gibt dann jeden Befehl so aus, wie er
# ausgeführt würde, und ruft weder gcloud noch docker auf. Erst mit --ausfuehren führt es die
# Befehle aus. Die Einstellungen stehen in deploy/gcp/einstellungen.env, im Trockenlauf ohne
# diese Datei gelten die Beispielwerte aus einstellungen.beispiel.env.
# shellcheck shell=bash

set -euo pipefail

gcp_ordner="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC2034  # genutzt in den einbindenden Skripten
wurzel="$(cd "$gcp_ordner/../.." && pwd)"
trockenlauf=1

for argument in "$@"; do
    case "$argument" in
        --ausfuehren) trockenlauf=0 ;;
        --trockenlauf) trockenlauf=1 ;;
        *)
            echo "Unbekannter Schalter $argument. Erlaubt sind --trockenlauf und --ausfuehren." >&2
            exit 2
            ;;
    esac
done

einstellungen="${FELDBLICK_GCP_EINSTELLUNGEN:-$gcp_ordner/einstellungen.env}"
if [[ ! -r "$einstellungen" ]]; then
    if ((trockenlauf)); then
        einstellungen="$gcp_ordner/einstellungen.beispiel.env"
        echo "# Trockenlauf mit den Beispielwerten aus deploy/gcp/einstellungen.beispiel.env"
    else
        echo "Die Einstellungen $einstellungen fehlen. Vorlage ist einstellungen.beispiel.env." >&2
        exit 2
    fi
fi
# shellcheck source=einstellungen.beispiel.env
source "$einstellungen"

# shellcheck disable=SC2034  # genutzt in den einbindenden Skripten
readonly registry="${REGION}-docker.pkg.dev/${PROJEKT}/${REPOSITORY}" \
    konto_app="feldblick-app@${PROJEKT}.iam.gserviceaccount.com" \
    konto_gpu="feldblick-gpu@${PROJEKT}.iam.gserviceaccount.com" \
    rolle_gpu="projects/${PROJEKT}/roles/feldblickGpuSteuerung"

if ((trockenlauf)); then
    echo "# Trockenlauf, nichts wird ausgeführt"
fi

# Führt einen Befehl aus oder gibt ihn im Trockenlauf so aus, dass er sich kopieren lässt.
befehl() {
    if ((trockenlauf)); then
        local teil ausgabe=""
        for teil in "$@"; do
            if [[ "$teil" =~ ^[A-Za-z0-9_@%+=:,./-]+$ ]]; then
                ausgabe+="$teil "
            else
                ausgabe+="'${teil//\'/\'\\\'\'}' "
            fi
        done
        echo "${ausgabe% }"
    else
        "$@"
    fi
}

# Wie befehl, aber für eine Zeile mit Pipe oder Umleitung. Scheitert ein Teil der Pipe,
# scheitert die ganze Zeile.
befehl_shell() {
    if ((trockenlauf)); then
        echo "$1"
    else
        bash -o pipefail -c "$1"
    fi
}

abschnitt() {
    echo
    echo "# $1"
}

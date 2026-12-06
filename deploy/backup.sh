#!/usr/bin/env bash
# Sichert eine Instanz von Feldblick in ein eigenes Verzeichnis.
#
# Aufruf:
#   deploy/backup.sh [ZIEL]
#
# ZIEL ist ein neues Verzeichnis, Standard sicherungen/<Datum>_<Uhrzeit> neben compose.yml.
# Die Sicherung enthält
#
#   datenbank.dump     Abzug der Datenbank im eigenen Format von PostgreSQL
#   daten.tar          Volume daten mit Originalen, Ergebnissen, Validierung und Kandidatenlisten,
#                      ohne abgeleitete Dateien, Exporte, Zwischenspeicher und tmp
#   geheim.tar         Volume geheim mit Datenbankpasswort, Sitzungsgeheimnis und Worker-Token
#   einstellungen.env  die Datei .env
#   abbilder.txt       Dienst, Abbild und Kennung des Abbilds je Container
#   modelle.lock       Sperre der Modellgewichte
#   stand.env          Version, Commit, Fassung des Schemas und Zeitpunkt
#   SHA256SUMS         Prüfsummen aller Dateien
#
# Anwendung, App-Worker und Analyse-Worker stehen während der Sicherung, die Datenbank läuft
# weiter. Danach laufen wieder dieselben Dienste wie vorher, und die Sicherung ist für die
# Überwachung vermerkt. Abgeleitete Dateien entstehen nach einer Wiederherstellung neu.
# Das Verzeichnis ist nur für die eigene Kennung lesbar, denn es enthält Geheimnisse.
# shellcheck source=gemeinsam.sh
source "$(dirname "${BASH_SOURCE[0]}")/gemeinsam.sh"

case "${1:-}" in
    -h | --hilfe)
        hilfe
        exit 0
        ;;
    -*)
        echo "Unbekannter Schalter $1. Aufruf deploy/backup.sh [ZIEL]" >&2
        exit 2
        ;;
esac
if (($# > 1)); then
    echo "Aufruf deploy/backup.sh [ZIEL]" >&2
    exit 2
fi
if (($# == 1)); then
    ziel="$(realpath -m -- "$1")"
else
    ziel="$wurzel/sicherungen/$(date +%Y-%m-%d_%H%M%S)"
fi
[[ ! -e "$ziel" ]] || abbruch "$ziel gibt es schon. Jede Sicherung braucht ein neues Verzeichnis."

cd "$wurzel"
umask 077
laufend="$(laufende_dienste)"
grep -qx db <<<"$laufend" || abbruch "Die Datenbank läuft nicht. Erst docker compose up -d db."
mkdir -p "$ziel"

mapfile -t angehalten < <(auswahl "$laufend" "${schreibende_dienste[@]}")
wieder_starten() {
    if ((${#angehalten[@]})); then
        melde "Starte ${angehalten[*]} wieder."
        compose start "${angehalten[@]}"
    fi
}
trap wieder_starten EXIT
if ((${#angehalten[@]})); then
    melde "Halte ${angehalten[*]} an, damit Datenbank und Dateien denselben Stand haben."
    compose stop "${angehalten[@]}"
fi

melde "Sichere die Datenbank."
compose exec -T db pg_dump -U feldblick -d feldblick -Fc >"$ziel/datenbank.dump"
schema="$(schema_fassung)"

melde "Sichere das Volume daten ohne abgeleitete Dateien."
compose run --rm --no-deps -T --entrypoint tar app -C /daten \
    --exclude=./abgeleitet --exclude=./exporte --exclude=./zwischenspeicher --exclude=./tmp \
    -cf - . >"$ziel/daten.tar"

melde "Sichere das Volume geheim."
compose run --rm --no-deps -T --entrypoint tar geheimnisse -C /geheim -cf - . >"$ziel/geheim.tar"

if [[ -f .env ]]; then
    cp .env "$ziel/einstellungen.env"
fi
cp deploy/modelle.lock "$ziel/modelle.lock"
mapfile -t container < <(compose ps -a -q)
if ((${#container[@]})); then
    docker inspect --format \
        '{{index .Config.Labels "com.docker.compose.service"}} {{.Config.Image}} {{.Image}}' \
        "${container[@]}" | sort -u >"$ziel/abbilder.txt"
fi
commit="$(quellstand)"
{
    echo "VERSION=$(aktuelle_version)"
    echo "COMMIT=${commit:-$(env_wert FELDBLICK_COMMIT)}"
    echo "SCHEMA=$schema"
    echo "ZEIT=$(date -Iseconds)"
} >"$ziel/stand.env"
(cd "$ziel" && sha256sum -- * >SHA256SUMS)

trap - EXIT
wieder_starten
groesse="$(du -sb "$ziel" | cut -f1)"
if grep -qx app <<<"$(laufende_dienste)"; then
    compose exec -T app feldblick sicherung vermerken --ort "$ziel" --groesse "$groesse" >&2 ||
        melde "Die Sicherung ist vollständig, ließ sich aber nicht vermerken."
else
    melde "Die Anwendung läuft nicht, die Sicherung ist deshalb nicht vermerkt."
fi
melde "Sicherung mit $((groesse / 1024 / 1024)) MiB in $ziel."

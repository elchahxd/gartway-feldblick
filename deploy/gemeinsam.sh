# Gemeinsame Teile von backup.sh, restore.sh, update.sh, rollback.sh und probe.sh. Wird nur
# eingebunden, nie direkt aufgerufen.
#
# Alle Skripte arbeiten im Verzeichnis mit compose.yml, gleich von wo sie aufgerufen werden.
# Compose liest dort .env, also auch COMPOSE_FILE, COMPOSE_PROFILES und COMPOSE_PROJECT_NAME.
# Meldungen gehen auf die Fehlerausgabe, Geheimnisse erscheinen nie.
# shellcheck shell=bash

set -euo pipefail

wurzel="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck disable=SC2034  # genutzt in den einbindenden Skripten
rueckfall_datei="$wurzel/sicherungen/rueckfall.env"
# Dienste, die Datenbank oder Dateien ändern. Sie stehen während Sicherung und Wiederherstellung.
# shellcheck disable=SC2034  # genutzt in den einbindenden Skripten
schreibende_dienste=(app app-worker analyse)
# Dienste aus Profilen, die nach Update, Rückfall und Wiederherstellung wieder laufen sollen.
profil_dienste=(analyse sprachmodell)
# Sekunden, die Compose höchstens auf gesunde Dienste wartet.
wartezeit="${FELDBLICK_WARTEZEIT:-600}"

# Gibt den Kopfkommentar des aufrufenden Skripts als Hilfe aus.
hilfe() {
    sed -n '2,/^# shellcheck/{/^# shellcheck/d;s/^# \{0,1\}//;p;}' "$0"
}

melde() {
    printf '%s  %s\n' "$(date +%H:%M:%S)" "$*" >&2
}

abbruch() {
    melde "Abbruch. $*"
    exit 1
}

compose() {
    docker compose "$@"
}

# Dienste mit laufendem Container, eine Zeile je Dienst. Compose nennt dabei auch Dienste aus
# Profilen, die in diesem Aufruf nicht aktiv sind.
laufende_dienste() {
    compose ps --services --status running
}

# Gibt die Namen aus der Liste $2... aus, die in der Zeilenliste $1 vorkommen.
auswahl() {
    local liste="$1" name
    shift
    for name in "$@"; do
        if grep -qx -- "$name" <<<"$liste"; then
            echo "$name"
        fi
    done
}

# Profile laufender Dienste durch Kommas getrennt, etwa analyse,sprachmodell.
laufende_profile() {
    local profile
    profile="$(auswahl "$1" "${profil_dienste[@]}" | paste -sd, -)"
    echo "$profile"
}

# Schalter --profile für jedes Profil der Liste mit Kommas.
profil_schalter() {
    local profil
    local -a liste
    IFS=, read -ra liste <<<"$1"
    for profil in "${liste[@]}"; do
        if [[ -n "$profil" ]]; then
            printf '%s\n' --profile "$profil"
        fi
    done
}

# Wert der Zeile NAME=wert in .env, leer ohne Zeile.
env_wert() {
    local datei="$wurzel/.env"
    if [[ -f "$datei" ]]; then
        sed -n "s/^$1=//p" "$datei" | tail -n 1
    fi
}

# Version aus .env mit derselben Voreinstellung wie compose.yml.
aktuelle_version() {
    local version
    version="$(env_wert FELDBLICK_VERSION)"
    echo "${version:-0.1.0}"
}

# Setzt NAME=wert in .env. Eine vorhandene Zeile wird ersetzt, sonst kommt die Zeile ans Ende.
# Die Datei behält Eigentümer und Rechte.
env_setzen() {
    local datei="$wurzel/.env" neu
    touch "$datei"
    neu="$(awk -v name="$1" -v wert="$2" '
        index($0, name "=") == 1 { print name "=" wert; gesetzt = 1; next }
        { print }
        END { if (!gesetzt) print name "=" wert }
    ' "$datei")"
    printf '%s\n' "$neu" >"$datei"
}

# Liest eine Datei mit Zeilen NAME=wert, wie sie update.sh und backup.sh schreiben, ohne sie
# auszuführen. Gibt den Wert zu NAME aus.
datei_wert() {
    sed -n "s/^$2=//p" "$1" | tail -n 1
}

# Fassung des Schemas in der Datenbank.
schema_fassung() {
    compose exec -T db psql -U feldblick -d feldblick -tAc 'SELECT version_num FROM alembic_version'
}

# Commit des Quellstands, ohne git leer.
quellstand() {
    git -C "$wurzel" rev-parse "${1:-HEAD}" 2>/dev/null || true
}

arbeitsbaum_sauber() {
    [[ -z "$(git -C "$wurzel" status --porcelain --untracked-files=no)" ]]
}

# Startet alle Dienste der Grundausstattung und die Dienste der genannten Profile und wartet,
# bis sie gesund sind. Weitere Schalter für up folgen nach den Profilen.
starten() {
    local profile="$1"
    shift
    local -a schalter
    mapfile -t schalter < <(profil_schalter "$profile")
    compose "${schalter[@]}" up -d --wait --wait-timeout "$wartezeit" "$@"
}

# Rückfall auf den Stand vor dem letzten Update nach sicherungen/rueckfall.env. Mit dem
# Argument 1 spielt er zusätzlich die Sicherung vor dem Update zurück.
#
# update.sh und rollback.sh rufen diese Funktion auf. Sie steht hier, damit ein scheiterndes
# Update den Rückfall mit dem Code der vorigen Version ausführt, der schon geladen ist, bevor
# git den Quellstand wechselt.
rueckfall() {
    local mit_sicherung="$1" ref commit version sicherung profile
    [[ -f "$rueckfall_datei" ]] ||
        abbruch "Es gibt keinen Rückfallstand. Er entsteht mit deploy/update.sh in $rueckfall_datei."
    ref="$(datei_wert "$rueckfall_datei" VORIGER_REF)"
    commit="$(datei_wert "$rueckfall_datei" VORIGER_COMMIT)"
    version="$(datei_wert "$rueckfall_datei" VORIGE_VERSION)"
    sicherung="$(datei_wert "$rueckfall_datei" SICHERUNG)"
    profile="$(datei_wert "$rueckfall_datei" PROFILE)"
    [[ -n "$commit" && -n "$version" ]] || abbruch "$rueckfall_datei ist unvollständig."
    if ((mit_sicherung)) && [[ ! -f "$sicherung/SHA256SUMS" ]]; then
        abbruch "Die Sicherung $sicherung aus dem Rückfallstand fehlt."
    fi
    cd "$wurzel"
    arbeitsbaum_sauber || abbruch "Der Quellstand hat lokale Änderungen. Erst committen oder verwerfen."

    melde "Rückfall auf Version $version, Commit ${commit:0:12}."
    if [[ -n "$ref" && "$(quellstand "$ref")" == "$commit" ]]; then
        git checkout --quiet "$ref"
    else
        git checkout --quiet --detach "$commit"
    fi
    env_setzen FELDBLICK_VERSION "$version"
    env_setzen FELDBLICK_COMMIT "$(git rev-parse --short HEAD)"

    if ((mit_sicherung)); then
        "$wurzel/deploy/restore.sh" "$sicherung"
    fi
    # Die Abbilder der vorigen Version sind noch da, gebaut wird nur, was fehlt.
    starten "$profile" || abbruch "Die Dienste der Version $version werden nicht gesund. Protokoll mit docker compose logs app."
    melde "Version $version läuft wieder, Schema $(schema_fassung)."
    pruefen_melden
}

# Führt feldblick pruefen aus und gibt dessen Ergebnis wieder, ohne abzubrechen.
pruefen_melden() {
    if compose exec -T app feldblick pruefen >&2; then
        melde "feldblick pruefen meldet keine Lücke."
    else
        melde "feldblick pruefen meldet eine Lücke, siehe oben."
    fi
}

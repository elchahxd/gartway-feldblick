#!/usr/bin/env bash
# Kehrt zum Stand vor dem letzten Update zurück.
#
# Aufruf:
#   deploy/rollback.sh [--mit-sicherung]
#
# Das Skript liest sicherungen/rueckfall.env, das deploy/update.sh schreibt. Es checkt den
# vorigen Commit aus, setzt FELDBLICK_VERSION und FELDBLICK_COMMIT in .env zurück und startet
# die Dienste mit den Abbildern der vorigen Version, ohne neu zu bauen.
#
# Ohne Schalter bleiben Datenbank und Dateien, wie sie sind. Migrationen erweitern das Schema
# nur, die vorige Version läuft deshalb auf dem Schema der neuen weiter, und alles seit dem
# Update Erfasste bleibt erhalten. Nennt der Changelog ein Release als nicht rückfallfähig,
# spielt --mit-sicherung zusätzlich die Sicherung vor dem Update zurück. Was seit dem Update
# gespeichert wurde, geht dann verloren.
# shellcheck source=gemeinsam.sh
source "$(dirname "${BASH_SOURCE[0]}")/gemeinsam.sh"

# Wie in update.sh steht der Ablauf in einer Funktion, weil git checkout diese Datei ersetzt.
main() {
    local mit_sicherung=0
    case "$*" in
        "") ;;
        --mit-sicherung) mit_sicherung=1 ;;
        -h | --hilfe)
            hilfe
            exit 0
            ;;
        *)
            echo "Aufruf deploy/rollback.sh [--mit-sicherung]" >&2
            exit 2
            ;;
    esac
    rueckfall "$mit_sicherung"
}

main "$@"; exit

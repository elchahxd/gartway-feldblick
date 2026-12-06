#!/usr/bin/env bash
# Alle Schritte in Reihenfolge. Ohne Schalter ein Trockenlauf, mit --ausfuehren die Einrichtung.
# Zwischen Schritt 4 und 5 muss der Stapel der Web-Instanz laufen, weil Schritt 5 das
# Worker-Token von dort holt. Mit --ausfuehren wartet das Skript deshalb auf eine Bestätigung.
set -euo pipefail
ordner="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
for schritt in 1-projekt 2-dienstkonten 3-abbilder 4-web-instanz 5-gpu-instanz 6-budget; do
    echo
    echo "## $schritt"
    if [[ "$schritt" == 5-gpu-instanz && " $* " == *" --ausfuehren "* ]]; then
        read -r -p "Läuft der Stapel auf der Web-Instanz? Weiter mit Enter. " _
    fi
    "$ordner/$schritt.sh" "$@"
done

#!/usr/bin/env bash
# Stellt eine Instanz aus einer Sicherung von deploy/backup.sh wieder her.
#
# Aufruf:
#   deploy/restore.sh QUELLE
#
# QUELLE ist das Verzeichnis der Sicherung. Das Skript prüft zuerst alle Prüfsummen, legt
# fehlende Volumes und Container an und hält Anwendung, App-Worker und Analyse-Worker an. Es
# spielt das Volume geheim zurück, bevor die Datenbank zum ersten Mal startet, ersetzt die
# Datenbank und das Volume daten vollständig durch die Sicherung, schreibt die abgeleiteten
# Dateien aus den Originalen neu, startet alle Dienste und führt feldblick pruefen aus.
#
# Der Quellstand sollte dieselbe Version haben wie die Sicherung, siehe stand.env. .env bleibt
# unverändert, die Fassung aus der Sicherung liegt dort als einstellungen.env. Alles, was die
# Instanz seit der Sicherung gespeichert hat, geht verloren.
# shellcheck source=gemeinsam.sh
source "$(dirname "${BASH_SOURCE[0]}")/gemeinsam.sh"

case "${1:-}" in
    -h | --hilfe)
        hilfe
        exit 0
        ;;
    -* | "")
        echo "Aufruf deploy/restore.sh QUELLE" >&2
        exit 2
        ;;
esac
if (($# != 1)); then
    echo "Aufruf deploy/restore.sh QUELLE" >&2
    exit 2
fi
quelle="$(realpath -m -- "$1")"

[[ -f "$quelle/SHA256SUMS" ]] || abbruch "In $quelle liegt keine Sicherung mit SHA256SUMS."
for datei in datenbank.dump daten.tar geheim.tar; do
    grep -q " $datei\$" "$quelle/SHA256SUMS" || abbruch "Der Sicherung fehlt $datei."
done
melde "Prüfe die Prüfsummen der Sicherung."
(cd "$quelle" && sha256sum --quiet --strict -c SHA256SUMS) ||
    abbruch "Die Prüfsummen stimmen nicht. Die Sicherung ist beschädigt oder unvollständig."

cd "$wurzel"
version_sicherung="$(datei_wert "$quelle/stand.env" VERSION 2>/dev/null || true)"
if [[ -n "$version_sicherung" && "$version_sicherung" != "$(aktuelle_version)" ]]; then
    melde "Hinweis. Die Sicherung stammt von Version $version_sicherung, hier ist $(aktuelle_version) eingestellt."
fi

laufend="$(laufende_dienste)"
profile="$(laufende_profile "$laufend")"
melde "Lege fehlende Volumes und Container an."
compose up --no-start
mapfile -t anhalten < <(auswahl "$laufend" "${schreibende_dienste[@]}")
if ((${#anhalten[@]})); then
    melde "Halte ${anhalten[*]} an."
    compose stop "${anhalten[@]}"
fi

melde "Spiele das Volume geheim zurück."
compose run --rm --no-deps -T --entrypoint sh geheimnisse \
    -c 'find /geheim -mindepth 1 -delete && tar -C /geheim -xf -' <"$quelle/geheim.tar"

melde "Starte die Datenbank."
compose up -d --wait --wait-timeout "$wartezeit" db
# Auf einem neuen Volume richtet sich die Datenbank ein und startet dabei einmal neu. Bis sie
# Verbindungen annimmt, wird der erste Befehl wiederholt.
for versuch in {1..10}; do
    if compose exec -T db dropdb -U feldblick --if-exists --force feldblick; then
        break
    fi
    ((versuch < 10)) || abbruch "Die Datenbank nimmt keine Verbindung an."
    sleep 3
done
compose exec -T db createdb -U feldblick feldblick
melde "Spiele die Datenbank zurück."
compose exec -T db pg_restore -U feldblick -d feldblick --no-owner --exit-on-error \
    --single-transaction <"$quelle/datenbank.dump"
# Das Passwort der Datenbank gilt nach dem Volume geheim, auch wenn die Datenbank vorher mit
# einem anderen eingerichtet wurde. psql liest es selbst aus der Datei.
compose exec -T db psql -U feldblick -d feldblick -q -v ON_ERROR_STOP=1 <<'SQL'
\set passwort `cat /geheim/postgres_passwort`
ALTER ROLE feldblick PASSWORD :'passwort';
SQL

melde "Spiele das Volume daten zurück."
compose run --rm --no-deps -T --entrypoint sh app \
    -c 'find /daten -mindepth 1 -delete && tar -C /daten -xf -' <"$quelle/daten.tar"
melde "Schreibe die abgeleiteten Dateien aus den Originalen neu."
compose run --rm --no-deps -T app ableitungen erneuern >&2

melde "Starte alle Dienste."
starten "$profile" || abbruch "Die Dienste werden nicht gesund. Protokoll mit docker compose logs app."
melde "Wiederhergestellt aus $quelle, Schema $(schema_fassung)."
pruefen_melden

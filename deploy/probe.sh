#!/usr/bin/env bash
# Probe für Sicherung, Update, Rückfall und Wiederherstellung mit einer eigenen Instanz.
#
# Aufruf aus dem Repository:
#   deploy/probe.sh
#
# Die Probe kopiert den Quellstand in ein leeres Verzeichnis mit eigenem git und legt dort drei
# Commits an. A ist der aktuelle Stand, B fügt eine Migration mit einer neuen Tabelle hinzu,
# C eine Migration, die scheitert. Sie startet A als Compose-Projekt feldblick-probe auf einem
# eigenen Port, lädt Testfotos über die Schnittstelle hoch, lässt den Analyse-Simulator sie
# auswerten und begutachtet eine Artbestimmung. Danach
#
#   1. Update auf B mit deploy/update.sh, dort eine weitere Begutachtung
#   2. Rückfall auf A mit deploy/rollback.sh, A läuft auf dem Schema von B
#   3. Update auf C, das scheitert und mit der Sicherung von selbst auf A zurückfällt
#   4. docker compose down --volumes und deploy/restore.sh auf leeren Volumes
#
# Vor und nach jedem Schritt vergleicht sie Zahl und Prüfsumme der Zeilen von Fotos,
# Ergebnissen und Begutachtungen sowie SHA-256 jeder Datei im Volume daten, die abgeleiteten
# Dateien eingeschlossen. Am Ende entfernt sie Container, Volumes und Abbilder der Probe und
# ihr Verzeichnis. Die Abbilder von B und C entfernt sie schon nach ihrem Schritt. Jeder
# Compose-Befehl der Probe und der Skripte, die sie aufruft, nennt das Projekt feldblick-probe,
# auch wenn COMPOSE_PROJECT_NAME in der Umgebung etwas anderes sagt. Andere Compose-Projekte und
# Abbilder bleiben unberührt. Den Bau-Zwischenspeicher lässt sie stehen.
#
# Umgebung:
#   PROBE_PORT      Port auf localhost, Standard 8590
#   PROBE_ORDNER    Arbeitsverzeichnis, Standard ein neues Verzeichnis unter /tmp. Ein
#                   vorgegebenes Verzeichnis darf nicht bestehen oder muss leer sein. Am Ende
#                   entfernt die Probe nur, was sie selbst angelegt hat.
#   PROBE_BEHALTEN  mit 1 bleiben Instanz, Abbilder und Verzeichnis nach dem Lauf stehen
#   PROBE_MIN_FREI_MB  freier Platz in MB, unter dem die Probe nicht baut, Standard 2048
#   CA_BUNDLE       PEM-Datei einer eigenen Zertifizierungsstelle für den Bau, wie im
#                   Betriebshandbuch unter Variante ohne GPU, Schritt 3
#
# Braucht docker mit Compose, git, curl, jq und uv mit den Paketen aus uv.lock, also nach
# uv sync --all-packages. Der Bau braucht Netz, die Probe selbst nicht. Exit-Code 0 heißt, dass
# alle Vergleiche gleich ausgingen.
# shellcheck source=gemeinsam.sh
source "$(dirname "${BASH_SOURCE[0]}")/gemeinsam.sh"

case "${1:-}" in
    -h | --hilfe)
        hilfe
        exit 0
        ;;
    "") ;;
    *)
        echo "Aufruf deploy/probe.sh, Einstellungen über die Umgebung, siehe --hilfe." >&2
        exit 2
        ;;
esac

readonly projekt=feldblick-probe
# Gilt auch für update.sh, rollback.sh und restore.sh, die die Probe in ihrer Kopie aufruft. Eine
# Variable der Umgebung ginge sonst der .env der Kopie vor.
export COMPOSE_PROJECT_NAME="$projekt"
unset COMPOSE_FILE COMPOSE_PROFILES
quelle="$wurzel"
port="${PROBE_PORT:-8590}"
# Ein eigenes Verzeichnis entfernt die Probe am Ende ganz, in einem vorgegebenen leeren
# Verzeichnis nur ihren Inhalt.
ordner_eigen=1
if [[ -z "${PROBE_ORDNER:-}" ]]; then
    ordner="$(mktemp -d /tmp/feldblick-probe.XXXXXX)"
elif [[ -e "$PROBE_ORDNER" ]]; then
    [[ -d "$PROBE_ORDNER" && -z "$(ls -A "$PROBE_ORDNER")" ]] ||
        abbruch "PROBE_ORDNER $PROBE_ORDNER ist nicht leer. Die Probe braucht ein leeres oder neues Verzeichnis."
    ordner="$(cd "$PROBE_ORDNER" && pwd)"
    ordner_eigen=0
else
    mkdir -p "$PROBE_ORDNER"
    ordner="$(cd "$PROBE_ORDNER" && pwd)"
fi
kopie="$ordner/feldblick"
email=probe@example.org
mindestens="${PROBE_MIN_FREI_MB:-2048}"
# Die Wartezeit gilt auch für das scheiternde Update auf C, das erst nach ihr zurückfällt.
export FELDBLICK_WARTEZEIT="${FELDBLICK_WARTEZEIT:-240}"
simulator_pid=""
beginn=$SECONDS

for werkzeug in docker git curl jq uv; do
    command -v "$werkzeug" >/dev/null || abbruch "Die Probe braucht $werkzeug."
done
if docker ps -a --format '{{.Label "com.docker.compose.project"}}' | grep -qx "$projekt" ||
    docker volume ls -q --filter "label=com.docker.compose.project=$projekt" | grep -q .; then
    abbruch "Das Projekt $projekt besteht schon. Entfernen mit docker compose -p $projekt down --volumes."
fi

schritt() {
    printf '\n== %s (nach %d s)\n' "$*" "$((SECONDS - beginn))" >&2
}

# Compose-Befehle der Probe laufen immer in ihrer Kopie mit deren .env und ihrem Projekt.
probe_compose() {
    (cd "$kopie" && docker compose -p "$projekt" "$@")
}

sql() {
    probe_compose exec -T db psql -U feldblick -d feldblick -v ON_ERROR_STOP=1 -tAc "$1"
}

# Bricht ab, wenn auf dem Datenträger von Docker weniger als PROBE_MIN_FREI_MB frei sind.
platz_pruefen() {
    local wurzel_docker frei
    wurzel_docker="$(docker info --format '{{.DockerRootDir}}' 2>/dev/null || true)"
    frei="$(df -Pm "${wurzel_docker:-/}" | awk 'NR == 2 { print $4 }')"
    ((frei >= mindestens)) ||
        abbruch "Nur $frei MB frei, die Probe baut erst ab $mindestens MB (PROBE_MIN_FREI_MB)."
    melde "$frei MB frei für den Bau."
}

abbilder_entfernen() {
    local version
    for version in "$@"; do
        docker image rm "feldblick-app:$version" "feldblick-db:16-$version" >/dev/null 2>&1 || true
    done
}

# Wie viele Schichten das Abbild der Anwendung einer Version mit dem von A teilt.
schichten_melden() {
    local a b
    a="$(docker image inspect --format '{{range .RootFS.Layers}}{{println .}}{{end}}' feldblick-app:probe-a)"
    b="$(docker image inspect --format '{{range .RootFS.Layers}}{{println .}}{{end}}' "feldblick-app:$1")"
    melde "feldblick-app:$1 teilt $(grep -cxFf <(grep . <<<"$a") <<<"$b") von $(grep -c . <<<"$b") Schichten mit probe-a."
}

aufraeumen() {
    local status=$?
    if [[ -n "$simulator_pid" ]]; then
        kill "$simulator_pid" 2>/dev/null || true
        wait "$simulator_pid" 2>/dev/null || true
    fi
    if [[ "${PROBE_BEHALTEN:-0}" == 1 ]]; then
        melde "Instanz, Abbilder und $ordner bleiben stehen."
    else
        if [[ -f "$kopie/.env" ]]; then
            probe_compose down --volumes --remove-orphans --timeout 5 >/dev/null 2>&1 || true
            abbilder_entfernen probe-a probe-b probe-c
        fi
        if ((ordner_eigen)); then
            rm -rf "$ordner"
        else
            find "$ordner" -mindepth 1 -delete
        fi
    fi
    if ((status == 0)); then
        printf '\nProbe bestanden nach %d s.\n' "$((SECONDS - beginn))" >&2
    else
        printf '\nProbe gescheitert nach %d s, Code %d.\n' "$((SECONDS - beginn))" "$status" >&2
    fi
}
trap aufraeumen EXIT

# --- Kopie mit den Commits A, B und C ------------------------------------------------------

schritt "Kopie des Quellstands in $kopie"
mkdir -p "$kopie"
git -C "$quelle" ls-files -z --cached --others --exclude-standard |
    (cd "$quelle" && tar --null --ignore-failed-read -T - -cf -) | tar -C "$kopie" -xf -
git -C "$kopie" init -q -b probe
git -C "$kopie" add -A
probe_git() {
    git -C "$kopie" -c user.name=Probe -c user.email="$email" -c commit.gpgsign=false "$@"
}
probe_git commit -q -m "Stand A"
commit_a="$(git -C "$kopie" rev-parse HEAD)"

{
    echo "COMPOSE_PROJECT_NAME=$projekt"
    echo "FELDBLICK_PORT=$port"
    echo "APP_URL=http://localhost:$port"
    echo "FELDBLICK_VERSION=probe-a"
    echo "FELDBLICK_COMMIT=${commit_a:0:7}"
    echo "OFFLINE_MODE=true"
    if [[ -n "${CA_BUNDLE:-}" ]]; then
        echo "COMPOSE_FILE=compose.yml:deploy/ca-bundle.yml"
        echo "CA_BUNDLE=$CA_BUNDLE"
    fi
} >"$kopie/.env"
[[ "$(probe_compose config --no-interpolate --format json | jq -r .name)" == "$projekt" ]] ||
    abbruch "Compose nutzt nicht das Projekt $projekt."

# --- Stand A mit Daten ---------------------------------------------------------------------

schritt "Bau und Start von A"
platz_pruefen
probe_compose up -d --build --wait --wait-timeout 900
probe_compose exec -T app feldblick kandidaten laden /app/daten/kandidaten/gefaesspflanzen-de >&2
passwort="$(head -c 24 /dev/urandom | base64 | tr -d '/+=')"
FELDBLICK_PASSWORT="$passwort" probe_compose exec -T -e FELDBLICK_PASSWORT app \
    feldblick konto anlegen --email "$email" --rolle administration --name Probe >&2
schema_a="$(sql 'SELECT version_num FROM alembic_version')"

schritt "Analyse-Simulator als Worker"
worker_token="$(probe_compose exec -T app cat /geheim/worker_token)"
(
    cd "$quelle"
    export FELDBLICK_URL="http://127.0.0.1:$port" WORKER_TOKEN="$worker_token" \
        SIM_WORKER_ID=probe-simulator SIM_KALTSTART_SEKUNDEN=0
    exec uv run --frozen python -m analyse_simulator
) >"$ordner/simulator.log" 2>&1 &
simulator_pid=$!
unset worker_token

basis="http://127.0.0.1:$port/api/v1"
# Sitzung und CSRF-Token stehen in einer Datei nur für die Probe, curl liest sie mit -H @Datei.
# So erscheinen sie nicht in der Prozessliste.
sitzungskopf="$ordner/sitzung.kopf"
anmelden() {
    local kopf antwort csrf sitzung
    kopf="$(mktemp "$ordner/kopf.XXXXXX")"
    antwort="$(E="$email" P="$passwort" jq -n '{email: env.E, password: env.P}' |
        curl -fsS -D "$kopf" -H 'content-type: application/json' \
            -H "origin: http://localhost:$port" --data-binary @- "$basis/auth/login")"
    csrf="$(jq -r .csrf_token <<<"$antwort")"
    sitzung="$(sed -n 's/^set-cookie: \(feldblick_sitzung=[^;]*\).*/\1/Ip' "$kopf")"
    rm -f "$kopf"
    [[ -n "$sitzung" && -n "$csrf" ]] || abbruch "Die Anmeldung über die Schnittstelle ist gescheitert."
    (umask 077 && printf 'cookie: %s\nx-csrf-token: %s\n' "$sitzung" "$csrf" >"$sitzungskopf")
}
api() {
    local methode="$1" pfad="$2"
    shift 2
    curl -fsS -X "$methode" -H @"$sitzungskopf" \
        -H "origin: http://localhost:$port" "$@" "$basis$pfad"
}

schritt "Projekt und Testfotos über die Schnittstelle"
anmelden
projekt_id="$(api POST /projects -H 'content-type: application/json' \
    --data '{"name": "Probe Sicherung und Rückfall"}' | jq -r .id)"
mkdir -p "$ordner/fotos"
(cd "$quelle" && uv run --frozen python - "$ordner/fotos") <<'PY'
"""Testfotos: Wiese mit farbigen Blüten, eines breiter als 4096 px für die Kachelpyramide."""

import sys
from pathlib import Path

import numpy as np
from PIL import Image

ziel = Path(sys.argv[1])
rng = np.random.default_rng(54)
farben = [(250, 250, 245), (245, 210, 40), (150, 90, 200), (230, 60, 60)]
for nummer, (breite, hoehe) in enumerate([(1600, 1200)] * 8 + [(4400, 900)]):
    grund = rng.normal([70, 120, 50], 18, (hoehe, breite, 3))
    for _ in range(40):
        x, y = int(rng.integers(breite)), int(rng.integers(hoehe))
        r = int(rng.integers(8, 30))
        grund[max(0, y - r) : y + r, max(0, x - r) : x + r] = farben[nummer % len(farben)]
    bild = Image.fromarray(np.clip(grund, 0, 255).astype(np.uint8), "RGB")
    endung = "png" if breite > 4096 else "jpg"
    bild.save(ziel / f"probe-{nummer:02d}.{endung}", quality=88)
PY
mapfile -t fotos < <(find "$ordner/fotos" -type f | sort)
dateien=()
for foto in "${fotos[@]}"; do
    dateien+=(-F "files=@$foto")
done
angenommen="$(api POST "/projects/$projekt_id/photos" "${dateien[@]}" | jq .accepted)"
((angenommen == ${#fotos[@]})) || abbruch "Nur $angenommen von ${#fotos[@]} Fotos angenommen."

# Wartet, bis keine Aufträge mehr offen sind, zweimal hintereinander.
warten_auf_ruhe() {
    local ruhig=0 offen
    for _ in {1..120}; do
        offen="$(sql "SELECT count(*) FROM job WHERE status IN ('QUEUED', 'RUNNING')")"
        if ((offen == 0)); then
            ((++ruhig >= 2)) && return 0
        else
            ruhig=0
        fi
        sleep 5
    done
    abbruch "Nach zehn Minuten sind noch $offen Aufträge offen."
}

begutachten() {
    local bestimmung status
    bestimmung="$(sql "SELECT p.id FROM species_prediction p WHERE p.current
        AND p.status = 'PROPOSED' AND p.top_taxon_id IS NOT NULL
        AND NOT EXISTS (SELECT 1 FROM review r WHERE r.target_id = p.id)
        ORDER BY p.id LIMIT 1")"
    [[ -n "$bestimmung" ]] || abbruch "Es gibt keine offene Artbestimmung zum Begutachten."
    anmelden
    status="$(api POST "/species/$bestimmung/review" -H 'content-type: application/json' \
        --data "{\"action\": \"bestaetigen\", \"comment\": \"$1\"}" | jq -r .review.status)"
    melde "Begutachtung $1 mit Status $status."
}

schritt "Auswertung durch den Simulator"
warten_auf_ruhe
begutachten "Probe auf A"
warten_auf_ruhe

# --- Schnappschüsse und Vergleich ----------------------------------------------------------

# Zahl und md5 der Zeilen je Tabelle, dazu SHA-256 jeder Datei im Volume daten. Die Probe läuft
# ohne externe Dienste, Zwischenspeicher, Exporte und tmp bleiben deshalb leer.
schnappschuss() {
    local name="$1" tabelle
    {
        for tabelle in photo species_prediction count_result detection structure_result \
            structure_cluster habitat_context review; do
            sql "SELECT '$tabelle', count(*), md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), ''))
                FROM $tabelle t"
        done
        sql "SELECT 'job', count(*), md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), ''))
            FROM (SELECT id, kind, status, photo_id, result_digest, result FROM job
                WHERE photo_id IS NOT NULL) t"
    } >"$ordner/$name.zeilen"
    probe_compose run --rm --no-deps -T --entrypoint sh app -c \
        'cd /daten && find . -type f ! -path "./tmp/*" -print0 | sort -z | xargs -0 -r sha256sum' \
        >"$ordner/$name.dateien"
    melde "Schnappschuss $name mit $(wc -l <"$ordner/$name.dateien") Dateien:"
    sed 's/^/    /' "$ordner/$name.zeilen" >&2
}

vergleichen() {
    local vorher="$1" nachher="$2" art
    for art in zeilen dateien; do
        if ! diff -u "$ordner/$vorher.$art" "$ordner/$nachher.$art" >&2; then
            abbruch "Die $art von $vorher und $nachher unterscheiden sich."
        fi
    done
    melde "Zeilen und Dateien von $vorher und $nachher sind gleich, $(grep -c ./abgeleitet/ \
        "$ordner/$nachher.dateien") davon abgeleitet."
}

erwarten() {
    [[ "$2" == "$3" ]] || abbruch "$1 ist $2, erwartet war $3."
    melde "$1 ist $3."
}

stand_pruefen() {
    local version="$1" commit="$2" schema="$3"
    erwarten "Version in .env" "$(sed -n 's/^FELDBLICK_VERSION=//p' "$kopie/.env")" "$version"
    erwarten "Commit" "$(git -C "$kopie" rev-parse HEAD)" "$commit"
    erwarten "Schema" "$(sql 'SELECT version_num FROM alembic_version')" "$schema"
    erwarten "Abbild der Anwendung" "$(docker inspect --format '{{.Config.Image}}' \
        "$(probe_compose ps -q app)")" "feldblick-app:$version"
    curl -fsS "http://127.0.0.1:$port/health/ready" >/dev/null || abbruch "/health/ready antwortet nicht."
}

schnappschuss a

# --- B und C -------------------------------------------------------------------------------

versionen="$kopie/app/src/feldblick/migrations/versions"
cat >"$versionen/9001_probe_b.py" <<PY
"""Probe B: erweiternde Migration mit neuer Tabelle."""

import sqlalchemy as sa
from alembic import op

revision = "probe_b"
down_revision = "$schema_a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "probe_erweiterung",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("notiz", sa.Text(), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_table("probe_erweiterung")
PY
probe_git add -A
probe_git commit -q -m "Stand B"
commit_b="$(git -C "$kopie" rev-parse HEAD)"
cat >"$versionen/9002_probe_c.py" <<'PY'
"""Probe C: Migration, die nach einer ersten Änderung scheitert."""

import sqlalchemy as sa
from alembic import op

revision = "probe_c"
down_revision = "probe_b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("probe_c", sa.Column("id", sa.Integer(), primary_key=True))
    raise RuntimeError("Die Migration der Probe C scheitert absichtlich.")


def downgrade() -> None:
    op.drop_table("probe_c")
PY
probe_git add -A
probe_git commit -q -m "Stand C"
commit_c="$(git -C "$kopie" rev-parse HEAD)"
probe_git checkout -q "$commit_a"

schritt "Update auf B"
platz_pruefen
"$kopie/deploy/update.sh" "$commit_b" probe-b
stand_pruefen probe-b "$commit_b" probe_b
erwarten "Tabelle aus B" "$(sql "SELECT to_regclass('probe_erweiterung') IS NOT NULL")" t
schnappschuss b0
vergleichen a b0
begutachten "Probe auf B"
warten_auf_ruhe
schnappschuss b

schritt "Rückfall auf A ohne Sicherung"
"$kopie/deploy/rollback.sh"
stand_pruefen probe-a "$commit_a" probe_b
protokoll="$(probe_compose logs --no-color app 2>&1)"
grep -q "einer neueren Version" <<<"$protokoll" ||
    abbruch "A meldet nicht, dass es auf dem Schema einer neueren Version läuft."
melde "A läuft ohne Migration auf dem Schema von B."
schnappschuss a1
vergleichen b a1
schichten_melden probe-b
abbilder_entfernen probe-b

schritt "Update auf C, das scheitert und zurückfällt"
platz_pruefen
if "$kopie/deploy/update.sh" "$commit_c" probe-c; then
    abbruch "Das Update auf C ist nicht gescheitert."
fi
stand_pruefen probe-a "$commit_a" probe_b
schichten_melden probe-c
abbilder_entfernen probe-c
erwarten "Tabelle aus C" "$(sql "SELECT to_regclass('probe_c') IS NULL")" t
schnappschuss a2
vergleichen a1 a2
sicherung_c="$(datei_wert "$kopie/sicherungen/rueckfall.env" SICHERUNG)"
erwarten "Vermerkte Sicherungen" \
    "$(sql "SELECT count(*) > 0 FROM audit_event WHERE action = 'sicherung.angelegt'")" t

schritt "Wiederherstellung auf leeren Volumes"
probe_compose down --volumes --timeout 5
"$kopie/deploy/restore.sh" "$sicherung_c"
stand_pruefen probe-a "$commit_a" probe_b
anmelden
melde "Anmeldung mit dem Konto aus der Sicherung gelingt."
schnappschuss a3
vergleichen a2 a3

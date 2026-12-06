#!/usr/bin/env bash
# Messpaket. Wiederholt die Validierungsläufe der Messung auf der CPU auf einem Rechner mit
# NVIDIA-GPU, misst Laufzeit, Durchsatz, Speicher der GPU und Kaltstart und schreibt
# docs/validierung/messung-gpu.md mit JSON. Dazu entstehen ein Archiv mit allen Ergebnissen
# und ein Demo-Paket, das `feldblick demo-paket importieren` übernimmt.
#
#   deploy/messpaket/messung.sh [--preis 0,98] [--ohne-demo]
#   deploy/messpaket/messung.sh --simulator      Trockenlauf ohne GPU gegen den Simulator
#
# Jeder Lauf beginnt mit einer leeren Datenbank in einem eigenen Container und räumt am Ende
# Container und Prozesse ab. Modelle, Prüfsatzbilder und Zwischenspeicher bleiben liegen, ein
# zweiter Lauf lädt sie nicht erneut. Die Schritte stehen in deploy/messpaket/README.md.
set -euo pipefail

simulator=nein
ziel=docs/validierung
preis=""
demo=ja
daten="${FELDBLICK_DATEN:-$HOME/feldblick-daten}"
ablage="${FELDBLICK_MESSPAKET:-$HOME/feldblick-messpaket}"
port=8300
llm_url=""
llm_name=""
starts=3

hilfe() {
    sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'
    cat <<'EOF'

Schalter
  --simulator              Analyse-Simulator und Sprachmodell-Simulator statt GPU und Modellen
  --ziel ORDNER            Ordner für messung-gpu.md und JSON, Standard docs/validierung
  --preis EURO             Stundenpreis der GPU für die Kosten je 100 Fotos
  --ohne-demo              Kein Demo-Paket rechnen
  --daten ORDNER           Modelle und Prüfsätze, Standard ~/feldblick-daten
  --ablage ORDNER          Archive und Arbeitsdaten, Standard ~/feldblick-messpaket
  --port NUMMER            Port der Anwendung, die nächsten beiden für Sprachmodell und Datenbank
  --sprachmodell-url URL   OpenAI-kompatibler Endpunkt eines größeren Modells für die Beschreibung
  --sprachmodell-name NAME Name dieses Modells
  --starts ZAHL            Starts des Workers für den Kaltstart, Standard 3
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --simulator) simulator=ja ;;
        --ziel) ziel="$2"; shift ;;
        --preis) preis="${2/,/.}"; shift ;;
        --ohne-demo) demo=nein ;;
        --daten) daten="$2"; shift ;;
        --ablage) ablage="$2"; shift ;;
        --port) port="$2"; shift ;;
        --sprachmodell-url) llm_url="$2"; shift ;;
        --sprachmodell-name) llm_name="$2"; shift ;;
        --starts) starts="$2"; shift ;;
        -h | --hilfe) hilfe; exit 0 ;;
        *) echo "Unbekannter Schalter $1. Hilfe mit --hilfe." >&2; exit 2 ;;
    esac
    shift
done

wurzel="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$wurzel"
if [[ "$simulator" == ja ]]; then art=simulator; else art=gpu; fi
stempel="$(date +%Y%m%d-%H%M%S)"
arbeit="$ablage/$stempel-$art"
mkdir -p "$arbeit/geheim" "$arbeit/laeufe" "$arbeit/bericht" "$daten/pruefsaetze"
chmod 700 "$arbeit/geheim"
exec > >(tee -a "$arbeit/messung.log") 2>&1

llm_port=$((port + 1))
db_port=$((port + 2))
db=feldblick-messung-db
sprachmodell=feldblick-messung-sprachmodell
analyse=feldblick-messung-analyse
modelle=feldblick-messung-modelle
zwischenspeicher=feldblick-messung-zwischenspeicher
abbild_gpu=feldblick-analyse:gpu
# Fest gepinntes Abbild von llama.cpp, dasselbe wie in compose.yml.
abbild_llm=ghcr.io/ggml-org/llama.cpp:server@sha256:11db9939fa0e13f9710791550f6f1b9601ebb9a4c70d63b6aae828d69bb82e6f
gguf=unsloth--Qwen3-4B-Instruct-2507-GGUF/Qwen3-4B-Instruct-2507-Q4_K_M.gguf
umgebung="$arbeit/geheim/umgebung.env"
prozesse=()
ergebnisse=()

schritt() { printf '\n== %s\n' "$*"; }
abbruch() { echo "Abbruch. $*" >&2; exit 1; }
vermerk() { ergebnisse+=("$1"); }
# Die Umgebung mit den Geheimnissen entsteht erst in Schritt 5.
# shellcheck source=/dev/null
mit_umgebung() { (set -a; . "$umgebung"; set +a; exec "$@"); }
# Dienste laufen direkt aus der Umgebung, damit kill den Prozess selbst trifft.
bin="$wurzel/.venv/bin"
feldblick() { mit_umgebung "$bin/feldblick" "$@"; }
# Startet einen Dienst im Hintergrund. Die Unterschale ersetzt sich durch den Dienst, so trägt
# er die gemerkte Prozessnummer und endet beim Aufräumen sicher mit.
im_hintergrund() {
    local protokoll=$1
    shift
    # shellcheck source=/dev/null
    (set -a; . "$umgebung"; set +a; exec "$@") > "$protokoll" 2>&1 &
    prozesse+=($!)
}

aufraeumen() {
    local pid
    for pid in "${prozesse[@]}"; do kill "$pid" 2>/dev/null || true; done
    docker rm -f "$analyse" "$sprachmodell" "$db" >/dev/null 2>&1 || true
}
trap aufraeumen EXIT

warten_auf() {
    # warten_auf BESCHREIBUNG SEKUNDEN BEFEHL...
    local was="$1" frist="$2"
    shift 2
    local ende=$((SECONDS + frist))
    until "$@" >/dev/null 2>&1; do
        ((SECONDS < ende)) || abbruch "$was ist nach $frist Sekunden nicht bereit."
        sleep 1
    done
}

# Der Dienst antwortet überhaupt, auch mit einem Fehlercode.
antwortet() { [[ "$(curl -s -o /dev/null -w '%{http_code}' "$1")" != 000 ]]; }

zufall() { "$bin/python" -c "import secrets; print(secrets.token_urlsafe(32))"; }

echo "Messpaket $stempel, Art $art, Arbeitsordner $arbeit"
if [[ "$simulator" == ja ]]; then
    echo "Simulator-Lauf. Keine Zahl dieses Laufs beschreibt ein Modell oder eine GPU."
fi

schritt "1. Voraussetzungen"
for werkzeug in docker uv curl tar; do
    command -v "$werkzeug" >/dev/null || abbruch "$werkzeug fehlt."
done
if [[ "$simulator" == nein ]]; then
    command -v nvidia-smi >/dev/null || abbruch "nvidia-smi fehlt, der Rechner hat keinen NVIDIA-Treiber."
    nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader
    [[ -n "${HF_TOKEN:-}" ]] || abbruch "HF_TOKEN fehlt. DINOv3 hat einen eingeschränkten Zugang."
fi
for belegt in "$port" "$llm_port" "$db_port"; do
    if antwortet "http://127.0.0.1:$belegt/"; then
        abbruch "Port $belegt ist belegt. Einen anderen wählt --port."
    fi
done
vermerk "Voraussetzungen geprüft"

schritt "2. Python-Umgebung"
uv sync --frozen --all-packages --quiet
vermerk "Python-Umgebung aus uv.lock"

schritt "3. Abbilder"
ca_geheimnis=()
if [[ -n "${CA_BUNDLE:-}" ]]; then
    ca_geheimnis=(--secret "id=ca_bundle,src=$CA_BUNDLE")
fi
docker image inspect feldblick-db:16 >/dev/null 2>&1 || docker build -t feldblick-db:16 deploy/db
if [[ "$simulator" == nein ]]; then
    docker build "${ca_geheimnis[@]}" --build-arg VARIANTE=cu128 \
        --build-arg COMMIT="$(git rev-parse --short HEAD)" \
        -f deploy/analyse/Dockerfile -t "$abbild_gpu" .
    docker run --rm --gpus all --entrypoint python "$abbild_gpu" -c \
        "import sys, torch; print(torch.cuda.get_device_name(0)); sys.exit(0 if torch.cuda.is_available() else 1)" \
        || abbruch "PyTorch im Abbild sieht keine GPU."
    vermerk "Abbild $abbild_gpu gebaut, CUDA verfügbar"
else
    vermerk "Kein Abbild für die GPU im Simulator-Lauf"
fi

schritt "4. Modelle"
if [[ "$simulator" == nein ]]; then
    # Der Dienst laden prüft jede Datei gegen die Prüfsumme aus deploy/modelle.lock.
    docker run --rm --env HF_TOKEN --volume "$modelle:/modelle" "$abbild_gpu" laden
    vermerk "Modelle geladen und gegen deploy/modelle.lock geprüft"
else
    vermerk "Keine Modelle im Simulator-Lauf"
fi

schritt "5. Datenbank und Geheimnisse"
docker rm -f "$db" >/dev/null 2>&1 || true
db_passwort="$(zufall)"
worker_token="fbw_$(zufall)"
printf '%s' "$worker_token" > "$arbeit/geheim/worker_token"
chmod 644 "$arbeit/geheim/worker_token"
token_hash="$(printf '%s' "$worker_token" | sha256sum | cut -d' ' -f1)"
printf 'POSTGRES_PASSWORD=%s\n' "$db_passwort" > "$arbeit/geheim/db.env"
if [[ -n "$llm_url" ]]; then
    llm_basis="$llm_url"
    llm_modell="${llm_name:?--sprachmodell-name fehlt}"
elif [[ "$simulator" == ja ]]; then
    llm_basis="http://127.0.0.1:$llm_port/v1"
    llm_modell=simulator
else
    llm_basis="http://127.0.0.1:$llm_port/v1"
    llm_modell=qwen3-4b-instruct-2507
fi
{
    echo "APP_URL=http://127.0.0.1:$port"
    echo "DATABASE_URL=postgresql://feldblick:$db_passwort@127.0.0.1:$db_port/feldblick"
    echo "SESSION_SECRET=$(zufall)"
    echo "WORKER_TOKENS=$token_hash"
    echo "DATA_DIR=$arbeit/daten"
    echo "PRUEFSAETZE_DIR=$daten/pruefsaetze"
    echo "LLM_BASE_URL=$llm_basis"
    echo "LLM_MODEL=$llm_modell"
    echo "LLM_CONTEXT_TOKENS=8192"
    echo "LLM_TIMEOUT_SECONDS=600"
    echo "ANALYSIS_PATHWAYS_FILE=config/analysewege.yaml"
    echo "OBJECT_SETS_FILE=config/objekte.yaml"
    echo "GPU_PROVIDER=none"
} > "$umgebung"
chmod 600 "$umgebung" "$arbeit/geheim/db.env"
docker run -d --name "$db" --env-file "$arbeit/geheim/db.env" \
    --env POSTGRES_USER=feldblick --env POSTGRES_DB=feldblick \
    --publish "127.0.0.1:$db_port:5432" --shm-size 256m feldblick-db:16 >/dev/null
warten_auf "Die Datenbank" 120 docker exec "$db" pg_isready -U feldblick -d feldblick -h 127.0.0.1
sleep 2
feldblick db migrieren
vermerk "Leere Datenbank, migriert"

schritt "6. Prüfsätze und Kandidatenliste"
feldblick pruefsaetze holen --alle --daten "$daten/pruefsaetze"
for satz in daten/pruefsaetze/*/manifest.json; do
    feldblick pruefsaetze laden "$satz"
done
feldblick kandidaten laden daten/kandidaten/gefaesspflanzen-de
vermerk "Prüfsätze nach Manifest geladen und geprüft"

schritt "7. Anwendung, App-Worker und Sprachmodell"
im_hintergrund "$arbeit/server.log" "$bin/feldblick" server --port "$port"
warten_auf "Die Anwendung" 120 curl -sf "http://127.0.0.1:$port/health/ready"
im_hintergrund "$arbeit/app-worker.log" "$bin/python" -m feldblick.worker
if [[ -n "$llm_url" ]]; then
    vermerk "Beschreibung mit $llm_name über $llm_url"
elif [[ "$simulator" == ja ]]; then
    "$bin/uvicorn" llm_simulator.server:app --host 127.0.0.1 \
        --port "$llm_port" > "$arbeit/sprachmodell.log" 2>&1 &
    prozesse+=($!)
    warten_auf "Der Sprachmodell-Simulator" 60 antwortet "http://127.0.0.1:$llm_port/v1"
    vermerk "Beschreibung gegen den Sprachmodell-Simulator"
else
    docker rm -f "$sprachmodell" >/dev/null 2>&1 || true
    docker run -d --name "$sprachmodell" --read-only --tmpfs /tmp --user 65534:65534 \
        --volume "$modelle:/modelle:ro" --publish "127.0.0.1:$llm_port:8080" "$abbild_llm" \
        --model "/modelle/$gguf" --alias qwen3-4b-instruct-2507 --ctx-size 8192 \
        --parallel 1 --jinja --host 0.0.0.0 --port 8080 >/dev/null
    warten_auf "Das Sprachmodell" 300 curl -sf "http://127.0.0.1:$llm_port/health"
    vermerk "Beschreibung mit Qwen3-4B-Instruct auf der CPU"
fi

schritt "8. Analyse-Worker und Kaltstart"
kaltstarts=()
gpu_log=()
if [[ "$simulator" == nein ]]; then
    nvidia-smi --query-gpu=timestamp,memory.used,memory.total --format=csv,noheader,nounits \
        -l 1 > "$arbeit/bericht/gpu-speicher.csv" &
    prozesse+=($!)
    gpu_log=(--gpu-log "$arbeit/bericht/gpu-speicher.csv")
fi
for ((start = 1; start <= starts; start++)); do
    beginn=$(date +%s.%N)
    if [[ "$simulator" == ja ]]; then
        FELDBLICK_URL="http://127.0.0.1:$port" WORKER_TOKEN="$worker_token" \
            SIM_WORKER_ID=messung-simulator SIM_QUEUES=CPU,GPU SIM_KALTSTART_SEKUNDEN=1 \
            "$bin/python" -m analyse_simulator > "$arbeit/analyse.log" 2>&1 &
        worker_pid=$!
        warten_auf "Der Analyse-Simulator" 120 grep -q simulator_bereit "$arbeit/analyse.log"
    else
        docker rm -f "$analyse" >/dev/null 2>&1 || true
        docker run -d --name "$analyse" --gpus all --network host --read-only --tmpfs /tmp \
            --env FELDBLICK_URL="http://127.0.0.1:$port" --env WORKER_ID=messung-gpu \
            --env ANALYSE_GERAET=cuda --env ANALYSE_QUEUES=CPU,GPU \
            --env WORKER_TOKEN_FILE=/geheim/worker_token \
            --volume "$arbeit/geheim/worker_token:/geheim/worker_token:ro" \
            --volume "$modelle:/modelle:ro" --volume "$zwischenspeicher:/zwischenspeicher" \
            "$abbild_gpu" worker >/dev/null
        warten_auf "Der Analyse-Worker" 600 sh -c "docker logs $analyse 2>&1 | grep -q worker_bereit"
    fi
    dauer=$(awk -v a="$beginn" -v b="$(date +%s.%N)" 'BEGIN { printf "%.1f", b - a }')
    kaltstarts+=(--kaltstart "$dauer")
    echo "Start $start bis zur Bereitschaft $dauer s"
    if ((start < starts)); then
        if [[ "$simulator" == ja ]]; then kill "$worker_pid"; wait "$worker_pid" || true; fi
        if [[ "$simulator" == nein ]]; then docker stop "$analyse" >/dev/null; fi
    fi
done
if [[ "$simulator" == ja ]]; then
    prozesse+=("$worker_pid")
    docker_logs_analyse() { cat "$arbeit/analyse.log"; }
else
    docker_logs_analyse() { docker logs "$analyse" 2>&1; }
fi
vermerk "$starts Starts des Workers gemessen"

schritt "9. Validierungsläufe"
# Ablauf, Prüfsatz und Konfiguration wie bei der Messung auf der CPU, dazu die volle Qualität
# der Strukturanalyse auf allen Bildern.
laeufe=(
    "bildzuordnung aufnahmearten standard"
    "kronen baumkronen-neon standard"
    "blueten blueten-ewd standard"
    "struktur blueten-ewd standard"
    "struktur blueten-ewd gpu-struktur-voll"
    "artbestimmung pflanzen-de-2026 standard"
    "beschreibung belegpakete standard"
)
schalter=()
if [[ "$simulator" == ja ]]; then schalter=(--simulator); fi
fehlgeschlagen=0
for lauf in "${laeufe[@]}"; do
    read -r ablauf satz konfig <<< "$lauf"
    echo "Lauf $ablauf auf $satz mit $konfig"
    if feldblick validierung run --pruefsatz "$satz" --ablauf "$ablauf" \
        --konfig "config/validierung/$konfig.yaml" --warten "${schalter[@]}" \
        --bericht "$arbeit/laeufe/$ablauf-$konfig"; then
        vermerk "Lauf $ablauf auf $satz mit $konfig beendet"
    else
        fehlgeschlagen=$((fehlgeschlagen + 1))
        vermerk "Lauf $ablauf auf $satz mit $konfig FEHLGESCHLAGEN"
    fi
done

schritt "10. Demo-Paket"
paket=""
if [[ "$demo" == ja ]]; then
    feldblick demo einrichten --fotos "$daten/demo-fotos" --zugaenge "$arbeit/geheim/demo-zugaenge"
    echo "Warte, bis die Worker alle Demofotos gerechnet haben."
    ende=$((SECONDS + 6 * 3600))
    while :; do
        offen=$(docker exec "$db" psql -U feldblick -d feldblick -Atc \
            "select count(*) from job where status in ('QUEUED', 'RUNNING')")
        [[ "$offen" == 0 ]] && break
        ((SECONDS < ende)) || abbruch "Die Demo ist nach sechs Stunden nicht fertig gerechnet."
        echo "$(date +%H:%M) noch $offen Aufträge"
        sleep 60
    done
    feldblick demo paket --ziel "$arbeit/demo-paket"
    paket="$ablage/demo-paket-$stempel-$art.tar.gz"
    tar -czf "$paket" -C "$arbeit" demo-paket
    vermerk "Demo-Paket $paket"
else
    vermerk "Kein Demo-Paket, Schalter --ohne-demo"
fi

schritt "11. Bericht"
bericht_schalter=("${gpu_log[@]}" "${kaltstarts[@]}")
if [[ -n "$preis" ]]; then bericht_schalter+=(--preis "$preis"); fi
feldblick validierung messung --ziel "$arbeit/bericht" "${schalter[@]}" "${bericht_schalter[@]}"
mkdir -p "$ziel"
cp "$arbeit"/bericht/messung-gpu*.md "$arbeit"/bericht/messung-gpu*.json "$ziel"/
docker_logs_analyse > "$arbeit/analyse-worker.log"
vermerk "Bericht in $ziel"

schritt "12. Archiv"
archiv="$ablage/messpaket-$stempel-$art.tar.gz"
# Der Ordner geheim bleibt draußen.
tar -czf "$archiv" -C "$arbeit" bericht laeufe messung.log server.log app-worker.log \
    analyse-worker.log
vermerk "Archiv $archiv"

schritt "Zusammenfassung"
printf '%s\n' "${ergebnisse[@]}"
if ((fehlgeschlagen > 0)); then
    echo "$fehlgeschlagen Läufe sind fehlgeschlagen, Einzelheiten in $arbeit/messung.log."
    exit 1
fi

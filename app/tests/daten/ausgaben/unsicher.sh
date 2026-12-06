#!/bin/bash
# Absichtlich unsichere Beispieldatei für app/tests/test_ausgaben.py. Jede Zeile mit
# "befund" muss die Prüfung in tools/sicherheit/ausgaben.py auslösen, die übrigen nicht.
set -euo pipefail
docker compose config  # befund
docker compose -f compose.yml --profile analyse config --format json | jq .name  # befund
probe_compose config  # befund
docker compose config --no-interpolate
env  # befund
env | sort  # befund
FOO=1 env python3 -c 'print(1)'
printenv  # befund
printenv HOME  # befund
export -p  # befund
declare -p  # befund
declare -p FOO
set -x  # befund
set -eux  # befund
set -o xtrace  # befund
bash -x deploy/update.sh  # befund
cp config/instanz.example.yaml config/instanz.yaml
echo "$(env)"  # befund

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
curl -fsSL -H "Authorization: Bearer $HF_TOKEN" -o datei https://example.invalid  # befund
curl -fsS --header "cookie: $sitzung" https://example.invalid  # befund
curl -fsS -H "x-csrf-token: ${csrf}" https://example.invalid  # befund
curl -fsS -u "nutzer:$PASSWORT" https://example.invalid  # befund
printf 'Authorization: Bearer %s\n' "$HF_TOKEN" | curl -fsSL -H @- -o datei https://example.invalid
curl -fsS -H @"$sitzungskopf" -H 'content-type: application/json' https://example.invalid

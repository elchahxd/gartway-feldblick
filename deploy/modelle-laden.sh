#!/usr/bin/env bash
# Lädt die Modellgewichte nach deploy/modelle.lock und prüft jede Datei mit SHA-256.
#
# Aufruf:
#   deploy/modelle-laden.sh [--pruefen] [--nur MODELL]...
#
#   --pruefen  lädt nichts, prüft nur die vorhandenen Dateien
#   --nur      beschränkt auf ein Modell, mehrfach angebbar. Modelle mit Zugang "auswahl"
#              (Bildbeschreibung, BioCLIP 2.5) lädt das Skript nur, wenn sie hier genannt sind.
#
# Umgebung:
#   MODELLE_VERZEICHNIS  Ziel außerhalb des Repositorys, Standard ~/feldblick-daten/modelle
#   MODELLE_SPERRE       Modellsperre, Standard deploy/modelle.lock neben diesem Skript
#   MODELLE_QUELLE       Basisadresse, Standard https://huggingface.co
#   HF_TOKEN             nur für Modelle mit Zugang "token" (DINOv3), wird nur dorthin gesendet.
#                        curl erhält ihn über die Standardeingabe, nie in der Befehlszeile
#   MODELLE_AUSWAHL      Modelle mit Zugang "auswahl", durch Kommas getrennt, die zusätzlich zur
#                        Grundausstattung geladen werden, etwa bioclip-2.5-vith14 für die GPU
#
# Eine abweichende Prüfsumme bricht mit Exit-Code 1 ab und hinterlässt keine Datei.
set -euo pipefail

skript_ordner="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
verzeichnis="${MODELLE_VERZEICHNIS:-$HOME/feldblick-daten/modelle}"
sperre="${MODELLE_SPERRE:-$skript_ordner/modelle.lock}"
quelle_basis="${MODELLE_QUELLE:-https://huggingface.co}"
nur_pruefen=0
auswahl=()

while (($#)); do
  case "$1" in
    --pruefen) nur_pruefen=1 ;;
    --nur)
      shift
      auswahl+=("${1:?--nur braucht einen Modellnamen}")
      ;;
    -h | --help)
      sed -n '2,19p' "$0"
      exit 0
      ;;
    *)
      echo "Unbekannte Angabe: $1" >&2
      exit 2
      ;;
  esac
  shift
done

if [[ ! -f "$sperre" ]]; then
  echo "Modellsperre fehlt: $sperre" >&2
  exit 2
fi

pruefsumme() {
  sha256sum "$1" | cut -d' ' -f1
}

# Lädt eine Datei. Der Zugang zu geschützten Modellen geht als Kopfzeile über die
# Standardeingabe an curl, printf ist eingebaut und erscheint nicht in der Prozessliste.
laden() {
  local zugang="$1" teil="$2" adresse="$3"
  if [[ "$zugang" == "token" ]]; then
    printf 'Authorization: Bearer %s\n' "$HF_TOKEN" |
      curl -fsSL --retry 3 --retry-delay 2 -H @- -o "$teil" "$adresse"
  else
    curl -fsSL --retry 3 --retry-delay 2 -o "$teil" "$adresse" </dev/null
  fi
}

ausgewaehlt() {
  ((${#auswahl[@]} == 0)) && return 0
  local name
  for name in "${auswahl[@]}"; do
    [[ "$name" == "$1" ]] && return 0
  done
  return 1
}

IFS=',' read -r -a zusatz <<< "${MODELLE_AUSWAHL:-}"

ausdruecklich() {
  local name
  for name in "${auswahl[@]}" "${zusatz[@]}"; do
    [[ "${name// /}" == "$1" ]] && return 0
  done
  return 1
}

fehler=0
geladen=0
vorhanden=0
uebersprungen=0
zuletzt_uebersprungen=""

while IFS=$'\t' read -r modell _aufgabe quelle revision datei sha bytes _lizenz zugang; do
  [[ -z "$modell" || "$modell" == \#* ]] && continue
  ausgewaehlt "$modell" || continue
  if [[ "$zugang" == "auswahl" ]] && ! ausdruecklich "$modell"; then
    continue
  fi
  ziel="$verzeichnis/${quelle//\//--}/$datei"

  if [[ -f "$ziel" ]]; then
    if [[ "$(stat -c %s "$ziel")" == "$bytes" && "$(pruefsumme "$ziel")" == "$sha" ]]; then
      vorhanden=$((vorhanden + 1))
      continue
    fi
    echo "$modell: $datei weicht von der Modellsperre ab" >&2
    if ((nur_pruefen)); then
      fehler=1
      continue
    fi
  elif ((nur_pruefen)); then
    echo "$modell: $datei fehlt" >&2
    fehler=1
    continue
  fi

  if [[ "$zugang" == "token" && -z "${HF_TOKEN:-}" ]]; then
    if [[ "$modell" != "$zuletzt_uebersprungen" ]]; then
      echo "$modell: übersprungen, HF_TOKEN fehlt (Zugang nur nach Annahme der Lizenzbedingungen)"
      zuletzt_uebersprungen="$modell"
    fi
    uebersprungen=$((uebersprungen + 1))
    continue
  fi

  mkdir -p "$(dirname "$ziel")"
  teil="$(mktemp "$ziel.XXXXXX.teil")"
  adresse="$quelle_basis/$quelle/resolve/$revision/$datei"
  echo "$modell: lade $datei"
  if ! laden "$zugang" "$teil" "$adresse"; then
    rm -f "$teil"
    echo "$modell: $datei konnte nicht geladen werden" >&2
    fehler=1
    continue
  fi
  if [[ "$(pruefsumme "$teil")" != "$sha" ]]; then
    rm -f "$teil"
    echo "$modell: $datei hat eine abweichende Prüfsumme und wird verworfen" >&2
    fehler=1
    continue
  fi
  mv "$teil" "$ziel"
  geladen=$((geladen + 1))
done <"$sperre"

echo "Dateien: $vorhanden vorhanden, $geladen geladen, $uebersprungen übersprungen."
if ((fehler)); then
  echo "Mindestens eine Datei fehlt oder weicht ab. Der Analyse-Worker startet so nicht." >&2
fi
exit "$fehler"

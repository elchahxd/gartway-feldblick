#!/usr/bin/env bash
# Aktualisiert eine Instanz auf einen anderen Quellstand und fällt bei einem Fehlschlag zurück.
#
# Aufruf:
#   deploy/update.sh REF [VERSION]
#
# REF ist ein Tag, ein Zweig oder ein Commit, den git schon kennt, etwa v0.2.0 nach
# git fetch --tags. VERSION ist die Version für die Namen der Abbilder, ohne Angabe REF ohne
# das führende v, wenn REF so aussieht wie v0.2.0.
#
# Ablauf
#   1. Der Quellstand hat keine lokalen Änderungen, die Instanz läuft, kein Auftrag läuft.
#   2. deploy/backup.sh sichert nach sicherungen/<Zeitpunkt>-vor-<VERSION>.
#   3. Voriger Commit, vorige Version, Sicherung und laufende Profile kommen nach
#      sicherungen/rueckfall.env.
#   4. git checkout REF, FELDBLICK_VERSION und FELDBLICK_COMMIT in .env.
#   5. Compose baut die neuen Abbilder und startet alle Dienste. Die Anwendung migriert beim
#      Start. Bereit ist die Instanz, wenn alle Dienste gesund sind und feldblick pruefen
#      keine neue Lücke meldet.
#   6. Scheitert Schritt 4 oder 5, fällt das Skript mit der Sicherung aus Schritt 2 auf den
#      vorigen Stand zurück und endet mit Code 1.
#
# Die Abbilder der vorigen Version bleiben erhalten. deploy/rollback.sh kehrt später zu ihr
# zurück. Ein neuer Commit unter der Version, die schon läuft, würde ihre Abbilder überschreiben.
# Das Skript lehnt ihn deshalb ab und verlangt eine eigene Version.
# shellcheck source=gemeinsam.sh
source "$(dirname "${BASH_SOURCE[0]}")/gemeinsam.sh"

# Der ganze Ablauf steht in einer Funktion, die bash vollständig liest, bevor sie beginnt.
# git checkout ersetzt diese Datei, während sie läuft.
main() {
    case "${1:-}" in
        -h | --hilfe)
            hilfe
            exit 0
            ;;
        -* | "")
            echo "Aufruf deploy/update.sh REF [VERSION]" >&2
            exit 2
            ;;
    esac
    if (($# > 2)); then
        echo "Aufruf deploy/update.sh REF [VERSION]" >&2
        exit 2
    fi
    local ref="$1" version="${2:-}"
    if [[ -z "$version" ]]; then
        [[ "$ref" =~ ^v[0-9] ]] || {
            echo "Für $ref lässt sich keine Version ableiten. Aufruf deploy/update.sh REF VERSION" >&2
            exit 2
        }
        version="${ref#v}"
    fi
    [[ "$version" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || {
        echo "Die Version $version taugt nicht als Name eines Abbilds." >&2
        exit 2
    }

    cd "$wurzel"
    git rev-parse --git-dir >/dev/null 2>&1 || abbruch "$wurzel ist kein git-Arbeitsbaum."
    arbeitsbaum_sauber || abbruch "Der Quellstand hat lokale Änderungen. Erst committen oder verwerfen."
    local ziel_commit voriger_commit voriger_ref vorige_version
    ziel_commit="$(git rev-parse --verify --quiet "$ref^{commit}")" ||
        abbruch "git kennt $ref nicht. Vorher git fetch --tags ausführen."
    voriger_commit="$(git rev-parse HEAD)"
    voriger_ref="$(git symbolic-ref --quiet --short HEAD || echo "$voriger_commit")"
    vorige_version="$(aktuelle_version)"
    if [[ "$version" == "$vorige_version" ]]; then
        [[ "$ziel_commit" != "$voriger_commit" ]] ||
            abbruch "Die Instanz steht schon auf $ref mit Version $version."
        # Compose baute sonst neue Abbilder unter dem Namen der laufenden Version, und der
        # Rückfall fände nur noch den neuen Code.
        abbruch "Version $version läuft schon mit einem anderen Commit. Für den Rückfall bleiben die Abbilder jeder Version erhalten, der neue Stand braucht deshalb eine eigene Version, etwa deploy/update.sh $ref $version-1."
    fi

    local laufend profile laufende_auftraege pruefen_vorher=0
    laufend="$(laufende_dienste)"
    grep -qx app <<<"$laufend" || abbruch "Die Anwendung läuft nicht. Ein Update setzt eine laufende Instanz voraus."
    profile="$(laufende_profile "$laufend")"
    laufende_auftraege="$(compose exec -T db psql -U feldblick -d feldblick -tAc \
        "SELECT count(*) FROM job WHERE status = 'RUNNING'")"
    ((laufende_auftraege == 0)) ||
        abbruch "$laufende_auftraege Aufträge laufen. Warten, bis die Seite Betrieb keine laufenden Aufträge zeigt."
    compose exec -T app feldblick pruefen >/dev/null 2>&1 || pruefen_vorher=$?

    local sicherung
    sicherung="$wurzel/sicherungen/$(date +%Y-%m-%d_%H%M%S)-vor-$version"
    "$wurzel/deploy/backup.sh" "$sicherung" || abbruch "Die Sicherung ist gescheitert, das Update beginnt nicht."
    (
        umask 077
        cat >"$rueckfall_datei" <<EOF
VORIGER_REF=$voriger_ref
VORIGER_COMMIT=$voriger_commit
VORIGE_VERSION=$vorige_version
SICHERUNG=$sicherung
PROFILE=$profile
NEUE_VERSION=$version
NEUER_COMMIT=$ziel_commit
ZEIT=$(date -Iseconds)
EOF
    )
    melde "Rückfallstand in $rueckfall_datei."

    melde "Update von $vorige_version auf $version, Commit ${ziel_commit:0:12}."
    if git checkout --quiet "$ref" && bereit "$version" "$profile" "$pruefen_vorher"; then
        melde "Version $version läuft, Schema $(schema_fassung). Zurück geht es mit deploy/rollback.sh."
        melde "Den Bau-Zwischenspeicher gibt docker builder prune frei, die Abbilder bleiben."
        return 0
    fi
    melde "Das Update auf $version ist gescheitert. Rückfall auf $vorige_version mit der Sicherung."
    compose logs --no-color --tail 20 app >&2 || true
    rueckfall 1
    return 1
}

# Baut, startet und prüft den neuen Stand.
bereit() {
    local version="$1" profile="$2" pruefen_vorher="$3"
    env_setzen FELDBLICK_VERSION "$version"
    env_setzen FELDBLICK_COMMIT "$(git rev-parse --short HEAD)"
    starten "$profile" --build || return 1
    if ((pruefen_vorher == 0)); then
        compose exec -T app feldblick pruefen >&2 || return 1
    else
        pruefen_melden
    fi
}

main "$@"; exit

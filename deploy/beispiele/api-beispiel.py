#!/usr/bin/env python3
"""Beispiel für die Schnittstelle von Feldblick, nur mit der Python-Standardbibliothek.

Das Skript lädt ein Foto mit Idempotenzschlüssel hoch, fordert eine Artbestimmung an, fragt den
Auftrag mit ETag ab und gibt Kandidaten und Vorhersagemenge aus. Mit `--export` stößt es
zusätzlich einen CSV-Export des Projekts an und lädt ihn herunter.

Der API-Schlüssel kommt aus der Umgebungsvariable `FELDBLICK_SCHLUESSEL`. Er braucht die Rechte
`lesen` und `auftraege` für das Projekt. Ein Export braucht zusätzlich die Rolle Projektleitung.

    FELDBLICK_SCHLUESSEL=fbk_... python3 api-beispiel.py \\
        --basis https://feldblick.example.org --projekt <Projekt-ID> wiese.jpg

Ein zweiter Aufruf mit demselben Foto innerhalb von 24 Stunden lädt es nicht erneut hoch,
weil der Idempotenzschlüssel aus dem Inhalt der Datei entsteht.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

FERTIG = {"SUCCEEDED", "FAILED", "CANCELLED"}


class Schnittstelle:
    def __init__(self, basis: str, schluessel: str) -> None:
        if not basis.startswith(("https://", "http://")):
            raise SystemExit("Die Adresse muss mit https:// oder http:// beginnen.")
        self.basis = basis.rstrip("/")
        self.schluessel = schluessel

    def anfrage(
        self,
        methode: str,
        pfad: str,
        *,
        inhalt: bytes | None = None,
        kopf: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        """Sendet eine Anfrage und liefert Status, Kopfzeilen und Inhalt, auch bei Fehlern."""
        zeilen = {"X-API-Key": self.schluessel, "Accept": "application/json", **(kopf or {})}
        # Das Schema ist in __init__ auf HTTP und HTTPS begrenzt.
        anfrage = urllib.request.Request(  # noqa: S310
            self.basis + pfad, data=inhalt, headers=zeilen, method=methode
        )
        try:
            with urllib.request.urlopen(anfrage, timeout=60) as antwort:  # noqa: S310
                return antwort.status, dict(antwort.headers.items()), antwort.read()
        except urllib.error.HTTPError as fehler:
            return fehler.code, dict(fehler.headers.items()), fehler.read()

    def json(
        self, methode: str, pfad: str, *, daten: Any = None, kopf: dict[str, str] | None = None
    ) -> Any:
        inhalt = None if daten is None else json.dumps(daten).encode()
        zeilen = dict(kopf or {})
        if inhalt is not None:
            zeilen["Content-Type"] = "application/json"
        status, _, antwort = self.anfrage(methode, pfad, inhalt=inhalt, kopf=zeilen)
        return pruefen(status, antwort)


def pruefen(status: int, antwort: bytes) -> Any:
    """Bricht mit der Meldung der Anwendung ab, wenn der Status kein Erfolg ist."""
    daten = json.loads(antwort) if antwort else None
    if status >= 400:
        fehler = (daten or {}).get("error", {})
        meldung = fehler.get("message", {}).get("de", "")
        raise SystemExit(f"Fehler {status} {fehler.get('code', '')}. {meldung}".strip())
    return daten


def mehrteilig(feld: str, pfad: Path) -> tuple[bytes, str]:
    """Baut einen Inhalt `multipart/form-data` mit einer Datei."""
    grenze = uuid.uuid4().hex
    art = mimetypes.guess_type(pfad.name)[0] or "application/octet-stream"
    kopf = (
        f"--{grenze}\r\n"
        f'Content-Disposition: form-data; name="{feld}"; filename="{pfad.name}"\r\n'
        f"Content-Type: {art}\r\n\r\n"
    ).encode()
    inhalt = kopf + pfad.read_bytes() + f"\r\n--{grenze}--\r\n".encode()
    return inhalt, f"multipart/form-data; boundary={grenze}"


def hochladen(api: Schnittstelle, projekt: str, foto: Path) -> str:
    schluessel = "foto-" + hashlib.sha256(foto.read_bytes()).hexdigest()[:40]
    inhalt, art = mehrteilig("files", foto)
    status, kopf, antwort = api.anfrage(
        "POST",
        f"/api/v1/projects/{projekt}/photos",
        inhalt=inhalt,
        kopf={"Content-Type": art, "Idempotency-Key": schluessel},
    )
    ergebnis = pruefen(status, antwort)["results"][0]
    wiederholt = kopf.get("idempotent-replayed") == "true"
    print(f"Hochgeladen: {ergebnis['status']}{' (gespeicherte Antwort)' if wiederholt else ''}")
    kennung = ergebnis.get("photo_id") or ergebnis.get("duplicate_of")
    if not kennung:
        raise SystemExit(f"Foto abgelehnt: {ergebnis.get('message', {}).get('de', '')}")
    return str(kennung)


def warten(api: Schnittstelle, auftrag: str, wartezeit: float) -> dict[str, Any]:
    """Fragt den Auftrag mit ETag ab. Unveränderte Antworten kommen als 304 ohne Inhalt."""
    etag: str | None = None
    stand: dict[str, Any] = {}
    ende = time.monotonic() + wartezeit
    pause = 1.0
    while time.monotonic() < ende:
        kopf = {"If-None-Match": etag} if etag else {}
        status, zeilen, antwort = api.anfrage("GET", f"/api/v1/jobs/{auftrag}", kopf=kopf)
        if status != 304:
            stand = pruefen(status, antwort)
            etag = zeilen.get("etag") or zeilen.get("ETag")
            fortschritt = stand.get("progress")
            anteil = f", {fortschritt:.0%}" if isinstance(fortschritt, float) else ""
            print(f"Auftrag {stand['status']} ({stand['phase']}{anteil})")
        if stand.get("status") in FERTIG:
            return stand
        time.sleep(pause)
        pause = min(pause * 1.5, 10.0)
    raise SystemExit("Der Auftrag ist in der Wartezeit nicht fertig geworden.")


def kandidat(eintrag: dict[str, Any]) -> str:
    name = eintrag.get("name_de") or ""
    zusatz = f" ({name})" if name else ""
    return f"{eintrag['scientific_name']}{zusatz} {eintrag['probability']:.1%}"


def arten(api: Schnittstelle, foto: str, wartezeit: float) -> None:
    angefordert = api.json(
        "POST", f"/api/v1/photos/{foto}/species", daten={}, kopf={"Idempotency-Key": f"art-{foto}"}
    )
    stand = warten(api, angefordert["job_id"], wartezeit)
    if stand["status"] != "SUCCEEDED":
        raise SystemExit(f"Artbestimmung endete mit {stand['status']} ({stand.get('error_class')})")
    vorschlaege = api.json("GET", f"/api/v1/photos/{foto}/species")
    if not vorschlaege:
        print("Keine Artvorschläge.")
        return
    vorschlag = vorschlaege[0]
    print(f"Modell {vorschlag['model']} in Revision {vorschlag['model_revision']}")
    stand = "kalibriert" if vorschlag["calibrated"] else "noch nicht kalibriert"
    print(f"Automatischer Vorschlag, {stand}")
    for eintrag in vorschlag["candidates"][:5]:
        print(f"  Kandidat {kandidat(eintrag)}")
    namen = [e["scientific_name"] for e in vorschlag["prediction_set"]]
    menge = ", ".join(namen[:6]) + (f" und {len(namen) - 6} weitere" if len(namen) > 6 else "")
    stufe = f"{vorschlag['set_level']:.0%}"
    print(f"Vorhersagemenge zu {stufe} mit {len(namen)} Taxa: {menge or 'leer'}")
    print(vorschlag["set_sentence"]["de"])
    if vorschlag["needs_review"]:
        print("Zur Begutachtung vorgemerkt: " + ", ".join(vorschlag["review_reasons"]))


def exportieren(api: Schnittstelle, projekt: str, ziel: Path, wartezeit: float) -> None:
    export = api.json(
        "POST", f"/api/v1/projects/{projekt}/exports", daten={"format": "csv", "language": "de"}
    )
    ende = time.monotonic() + wartezeit
    while export["status"] not in FERTIG and time.monotonic() < ende:
        time.sleep(1.0)
        export = api.json("GET", f"/api/v1/exports/{export['id']}")
    if export["status"] != "SUCCEEDED":
        raise SystemExit(f"Export endete mit {export['status']}")
    status, _, inhalt = api.anfrage("GET", f"/api/v1/exports/{export['id']}/file")
    if status != 200:
        pruefen(status, inhalt)
    if hashlib.sha256(inhalt).hexdigest() != export["sha256"]:
        raise SystemExit("Die Prüfsumme des Exports stimmt nicht.")
    ziel.write_bytes(inhalt)
    print(f"Export gespeichert in {ziel} ({len(inhalt)} Bytes, Prüfsumme stimmt)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("foto", type=Path, help="JPEG, PNG oder TIFF")
    parser.add_argument("--projekt", required=True, help="Kennung des Projekts")
    parser.add_argument(
        "--basis",
        default=os.environ.get("FELDBLICK_BASIS", "http://127.0.0.1:8000"),
        help="Adresse der Instanz",
    )
    parser.add_argument("--wartezeit", type=float, default=600.0, help="Sekunden je Auftrag")
    parser.add_argument("--export", type=Path, help="CSV-Export des Projekts hierhin speichern")
    argumente = parser.parse_args()
    schluessel = os.environ.get("FELDBLICK_SCHLUESSEL", "")
    if not schluessel:
        raise SystemExit("Bitte FELDBLICK_SCHLUESSEL mit einem API-Schlüssel setzen.")
    if not argumente.foto.is_file():
        raise SystemExit(f"Datei nicht gefunden: {argumente.foto}")
    api = Schnittstelle(argumente.basis, schluessel)
    foto = hochladen(api, argumente.projekt, argumente.foto)
    print(f"Foto {foto}")
    arten(api, foto, argumente.wartezeit)
    if argumente.export:
        exportieren(api, argumente.projekt, argumente.export, argumente.wartezeit)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)

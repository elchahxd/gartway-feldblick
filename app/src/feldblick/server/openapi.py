"""OpenAPI-Beschreibung der Schnittstelle unter `/api/v1/openapi.json`.

FastAPI erzeugt die Pfade und Schemata. Diese Datei ergänzt Anmeldung, Rechte je Operation,
die einheitliche Fehlerstruktur, bedingte Abfragen, Idempotenz und die Beschreibung der
Bereiche. Das Worker-Protokoll unter `/api/intern/` gehört nicht zur öffentlichen Beschreibung.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.routing import APIRoute

from feldblick import __version__
from feldblick.auth.sessions import COOKIE_NAME
from feldblick.server.deps import Access, rule_of

DESCRIPTION = """
Feldblick wertet Fotos aus Biodiversitätserhebungen aus. Die Schnittstelle bietet alles, was die
Oberfläche nutzt. Für Programme gedacht sind vor allem Projekte und Erhebungen, Fotos,
Analysen, Aufträge, Ergebnisse, Belege, Exporte und Webhooks.

Alle Ergebnisse der Analysen sind automatisch erstellte Vorschläge. Wahrscheinlichkeiten sind
kalibriert, Vorhersagemengen und Intervalle nennen die Unsicherheit, und jedes Ergebnis nennt
Modell, Revision und Codeversion.

## Anmeldung

Programme melden sich mit einem API-Schlüssel an, entweder in der Kopfzeile `X-API-Key` oder als
`Authorization: Bearer fbk_…`. Einen Schlüssel legt jede angemeldete Person auf der
Entwicklerseite der Anwendung an. Er gilt für ausgewählte Projekte und trägt die Rechte `lesen`
und `auftraege`. Operationen ohne Schlüsselrecht stehen nur der Oberfläche mit Sitzung offen.

## Grenzen

Jeder Schlüssel hat eine Grenze an Anfragen je Minute. Wer sie überschreitet, erhält 429 mit
`Retry-After` in Sekunden. Zusätzlich gilt eine Grenze je Adresse für alle Anfragen.

## Seitenweise Ausgabe

Listen nehmen `limit` und `offset`. Die Antwort nennt die Gesamtzahl in `X-Total-Count` und die
nächste Seite in `Link` mit `rel="next"`.

## Bedingte Abfragen

Jede GET-Antwort mit JSON trägt ein `ETag`. Mit demselben Wert in `If-None-Match` antwortet der
Server mit 304 ohne Inhalt, solange sich nichts geändert hat.

## Idempotenz

Schreibende Anfragen nehmen die Kopfzeile `Idempotency-Key` mit bis zu 200 Zeichen. Eine
Wiederholung mit gleichem Schlüssel und gleichem Inhalt liefert die erste Antwort erneut, mit
`Idempotent-Replayed: true`, sofern Anmeldung und Rechte weiter gelten. Ein anderer Inhalt ergibt
422, eine noch laufende Bearbeitung 409 mit `idempotenz_laeuft`. Enthielt die erste Antwort ein
Geheimnis, das nur einmal erscheint, ergibt die Wiederholung 409 mit `idempotenz_geheimnis` und
der angelegten Ressource ohne Geheimnis unter `resource`. Bei `multipart/form-data` und bei
Routen, die keinen Inhalt lesen, zählen nur Methode und Pfad. Schlüssel gelten 24 Stunden.

## Aufträge

Analysen laufen als Aufträge. Eine Anforderung antwortet sofort mit dem Auftrag, sein Status
steht unter `GET /api/v1/jobs/{job_id}`. Webhooks melden fertige Aufträge, ohne dass ein
Programm fragen muss.

## Fehler

Fehler antworten immer mit `{"error": {"code", "message": {"de", "en"}, "request_id", "fields"}}`.
`code` ist stabil und für Programme gedacht, `message` für Menschen. `fields` nennt bei 422 die
betroffenen Felder.

## Webhooks

Ein Webhook meldet fertige, gescheiterte und abgebrochene Aufträge eines Projekts per POST an
eine HTTPS-Adresse auf einem freigegebenen Host. Die Kopfzeile `Feldblick-Signature` trägt
`t=<Unixzeit>,v1=<HMAC-SHA256>` über `<t>.<Inhalt>` mit dem Geheimnis des Webhooks. Empfänger
prüfen die Signatur und weisen Nachrichten ab, die älter als fünf Minuten sind. Der Inhalt
nennt nur Kennungen, Art und Status, nie Orte oder Fotos.
""".strip()

TAGS = [
    ("Projekte", "Projekte, in denen Erhebungen, Fotos und Mitglieder liegen."),
    ("Erhebungen", "Erhebungen mit Gebiet, Methode und Probeflächen."),
    ("Fotos", "Hochladen einzeln oder als ZIP, Angaben und Bildpyramide."),
    ("Aufträge", "Status, Fortschritt und Abbruch der Aufträge."),
    ("Artbestimmung", "Artkandidaten mit kalibrierter Wahrscheinlichkeit und Vorhersagemenge."),
    ("Zählung", "Erkannte Blüten und andere Objekte mit Intervall und Dichte."),
    ("Baumkronen", "Kronen in Luftbildern."),
    ("Strukturanalyse", "Merkmalskarten, Cluster und Flächenanteile."),
    ("Zusammensetzung", "Deckung der Vegetation je Probefläche und Erhebung."),
    ("Dichte", "Dichte und Hochrechnung mit Intervall und Annahmen."),
    ("Lebensraum", "Landbedeckung und Schutzgebiete am Fundort."),
    ("Taxa", "Steckbriefe aus GBIF, GloBI und EoL mit Herkunft."),
    ("Belege", "Belege mit Quelle, Abrufzeit und Prüfsumme."),
    ("Beschreibung", "Ökologische Beschreibung, deren Sätze Belege tragen."),
    ("Berichte", "Berichte als PDF mit Herkunft und Nutzungsrecht, Abschnitte und hybride Suche."),
    ("Auswertung", "Artenliste und Auswertung je Erhebung."),
    ("Begutachtung", "Prüfliste und Entscheidungen der Fachleute."),
    ("Export", "CSV, GeoJSON und Darwin Core Archive."),
    ("Freigabe", "Öffentliche Leseansicht einer Erhebung mit verallgemeinerten Orten."),
    ("Qualität", "Prüfsätze, Validierungsläufe, Reifegrad und Dokumente der Validierung."),
    ("Webhooks", "Benachrichtigung über fertige Aufträge mit Signatur."),
    ("Schlüssel", "Eigene API-Schlüssel."),
    ("Anmeldung", "Anmeldung der Oberfläche."),
    ("Oberfläche", "Angaben für die Oberfläche."),
    ("Betrieb", "GPU, Warteschlange, Dienste und Systemstatus für die Administration."),
    ("Verwaltung", "Einstellungen, Konten und Protokoll für die Administration."),
]

ERROR_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["error"],
    "properties": {
        "error": {
            "type": "object",
            "required": ["code", "message"],
            "properties": {
                "code": {"type": "string", "description": "Stabiler Code für Programme"},
                "message": {
                    "type": "object",
                    "required": ["de", "en"],
                    "properties": {"de": {"type": "string"}, "en": {"type": "string"}},
                },
                "request_id": {"type": "string"},
                "fields": {"type": "array", "items": {"type": "string"}},
                "resource": {
                    "type": "object",
                    "description": "Angelegte Ressource ohne Geheimnis (`idempotenz_geheimnis`)",
                },
            },
        }
    },
}

ERRORS = {
    "400": "Anfrage nicht lesbar",
    "401": "Nicht angemeldet oder Schlüssel ungültig",
    "403": "Rolle, Projekt oder Recht des Schlüssels fehlt",
    "404": "Nicht gefunden",
    "409": "Zustand erlaubt die Aktion nicht",
    "413": "Datei zu groß",
    "422": "Eingabe ungültig, `fields` nennt die Felder",
    "429": "Zu viele Anfragen, `Retry-After` nennt die Wartezeit",
    "503": "Abhängiger Dienst nicht verfügbar",
}

SECURITY_SCHEMES = {
    "schluessel": {
        "type": "apiKey",
        "in": "header",
        "name": "X-API-Key",
        "description": "API-Schlüssel aus der Entwicklerseite.",
    },
    "traeger": {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "fbk_…",
        "description": "Derselbe Schlüssel als Bearer-Token.",
    },
    "sitzung": {
        "type": "apiKey",
        "in": "cookie",
        "name": COOKIE_NAME,
        "description": (
            "Sitzung der Oberfläche. Schreibende Anfragen brauchen zusätzlich X-CSRF-Token."
        ),
    },
}

MUTATING = {"post", "put", "patch", "delete"}

# Projektrouten, die im Modul der Erhebungen liegen, gehören in der Referenz zu den Projekten.
TAG_OVERRIDE = {
    "/api/v1/projects": "Projekte",
    "/api/v1/projects/{project_id}/members": "Projekte",
    "/api/v1/projects/{project_id}/members/{account_id}": "Projekte",
}


def summary_of(route: APIRoute) -> str | None:
    """Erster Satz des Docstrings ohne Punkt als deutscher Kurztitel."""
    text = " ".join((route.endpoint.__doc__ or "").split())
    if not text:
        return None
    first = text.split(". ", 1)[0].rstrip(".")
    return first if len(first) <= 90 else first[:87].rstrip() + "…"


def _error_response(description: str) -> dict[str, Any]:
    return {
        "description": description,
        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Fehler"}}},
    }


def _operation(operation: dict[str, Any], method: str, route: APIRoute) -> None:
    summary = summary_of(route)
    if summary:
        operation["summary"] = summary
    tag = TAG_OVERRIDE.get(route.path_format)
    if tag:
        operation["tags"] = [tag]
    rule = rule_of(route)
    public = rule is None or rule.access in (Access.PUBLIC, Access.SIGNED)
    if public:
        operation["security"] = []
    elif rule is not None and rule.api is not None:
        operation["security"] = [{"schluessel": []}, {"traeger": []}, {"sitzung": []}]
        operation["x-feldblick-recht"] = rule.api.value
    else:
        operation["security"] = [{"sitzung": []}]
    if rule is not None and not public:
        operation["x-feldblick-rolle"] = rule.access.value
    responses = operation.setdefault("responses", {})
    codes = ["400", "404", "413", "422", "429", "503"]
    if not public:
        codes += ["401", "403"]
    if method in MUTATING:
        codes.append("409")
        operation.setdefault("parameters", []).append(
            {
                "name": "Idempotency-Key",
                "in": "header",
                "required": False,
                "description": "Schlüssel für eine einmalige Bearbeitung, siehe Idempotenz.",
                "schema": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 200,
                    "pattern": "^[\\x21-\\x7e]+$",
                },
            }
        )
    for code in codes:
        responses[code] = _error_response(ERRORS[code])
    if method == "get":
        responses["304"] = {"description": "Unverändert seit dem ETag in If-None-Match"}


def documented(routes: Iterable[APIRoute]) -> list[APIRoute]:
    """Routen der öffentlichen Beschreibung, ohne Worker-Protokoll und ohne eigene Seiten."""
    return [r for r in routes if not r.path.startswith("/api/intern/") and r.include_in_schema]


def build(all_routes: Iterable[APIRoute]) -> dict[str, Any]:
    routes = documented(all_routes)
    schema = get_openapi(
        title="Feldblick",
        version=__version__,
        openapi_version="3.1.0",
        summary="Auswertung von Fotos aus Biodiversitätserhebungen",
        description=DESCRIPTION,
        routes=routes,
        tags=[{"name": name, "description": text} for name, text in TAGS],
        servers=[{"url": "/", "description": "Diese Instanz"}],
        license_info={"name": "Apache-2.0", "identifier": "Apache-2.0"},
    )
    components = schema.setdefault("components", {})
    components.setdefault("schemas", {})["Fehler"] = ERROR_SCHEMA
    components["schemas"].pop("HTTPValidationError", None)
    components["schemas"].pop("ValidationError", None)
    components["securitySchemes"] = SECURITY_SCHEMES
    by_key = {(m.lower(), r.path_format): r for r in routes for m in r.methods or ()}
    for path, item in schema.get("paths", {}).items():
        for method, operation in item.items():
            route = by_key.get((method, path))
            if route is not None:
                _operation(operation, method, route)
    return schema


def install(app: FastAPI, routes: Callable[[], Iterable[APIRoute]]) -> None:
    cache: dict[str, dict[str, Any]] = {}

    def openapi() -> dict[str, Any]:
        schema = cache.get("schema")
        if schema is None:
            schema = cache["schema"] = build(routes())
        return schema

    app.openapi = openapi  # type: ignore[method-assign]

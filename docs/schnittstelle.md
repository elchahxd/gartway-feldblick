# Schnittstelle für Programme

Feldblick bietet unter `/api/v1` dieselbe Schnittstelle, die auch die Oberfläche nutzt. Programme lesen Projekte und Erhebungen, laden Fotos hoch, stoßen Analysen an, fragen den Status ab, lesen Ergebnisse mit Belegen und holen Exporte ab. Jedes Ergebnis ist ein automatischer Vorschlag. Wahrscheinlichkeiten sind kalibriert, Vorhersagemengen und Intervalle nennen die Unsicherheit, und jedes Ergebnis nennt Modell, Revision und Codeversion.

Die Beschreibung im Format OpenAPI 3.1 steht unter `/api/v1/openapi.json`, die Referenz zum Lesen und Ausprobieren unter `/api/v1/docs`. Die Entwicklerseite der Oberfläche unter `/entwickler` zeigt die ersten Schritte mit der Adresse der eigenen Instanz, verwaltet eigene Schlüssel und Webhooks und verweist auf beides.

## Anmeldung und Rechte

Programme melden sich mit einem API-Schlüssel an, entweder in der Kopfzeile `X-API-Key` oder als `Authorization: Bearer fbk_…`. Jede angemeldete Person legt eigene Schlüssel auf der Entwicklerseite an. Ein Schlüssel gilt für ausgewählte Projekte, trägt die Rechte `lesen` und `auftraege` und hat eine Laufzeit und eine Grenze je Minute. Er erbt die Rolle seines Kontos. Ein Export braucht also auch mit Schlüssel die Rolle Projektleitung.

In der OpenAPI-Beschreibung nennt jede Operation die nötige Rolle in `x-feldblick-rolle` und das nötige Recht des Schlüssels in `x-feldblick-recht`. Operationen ohne `x-feldblick-recht` stehen nur der Oberfläche mit Sitzung offen, etwa die Verwaltung. Schreibende Anfragen mit Sitzung brauchen zusätzlich die Kopfzeile `X-CSRF-Token`.

## Grenzen

Jeder Schlüssel hat eine Grenze an Anfragen je Minute, voreingestellt 60. Darüber antwortet der Server mit 429 und nennt in `Retry-After` die Wartezeit in Sekunden. Zusätzlich gilt `REQUEST_LIMIT_PER_MINUTE` je Adresse für alle Anfragen.

## Seitenweise Ausgabe und Filter

Listen nehmen `limit` und `offset`. Die Antwort nennt die Gesamtzahl in `X-Total-Count` und, wenn es weitere Einträge gibt, die nächste Seite in `Link` mit `rel="next"`. Der Verweis ist relativ zur Instanz.

| Liste | Filter |
|---|---|
| `GET /api/v1/projects/{project_id}/photos` | `survey_id`, `status`, `capture_kind`, `since` |
| `GET /api/v1/projects/{project_id}/jobs` | `status`, `photo_id`, `kind` |

## Bedingte Abfragen

Jede erfolgreiche GET-Antwort unter `/api/v1/` mit JSON trägt ein `ETag` aus dem SHA-256 ihres Inhalts. Mit demselben Wert in `If-None-Match` antwortet der Server mit 304 ohne Inhalt, solange sich die Antwort nicht geändert hat. Die Bildung im Server spart Übertragung, nicht Rechenzeit, denn die Antwort entsteht trotzdem. Antworten mit eigenem `ETag` wie Exporte und Bildkacheln bleiben unverändert.

Alle Antworten unter `/api/` tragen `Cache-Control: no-store`, damit Browser keine Forschungsdaten auf der Platte ablegen. Programme halten das `ETag` selbst. Ein Auftrag in der Warteschlange ändert seine Antwort mit der Wartezeit, ein fertiger Auftrag bleibt gleich.

## Idempotenz

POST, PUT, PATCH und DELETE nehmen die Kopfzeile `Idempotency-Key` mit 1 bis 200 druckbaren ASCII-Zeichen ohne Leerzeichen. Der Server bearbeitet eine Anfrage je Absender und Schlüssel genau einmal.

- Eine Wiederholung mit gleichem Schlüssel, gleicher Methode, gleichem Pfad und gleichem Inhalt erhält die gespeicherte Antwort mit `Idempotent-Replayed: true`.
- Vor jeder Wiederholung prüft der Server Anmeldung, Rolle, Recht des Schlüssels, Herkunft und CSRF genau wie für die Route selbst und dazu den Zugang zu den Projekten, die die erste Anfrage betraf. Ist ein Schlüssel widerrufen, eine Sitzung beendet, eine Rolle oder Mitgliedschaft entzogen, antwortet er mit 401 oder 403 und liefert die gespeicherte Antwort nicht aus.
- Antworten mit einem Geheimnis, das nur einmal erscheint, speichert der Server nie. Das sind neue API-Schlüssel, Geheimnisse neuer Webhooks und Adressen neuer Freigaben. Eine Wiederholung erhält 409 mit dem Code `idempotenz_geheimnis`, `Idempotent-Replayed: true` und unter `error.resource` die Angaben zur angelegten Ressource ohne Geheimnis. Wer das Geheimnis nicht erhalten hat, widerruft die Ressource und legt eine neue an.
- Ein anderer Inhalt, eine andere Methode oder ein anderer Pfad unter demselben Schlüssel ergibt 422 mit dem Code `idempotenz_konflikt`.
- Läuft die erste Anfrage noch, antwortet der Server mit 409, Code `idempotenz_laeuft` und `Retry-After: 1`. Bleibt eine Bearbeitung länger als 15 Minuten offen, etwa weil der Server neu gestartet wurde, übernimmt die nächste Anfrage mit demselben Schlüssel.
- Bei `multipart/form-data` vergleicht der Server nur Methode und Pfad, weil Programme das Trennzeichen zwischen den Teilen bei jedem Versand neu wählen. Für Uploads eignet sich daher ein Schlüssel aus dem Inhalt der Datei, wie ihn das Beispielskript bildet. Bei Routen, die keinen Inhalt lesen, zählen ebenfalls nur Methode und Pfad, denn ihre Antwort hängt nicht vom Inhalt ab.
- Antworten ab 500 und abgewiesene Anfragen mit 401, 403 oder 429 werden nicht gespeichert. Bricht die Verbindung ab, bevor der Inhalt vollständig angekommen ist, gibt der Server den Schlüssel sofort wieder frei. Die Anfrage lässt sich in beiden Fällen mit demselben Schlüssel erneut senden.
- Der Absender ist der SHA-256 seines API-Schlüssels oder Sitzungscookies. Gespeichert werden Status, `Content-Type`, `Location`, `ETag`, die Kennungen der betroffenen Projekte und der Inhalt der Antwort bis 1 MB, nie die Anfrage. Der Löschjob entfernt Einträge nach 24 Stunden.

## Aufträge und Ergebnisse

Analysen laufen als Aufträge. Eine Anforderung antwortet sofort mit 202 und `job_id`. Den Stand zeigt `GET /api/v1/jobs/{job_id}` mit Status, Phase, Fortschritt, Position in der Warteschlange und, bei der GPU, dem erwarteten Start. `GET /api/v1/jobs/{job_id}/events` liefert dieselben Angaben als Server-Sent Events.

| Schritt | Operation |
|---|---|
| Projekte und Erhebungen | `GET /api/v1/projects`, `GET /api/v1/projects/{project_id}/surveys` |
| Foto hochladen, auch ZIP, wahlweise mit Ort des Geräts (`lat`, `lon`, `location_accuracy_m`) | `POST /api/v1/projects/{project_id}/photos` |
| Arten | `POST` und `GET /api/v1/photos/{photo_id}/species` |
| Zählung | `POST` und `GET /api/v1/photos/{photo_id}/counts` |
| Zählung nach Beispielen | `POST /api/v1/projects/{project_id}/templates`, `POST /api/v1/templates/{template_id}/apply` |
| Strukturkarten | `POST /api/v1/photos/{photo_id}/structure`, Karten als Adressen in der Antwort |
| Kontext und Belege | `GET /api/v1/photos/{photo_id}/context`, `GET /api/v1/evidence/{evidence_id}` |
| Stelle in der Erhebung, Fotos davor und danach | `GET /api/v1/photos/{photo_id}/neighbors` |
| Berichte als Quelle | `POST` und `GET /api/v1/projects/{project_id}/reports`, `GET /api/v1/projects/{project_id}/reports/search?q=…` |
| Export | `POST /api/v1/projects/{project_id}/exports`, `GET /api/v1/exports/{export_id}/file` |
| Öffentliche Freigabe | `POST /api/v1/surveys/{survey_id}/shares`, Leseansicht ohne Anmeldung unter `GET /api/v1/public/{token}` |

Die vollständige Liste steht in der Referenz.

## Fehler

Fehler antworten immer mit `{"error": {"code", "message": {"de", "en"}, "request_id", "fields"}}`. `code` ist stabil und für Programme gedacht, `message` für Menschen. `fields` nennt bei 422 die betroffenen Felder, bei verschachtelten Angaben mit Punkt wie `protocol.temperatur`. Zahlen in JSON müssen endlich sein, `1e309`, `NaN` und `Infinity` ergeben 422. Jede Zahl einer Anfrage hat in der OpenAPI-Beschreibung eine Unter- und eine Obergrenze. Kennungen reichen bis 2^53 − 1, die größte Ganzzahl, die JSON in jedem Programm genau darstellt, Nummern wie der Index eines Clusters bis 2^31 − 1. Nur die freien Angaben im Protokoll einer Erhebung haben keinen festen Bereich. `request_id` steht auch im Protokoll des Servers. Eine Antwort mit 405 nennt die erlaubten Methoden in `Allow`.

## Webhooks

Ein Webhook meldet fertige, gescheiterte und abgebrochene Aufträge eines Projekts per POST an eine Adresse. Die Ereignisse heißen `job.succeeded`, `job.failed` und `job.cancelled`. `POST /api/v1/webhooks/{webhook_id}/ping` stellt eine Testnachricht `ping` zu.

```json
{
  "event": "job.succeeded",
  "created_at": "2026-12-02T10:15:04.112+00:00",
  "job": {
    "id": "…",
    "kind": "species",
    "status": "SUCCEEDED",
    "project_id": "…",
    "photo_id": "…",
    "finished_at": "…",
    "error_class": null
  },
  "links": { "job": "/api/v1/jobs/…", "photo": "/api/v1/photos/…" }
}
```

Die Nachricht nennt nur Kennungen, Art und Status, nie Orte, Namen oder Fotos. Ein Programm holt die Ergebnisse danach mit seinem Schlüssel.

**Ziele.** Erlaubt sind nur Hosts aus `WEBHOOK_HOSTS` und nur HTTPS. HTTP gilt allein für den eigenen Rechner. Adressen mit Zugangsdaten oder Fragment lehnt der Server ab. Webhooks sind ein externer Dienst wie GBIF. Er erscheint im Systemstatus und lässt sich unter Betrieb und Dienste abschalten. Im Offline-Betrieb und bei abgeschaltetem Dienst geht keine Nachricht hinaus. Die Zustellungen warten ohne gezählten Versuch, tragen solange den Fehler `dienst_abgeschaltet` und werden alle 15 Minuten neu geprüft. Ist der Dienst wieder erlaubt, gehen sie hinaus. Nach sieben Tagen ohne Freigabe wird eine Zustellung mit dem Fehler `verworfen_dienst_abgeschaltet` festgehalten und nicht mehr gesendet (E-322).

**Signatur.** Jede Nachricht trägt `Feldblick-Signature: t=<Unixzeit>,v1=<HMAC-SHA256>`. Der HMAC entsteht mit dem Geheimnis des Webhooks über `<t>.<Inhalt>`. Empfänger berechnen ihn nach, vergleichen in konstanter Zeit und weisen Nachrichten ab, die älter als fünf Minuten sind. `Feldblick-Event` nennt das Ereignis, `Feldblick-Delivery` die Kennung der Zustellung.

```python
import hashlib
import hmac
import time


def pruefen(geheimnis: str, kopf: str, inhalt: bytes) -> bool:
    teile = dict(t.split("=", 1) for t in kopf.split(",") if "=" in t)
    zeit = int(teile.get("t", "0"))
    if abs(time.time() - zeit) > 300:
        return False
    nachricht = f"{zeit}.".encode() + inhalt
    erwartet = hmac.new(geheimnis.encode(), nachricht, hashlib.sha256).hexdigest()
    return hmac.compare_digest(erwartet, teile.get("v1", ""))
```

**Geheimnis.** Das Geheimnis erscheint genau einmal beim Anlegen. Der Server speichert es nicht, sondern leitet es aus `SESSION_SECRET` und der Kennung des Webhooks ab. Wer `SESSION_SECRET` wechselt, ändert damit alle Geheimnisse und muss die Webhooks neu anlegen.

**Wiederholung und Protokoll.** Der App-Worker stellt jede Nachricht als Auftrag `webhook` zu, mit zehn Sekunden Zeitgrenze und ohne Weiterleitungen. Eine Antwort außerhalb von 2xx oder ein Verbindungsfehler gilt als gescheitert. Es folgen bis zu fünf Versuche mit Pausen ab 30 Sekunden, die sich verdoppeln. Jeder Versuch steht mit Antwortcode und Dauer unter `GET /api/v1/webhooks/{webhook_id}/deliveries`. Der Löschjob entfernt Zustellungen nach der Frist für Protokolle.

## Referenz

Die Referenz unter `/api/v1/docs` nutzt RapiDoc (MIT) aus dem Bau der Oberfläche. Sie lädt nichts von fremden Hosts. Weil RapiDoc Stile zur Laufzeit setzt, erlaubt die Content Security Policy nur auf dieser Seite `style-src 'unsafe-inline'`. Skripte bleiben auf `'self'` begrenzt. Ausprobieren funktioniert mit einem eigenen Schlüssel, der nicht gespeichert wird. Die Kurztitel der Operationen stammen aus dem ersten Satz ihrer Beschreibung im Code. Die Bedienelemente von RapiDoc selbst, etwa Suche und Filter, sind englisch.

## Beispielskript

`deploy/beispiele/api-beispiel.py` nutzt nur die Standardbibliothek von Python. Es lädt ein Foto mit einem Idempotenzschlüssel aus dem Inhalt der Datei hoch, fordert eine Artbestimmung an, fragt den Auftrag mit `ETag` ab und gibt Kandidaten, Vorhersagemenge, Modell und Revision aus. Mit `--export` stößt es einen CSV-Export des Projekts an, lädt ihn herunter und prüft die Prüfsumme.

```bash
FELDBLICK_SCHLUESSEL=fbk_… python3 deploy/beispiele/api-beispiel.py \
  --basis https://feldblick.example.org --projekt <Projekt-ID> --export export.zip wiese.jpg
```

Der End-to-End-Test `web/e2e/schnittstelle.spec.ts` legt einen Schlüssel über die Entwicklerseite an und führt das Skript zweimal gegen den Entwicklungsbetrieb mit Analyse-Simulator aus. Beim zweiten Lauf liefert der Server die gespeicherte Antwort des Uploads.

## Prüfung

- `app/tests/test_vertrag.py` erzeugt mit Schemathesis (MIT) aus der OpenAPI-Beschreibung Anfragen für jede Operation, die ein Schlüssel erreicht. Geprüft werden Serverfehler, nicht beschriebene Statuscodes, Inhaltstyp, Kopfzeilen, Schema der Antwort, die Abweisung ungültiger Eingaben und die Antwort auf nicht vorgesehene Methoden. Die Anwendung läuft im Testprozess mit eigener Datenbank, Simulator für Sprachmodell und GPU und ohne Netz. Ereignisströme sind ausgenommen.
- Beim Einrichten fanden die Vertragstests sechs Fehler, die behoben sind. Antworten mit 405 nannten in `Allow` nur die Methoden einer Route statt aller Routen der Adresse. `since` nahm Zahlen als Unixzeit an. Ein sehr großes `offset` und ein NUL-Zeichen in einem Filter führten zu einem Serverfehler, beides ergibt jetzt 422. `prior_enabled` nahm 0 und 1 statt Wahrheitswerten an. `DELETE` auf `/plots/generate` landete bei der Route für eine einzelne Probefläche.
- Die Beispiele von Schemathesis sind fest (`derandomize`), sechs je Operation. Ein Lauf von `make check` geht damit bei gleichem Stand gleich aus.
- `app/tests/test_schnittstelle.py` prüft Idempotenz, ETags, Seiten, Filter, OpenAPI, Content Security Policy der Referenz, Signatur, Ziele, Zustellung mit Wiederholung, abgeschalteten Dienst, Rechte und Löschfristen.
- `app/tests/test_rechtematrix.py` prüft für jede Route Rolle, Projekt und Recht des Schlüssels.

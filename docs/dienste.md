# Externe Dienste und Belege

Feldblick spricht zur Laufzeit nur mit freigegebenen Informationsdiensten. `EXTERNAL_SERVICES` gibt Dienste beim Start frei, die Administration schaltet jeden freigegebenen Dienst zur Laufzeit ab und an. Im Offline-Betrieb (`OFFLINE_MODE=true` oder Schalter im Betrieb) gilt nur der Zwischenspeicher. Die Bedienung beschreibt `docs/betrieb.md`. `GET /api/v1/operations/services` zeigt je Dienst Zweck, gesendete Angaben, Lizenz, Schalter, Hosts mit ihren Grenzen und den Stand des Zwischenspeichers.

| Dienst | Zweck | Was den Dienst erreicht |
|---|---|---|
| `gbif` | Vorwissen aus Nachweisen, Namensabgleich, Klassifikation, Namen, Gefährdungskategorie | Mitte einer Rasterzelle oder wissenschaftliche Namen |
| `globi` | Dokumentierte Interaktionen | wissenschaftliche Namen |
| `eol` | Seitenkennung und Verweis | wissenschaftliche Namen |
| `worldcover` | Landbedeckung (`docs/lebensraum.md`) | Bytebereiche einer Kachel, keine Koordinaten |
| `basemap` | Grundkarte im Browser | Kartenausschnitt |
| `basemap_world` | zweite Grundkarte im Browser für Ausschnitte außerhalb des Gebiets der ersten, voreingestellt aus | Kartenausschnitt |
| `bfn` | Schutzgebiete, nur beim Import | Ebenennamen |
| `webhooks` | Meldung fertiger Aufträge an Hosts aus `WEBHOOK_HOSTS` (`docs/schnittstelle.md`) | Kennungen, Art und Status eines Auftrags, keine Orte und keine Fotos |

Fotos verlassen die Anwendung nie.

## Gemeinsamer Client

`feldblick.external.client()` ist der einzige Weg zu externen Diensten.

- **User-Agent** `Feldblick/<Version> (<Kontakt>; +https://github.com/elchahxd/gartway-feldblick)`. Den Kontakt setzt der Betreiber mit `BETREIBER_KONTAKT`, etwa eine E-Mail-Adresse, damit ein Dienst bei Problemen den Betreiber erreicht. Ohne Angabe nennt der User-Agent nur das Projekt.
- **Zeitgrenzen** 10 s für den Verbindungsaufbau, 30 s für Lesen und Schreiben. Weiterleitungen werden nicht verfolgt.
- **Begrenzung je Host.** Höchstzahl gleichzeitiger Anfragen und Mindestabstand zwischen zwei Anfragen, für GBIF 4 und 50 ms, für GloBI und EoL 2 und 500 ms, sonst 2 und 200 ms (`feldblick.external.transport.HOST_LIMITS`).
- **Wiederholung** bei 429, 502, 503, 504, Verbindungsfehlern und Zeitüberschreitungen, höchstens drei Versuche mit 0,5 s, 1 s Pause. `Retry-After` wird bis 10 s beachtet. Andere Fehler wie 404 werden nicht wiederholt.
- **Zwischenspeicher** in `external_cache` je Dienst und vollständiger Abfrageadresse mit Abrufzeit, Prüfsumme und Ablauf (`retention.external_cache_days`, Standard 180 Tage). Ein abgelaufener Eintrag dient als Rückgriff, wenn der Dienst nicht antwortet oder abgeschaltet ist.

## Informationen zu einem Taxon

Die App-Aufgabe `taxon_info` fragt alle drei Dienste zu einem Taxon ab. Sie läuft, sobald eine Begutachtung ein Taxon bestätigt, für das es noch keine Informationen gibt, und auf Anforderung durch Fachleute der Begutachtung (`POST /api/v1/taxa/{id}/info`). `GET /api/v1/taxa/{id}/info` liefert je Dienst Status, Zusammenfassung, Abrufzeit und Belege. Der Status ist `ok`, `teilweise`, `kein_treffer`, `abgeschaltet`, `nicht_erreichbar` oder `nicht_abgefragt`. Fällt ein Dienst aus, werden die übrigen trotzdem abgefragt.

### GBIF

- **Namensabgleich** gegen das GBIF Backbone (`/species/match`), nur wenn das Taxon noch keinen GBIF-Schlüssel hat. Übernommen wird ein genauer oder unscharfer Treffer ab 90 Prozent Sicherheit, sonst gilt `kein_treffer`.
- **Artseite** (`/species/{key}`) mit Klassifikation von Reich bis Art und taxonomischem Status.
- **Namen** (`/species/{key}/vernacularNames`). Je Sprache bis zu fünf Namen, bevorzugte zuerst, dann nach der Zahl der Quellen, die den Namen führen.
- **Gefährdungskategorie** (`/species/{key}/iucnRedListCategory`) aus dem Datensatz der IUCN Red List über GBIF (CC BY 4.0). Sie erscheint immer als „laut IUCN Red List, über GBIF“. Führt GBIF keine, bleibt die Angabe leer.
- **Verweis** auf `https://www.gbif.org/species/{key}`.
- **Zitierweise** nach den Vorgaben von GBIF mit Abfrageadresse und Datum, dazu der zitierte Datensatz mit DOI, etwa „GBIF.org (01.12.2026) GBIF Species API, https://api.gbif.org/v1/species/5405976. GBIF Secretariat: GBIF Backbone Taxonomy. Checklist dataset https://doi.org/10.15468/39omei, accessed via GBIF.org on 2026-12-01“.

Fehlende Namen, Rangstufen und die Gefährdungskategorie werden am Taxon ergänzt. Vorhandene Namen bleiben.

### GloBI

Abgefragt werden vier Arten von Interaktionen aus Sicht der Pflanze: bestäubt von (`pollinatedBy`), besucht von (`visitedBy`), gefressen von (`eatenBy`) und parasitiert von (`hasParasite`). Die Abfrage nutzt `includeObservations=true`, weil nur die einzelnen Beobachtungen die Quellenangaben der Studien tragen, und höchstens 500 Beobachtungen je Art. Zusammengefasst wird nach Partnertaxon mit der Zahl der Nachweise und bis zu fünf zitierten Studien. Die Lizenz richtet sich nach der Studie. GloBI selbst wird nach Poelen et al. (2014) zitiert.

### EoL

Die klassische API in Version 1 ist erreichbar und liefert über die Suche die Seitenkennung und über die Seite Namen und Textinhalte mit Lizenz. Texte werden nur übernommen, wenn sie auf Deutsch oder Englisch und unter CC0, gemeinfrei oder CC BY stehen. Bei den geprüften Arten standen alle Texte unter CC BY-SA oder CC BY-NC, deshalb erscheint EoL in der Regel nur als Verweis auf `https://eol.org/pages/{id}`.

## Belege

Jede abgerufene Antwort wird als Beleg in `evidence` abgelegt, mit Quelle, Titel, Zitierweise, Lizenz, Abfrageadresse, Abrufzeit, Inhalt und der Prüfsumme der Antwort. Gleiche Antworten werden nicht doppelt abgelegt. `GET /api/v1/evidence/{id}` zeigt einen Beleg mit Inhalt. Belege eines Projekts sehen nur dessen Mitglieder, Belege zu einem Taxon alle angemeldeten Personen.

## Dienst-Attrappen

`tools/dienst-attrappen` beantwortet Anfragen an GBIF, GloBI und EoL mit Antworten, die am 01.12.2026 von den echten Diensten aufgezeichnet wurden (Herkunft und Kürzungen in `src/dienst_attrappen/daten/LIESMICH.md`). Schalter erzeugen Ausfälle, feste Statuscodes, vorübergehende Fehler und Verzögerungen. Das Testpaket sperrt jeden echten Netzzugriff und nutzt nur Attrappen.

| Prüfung | Stand |
|---|---|
| Auswertung der Antworten von GBIF, GloBI und EoL | gegen echte, aufgezeichnete Antworten geprüft |
| Begrenzung je Host, Wiederholung, Zwischenspeicher, Offline-Betrieb, abgeschalteter Dienst | gegen die Attrappen geprüft (`app/tests/test_dienste.py`) |

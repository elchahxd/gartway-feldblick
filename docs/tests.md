# Tests

Erzeugt mit `make testbericht` am 07.12.2026. Andere Dokumente nennen Zahlen zu Tests nur von hier.

## Ebenen

| Ebene | Werkzeug | Tests |
|---|---|---:|
| Einheitentests Python | pytest | 594 |
| Integrationstests Python mit Datenbank | pytest | 272 |
| Einheitentests Oberfläche | vitest | 117 |
| End-to-End | Playwright | 29 |
| Zusammen | | 1012 |

Einheitentests laufen ohne Datenbank. Integrationstests laufen gegen PostgreSQL 16 mit PostGIS und pgvector aus `make testdb`. Die End-to-End-Tests laufen gegen den Entwicklungsbetrieb mit Anwendung, App-Worker, Analyse-Simulator, Sprachmodell-Simulator und Attrappen der externen Dienste. Der Hauptweg (`web/e2e/hauptweg.spec.ts`) prüft dabei auch Köderwerte und Netzverbindungen.

## Abdeckung der Kernmodule

Zeilenabdeckung durch die Python-Tests. Verlangt sind mindestens 85 Prozent je Modul, die CI prüft das mit `make abdeckung-pruefen`.

| Modul | Zeilen | abgedeckt | Anteil |
|---|---:|---:|---:|
| Warteschlange | 186 | 180 | 96,8 % |
| GPU-Steuerung | 356 | 339 | 95,2 % |
| Kalibrierung und Vorhersagemengen | 113 | 112 | 99,1 % |
| Vorwissen | 291 | 285 | 97,9 % |
| Dichte | 155 | 149 | 96,1 % |
| Export | 744 | 725 | 97,4 % |
| Belegprüfung | 296 | 279 | 94,3 % |
| Rechte | 287 | 276 | 96,2 % |

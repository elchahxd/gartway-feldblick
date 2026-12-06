# Tests

Erzeugt mit `make testbericht` am 06.12.2026. Andere Dokumente nennen Zahlen zu Tests nur von hier.

## Ebenen

| Ebene | Werkzeug | Tests |
|---|---|---:|
| Einheitentests Python | pytest | 495 |
| Integrationstests Python mit Datenbank | pytest | 204 |
| Einheitentests Oberfläche | vitest | 89 |
| End-to-End | Playwright | 28 |
| Zusammen | | 816 |

Einheitentests laufen ohne Datenbank. Integrationstests laufen gegen PostgreSQL 16 mit PostGIS und pgvector aus `make testdb`. Die End-to-End-Tests laufen gegen den Entwicklungsbetrieb mit Anwendung, App-Worker, Analyse-Simulator, Sprachmodell-Simulator und Attrappen der externen Dienste. Der Hauptweg (`web/e2e/hauptweg.spec.ts`) prüft dabei auch Köderwerte und Netzverbindungen.

## Abdeckung der Kernmodule

Zeilenabdeckung durch die Python-Tests. Verlangt sind mindestens 85 Prozent je Modul, die CI prüft das mit `make abdeckung-pruefen`.

| Modul | Zeilen | abgedeckt | Anteil |
|---|---:|---:|---:|
| Warteschlange | 171 | 166 | 97,1 % |
| GPU-Steuerung | 328 | 311 | 94,8 % |
| Kalibrierung und Vorhersagemengen | 113 | 112 | 99,1 % |
| Vorwissen | 272 | 267 | 98,2 % |
| Dichte | 155 | 149 | 96,1 % |
| Export | 721 | 688 | 95,4 % |
| Belegprüfung | 189 | 187 | 98,9 % |
| Rechte | 275 | 264 | 96,0 % |

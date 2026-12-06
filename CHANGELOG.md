# Changelog

Alle Änderungen, die Nutzende oder den Betrieb betreffen. Die Versionen folgen SemVer, der Ablauf eines Releases steht in `docs/wartung-und-releases.md`.

## Unveröffentlicht

Noch keine Änderungen.

## 0.1.0 (06.12.2026)

Erste öffentliche Fassung.

### Umfang

- Projekte, Erhebungen mit Methode und Probeflächen, Upload einzeln und als ZIP, Karte mit Grundkarte, Landbedeckung und Schutzgebieten, Feldmodus für das Telefon ohne Verbindung.
- Zuordnung jedes Fotos zu einer Aufnahmeart und einem Analyseweg.
- Artbestimmung mit BioCLIP 2 auf der CPU und BioCLIP 2.5 auf der GPU, mit eigener Kalibrierung je Modell, Vorhersagemengen nach LAC und Vorwissen aus Fundmeldungen am Ort.
- Zählung von Blüten und Baumkronen mit Intervall, Strukturanalyse mit dichten Bildmerkmalen, Lebensraumkontext.
- Begutachtung unsicherer Ergebnisse, ganz mit der Tastatur, mit Vier-Augen-Prüfung.
- Auswertung mit Artenliste, Dichte, Zusammensetzung und ökologischer Beschreibung mit geprüften Belegen und Berichten als Quelle, Export als Darwin-Core-Archiv, CSV und GeoJSON, öffentliche Freigabe mit Schutz sensibler Arten.
- Prüfsätze, Validierungsläufe, Reifegrad je Arbeitsablauf und Werkzeuge für Messungen unter `tools/messungen/`.
- GPU nach Bedarf mit Budget und Leerlaufgrenze, Betrieb ganz ohne GPU, Sicherung, Update und Rückfall, Demo mit einem Befehl.
- REST-Schnittstelle unter `/api/v1` mit OpenAPI 3.1, API-Schlüsseln und Webhooks.

Gemessene Kennzahlen stehen in `docs/validierung/messung-cpu.md`, Grenzen in `docs/grenzen.md`.

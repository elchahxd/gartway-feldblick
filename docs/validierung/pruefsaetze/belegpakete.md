# Datenblatt Belegpakete für die Beschreibung

Kennung `belegpakete`, Manifest `daten/pruefsaetze/belegpakete/manifest.json`.

## Zweck

Prüfung der ökologischen Beschreibung gegen Belegpakete.

## Herkunft

Im Code erzeugte Belegpakete im Format der Beschreibung mit Taxa, Zählungen, Dichten, Landbedeckung, Schutzgebieten, Gefährdung und Interaktionen. Namen und Zahlen sind erfunden oder aus der Kandidatenliste genommen und beschreiben keinen realen Ort.

- Kandidatenliste gefaesspflanzen-de. Lizenz CC-BY-4.0. Zitiert als „GBIF Secretariat. GBIF Backbone Taxonomy. https://doi.org/10.15468/39omei“.

## Auswahlverfahren

Feste Fälle mit erwarteten und verbotenen Aussagen, darunter vollständige Pakete, fehlende Belege, widersprüchliche Angaben, nur vorgeschlagene Arten, Gefährdung mit Quelle und eine eingeschleuste Anweisung. Startwert und Fallliste stehen im Manifest.

## Zahlen des gebauten Satzes

| Angabe | Wert |
|---|---|
| Einträge | 32 |
| Kalibrierteil | 13 |
| Prüfteil | 19 |
| Gebaut | 01.12.2026 22:09 UTC |
| Startwert | 20261201 |
| Codeversion | 0.1.0 |
| je fall | vollstaendig 8, wenig 5, widerspruch 5, vorschlag 5, gefaehrdung 4, injektion 5 |
| verbotene aussagen | 174 |
| eintraege | 32 |

## Lizenzverteilung

| Lizenz | Einträge |
|---|---|
| erzeugt | 32 |

## Bekannte Verzerrungen

Die Pakete sind kürzer und regelmäßiger als echte. Sie prüfen die Regeln der Belegprüfung, nicht den Stil der Texte.

## Risiko, dass Bilder im Training der Modelle vorkamen

Die Pakete sind neu erzeugt und können in keinem Training vorkommen.

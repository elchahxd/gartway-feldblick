# Analyse-Simulator

Der Simulator ist ein Analyse-Worker, der dasselbe Worker-Protokoll spricht wie der echte Analyse-Worker. Er liefert für jede Analyseart deterministische, plausible Ergebnisse aus einem Hash des Bildes und festen Regeln. Er dient Tests, End-to-End-Läufen und der Entwicklung ohne Modelle und ohne GPU. In die Produktionsabbilder gelangt er nicht.

## Start

```bash
WORKER_TOKEN=fbw_… FELDBLICK_URL=http://127.0.0.1:8000 make sim
```

| Variable | Bedeutung | Standard |
|---|---|---|
| `FELDBLICK_URL` | Adresse der Anwendung | `http://127.0.0.1:8000` |
| `WORKER_TOKEN` | Worker-Token, in der Anwendung als SHA-256 in `WORKER_TOKENS` hinterlegt | Pflicht |
| `SIM_WORKER_ID` | Kennung des Workers | `simulator-<Rechnername>` |
| `SIM_QUEUES` | Warteschlangen | `CPU,GPU` |
| `SIM_SZENARIO` | Standardszenario | `normal` |
| `SIM_KALTSTART_SEKUNDEN` | Dauer des Kaltstarts | `10` |
| `SIM_LEERLAUF_SEKUNDEN` | beendet den Simulator nach so langem Leerlauf | nicht gesetzt |

## Szenarien

Ein Auftrag wählt sein Szenario über `params.scenario`, sonst gilt `SIM_SZENARIO`.

| Szenario | Verhalten |
|---|---|
| `normal` | eindeutige Ergebnisse ohne Verzögerung |
| `langsam` | jede Analyse dauert `dauer_sekunden` (Standard 5) und meldet Fortschritt |
| `fehler` | die Analyse scheitert mit der Fehlerklasse `modell` |
| `abbruch` | der Worker stürzt mitten im Auftrag ab und meldet nichts, der Lease läuft ab |
| `unsicher` | flache Verteilungen bei Bildzuordnung und Artbestimmung |
| `leer` | keine Erkennungen und keine Kronen |
| `kaltstart` | der Worker ist erst nach `SIM_KALTSTART_SEKUNDEN` bereit |

## Regeln je Analyseart

- **Bildzuordnung.** Ein GeoTIFF oder eine Flughöhe über 5 m ergibt Luftbild, eine Kameraneigung von höchstens minus 60 Grad Draufsicht. Sonst wählt der Hash eine der Klassen Nahaufnahme, Draufsicht, Schrägaufnahme und Landschaft. `params.sim_capture_kind` legt die Klasse für Tests fest.
- **Artbestimmung.** Aus der mitgelieferten Kandidatenliste wählt der Hash eine Art. Arten derselben Gattung erhalten erhöhte Rohwerte. Geliefert werden die 20 besten Rohwerte.
- **Objekterkennung.** Die Zahl folgt einer Poisson-Verteilung, die Lage bevorzugt farbkräftige Stellen des Bildes.
- **Baumkronen.** Kronen mit 4 bis 10 m Durchmesser auf einem verrauschten Raster, umgerechnet mit der Bodenauflösung.
- **Strukturanalyse.** Merkmale aus Farbe, lokaler Textur und Grünanteil, Projektion mit PCA und Varimax, K-Means mit festem Startwert. Ausgaben sind kleine PNG-Karten und die Projektion als NumPy-Datei. Auf der CPU entsteht die gekennzeichnete Vorschauqualität.

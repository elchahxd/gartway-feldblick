# Messpaket, Simulator-Lauf ohne GPU

**Dieser Bericht stammt aus einem Lauf gegen den Analyse-Simulator. Er prüft nur, dass das Messpaket vollständig durchläuft. Keine Zahl darin beschreibt ein Modell oder eine GPU.**

Erstellt am 02.12.2026 10:32 mit `deploy/messpaket/messung.sh`. Jede Zahl stammt aus einem abgelegten Validierungslauf, aus der Aufzeichnung von nvidia-smi oder aus den Sitzungen der GPU-Steuerung.

## Läufe

| Ablauf | Prüfsatz | Konfiguration | Status | Dauer | Lauf |
|---|---|---|---|---:|---|
| Artbestimmung | pflanzen-de-2026 | standard@1 | SUCCEEDED | 27,0 min | `069bcf5a-4bf8-4ee0-8364-722c684c9180 (Simulator)` |
| Bildzuordnung | aufnahmearten | standard@1 | SUCCEEDED | 2,7 min | `f32e04a3-ae20-4af7-857d-46b6a354f3c6 (Simulator)` |
| Kronenerkennung | baumkronen-neon | standard@1 | SUCCEEDED | 0,2 min | `370b3093-f92b-4d78-87e7-713b0c12a8e6 (Simulator)` |
| Blütenzählung | blueten-ewd | standard@1 | SUCCEEDED | 2,1 min | `cb6998a9-7ea6-42f5-87e8-afcb43710580 (Simulator)` |
| Strukturanalyse | blueten-ewd | gpu-struktur-voll@1 | SUCCEEDED | 6,0 min | `bb5af4b1-5643-4aee-b62a-e82b7afc6a8a (Simulator)` |
| Strukturanalyse | blueten-ewd | standard@1 | SUCCEEDED | 2,2 min | `db482999-2173-4d00-a73f-7433fd421409 (Simulator)` |
| Beschreibung | belegpakete | standard@1 | SUCCEEDED | 0,0 min | `999f85ef-5486-45bc-a944-b56d593af04a (Simulator)` |

## Laufzeit je Bild

| Ablauf | Konfiguration | Gerät | Aufträge | Median ms | 90. Perzentil ms | Bilder je Stunde und Worker | Kosten je 100 Fotos |
|---|---|---|---:|---:|---:|---:|---:|
| Artbestimmung | standard@1 | cpu | 2 790 | 24 | 39 | 132 883,3 | ohne Preis |
| Bildzuordnung | standard@1 | cpu | 278 | 2 | 43 | 324 072,3 | ohne Preis |
| Kronenerkennung | standard@1 | cpu | 194 | 7 | 11 | 461 721,5 | ohne Preis |
| Blütenzählung | standard@1 | cpu | 60 | 522 | 600 | 6 953,8 | ohne Preis |
| Strukturanalyse | gpu-struktur-voll@1 | cpu | 144 | 480 | 1 161 | 5 673,9 | ohne Preis |
| Strukturanalyse | standard@1 | cpu | 40 | 438 | 1 117 | 5 941,6 | ohne Preis |
| Beschreibung | standard@1 | sprachmodell | 32 | 14 | 18 | 279 533,6 | ohne Preis |

## GPU

Speicher der GPU nicht gemessen, es liegt keine Aufzeichnung von nvidia-smi vor.

Kaltstart des Workers vom Start des Containers bis zur Meldung `worker_bereit` im Median 1,0 s, höchstens 1,0 s, aus 3 Starts. Darin steckt die Prüfung der Modelldateien, nicht das Hochfahren einer Instanz. Das Laden eines Modells in den Speicher der GPU fällt in den ersten Auftrag je Art und hebt das 90. Perzentil.

Ohne eingetragenen Stundenpreis rechnet der Bericht keine Kosten.

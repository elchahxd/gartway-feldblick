# Speicher und Laufzeit der Artbestimmung auf der CPU

Diese Messung ist mit echtem Modell auf CPU gemessen. Sie ergänzt die Validierungsläufe der Artbestimmung um Speicherbedarf und Laufzeit beider Modelle auf derselben Maschine unter gleichen Bedingungen. Die Laufzeiten der Validierungsläufe selbst stammen von zwei verschiedenen Maschinen und taugen deshalb nicht für einen direkten Vergleich.

| Angabe | Wert |
|---|---|
| Datum | 02.12.2026 |
| Gerät | Intel Xeon Processor mit 2,30 GHz, 4 Threads, 16 GB Arbeitsspeicher, keine GPU |
| Software | PyTorch 2.15.0 für die CPU |
| Bilder | die ersten 30 Bilder des Prüfsatzes `pflanzen-de-2026` in Version 20261201, nach Dateinamen sortiert, einzeln gerechnet |
| Kandidaten | die ersten 512 Namen der Kandidatenliste `gefaesspflanzen-de` |
| Befehl | `uv run --package feldblick-analyse python tools/messungen/speicher.py MODELL BILDER…`, je Modell ein eigener Prozess, andere Worker der Maschine angehalten |
| Rohdaten | [messung.jsonl](messung.jsonl) |

| Modell | Revision | Laden | 512 Textmerkmale | Median je Bild | 90. Perzentil je Bild | Arbeitsspeicher nach dem Laden | höchster Arbeitsspeicher |
|---|---|---|---|---|---|---|---|
| BioCLIP 2, ViT-L/14 | `2957b322` | 4,9 s | 19,6 s | 392 ms | 484 ms | 3661 MB | 3661 MB |
| SigLIP 2 Base, Patch 16, 224 px | `75de2d55` | 3,8 s | 15,3 s | 122 ms | 146 ms | 726 MB | 1549 MB |

Der Arbeitsspeicher ist der höchste belegte Speicher des Prozesses (VmHWM) samt Python, PyTorch und Modell. Die Textmerkmale der Kandidatenliste berechnet der Worker einmal je Liste und hält sie danach im Zwischenspeicher, im Betrieb zählt deshalb vor allem die Zeit je Bild.

# Speicher und Laufzeit der Artbestimmung auf ruhigem Rechner

Diese Messung ist mit echtem Modell auf CPU gemessen. Sie misst Speicherbedarf und Laufzeit der drei Modelle des Modellvergleichs auf derselben Maschine unter gleichen Bedingungen. Die Zeiten der Validierungsläufe entstanden unter wechselnder Last und taugen nicht für einen direkten Vergleich (E-275).

| Angabe | Wert |
|---|---|
| Datum | 05.12.2026, 09:45 bis 10:03 UTC |
| Gerät | Intel Xeon Processor mit 2,10 GHz, 4 Threads, 16 GB Arbeitsspeicher, keine GPU |
| Software | PyTorch 2.15.0 für die CPU |
| Bilder | die ersten 30 Bilder des Prüfsatzes `pflanzen-de-2026` in Version 20261201, nach Dateinamen sortiert, einzeln gerechnet |
| Kandidaten | alle 3942 Namen der Kandidatenliste `gefaesspflanzen-de` |
| Befehl | `uv run --package feldblick-analyse python tools/messungen/speicher.py MODELL --arten 3942 BILDER…` mit `ANALYSE_THREADS=4`, je Modell ein eigener Prozess |
| Ruhe | Analyse-Worker der Maschine angehalten, keine Tests und keine anderen Messungen, Last während der Messung knapp 4 durch die 4 Threads der Messung |
| Rohdaten | [messung.jsonl](messung.jsonl) |

| Modell | Revision | Laden | Textmerkmale der ganzen Liste | Median je Bild | 90. Perzentil je Bild | Arbeitsspeicher nach dem Laden | höchster Arbeitsspeicher |
|---|---|---|---|---|---|---|---|
| BioCLIP 2, ViT-L/14 | `2957b322` | 8,5 s | 158 s | 420 ms | 468 ms | 3661 MB | 3661 MB |
| BioCLIP 2.5, ViT-H/14 | `6e3d04e3` | 12,3 s | 573 s | 1174 ms | 1368 ms | 7856 MB | 7856 MB |
| SigLIP 2 Base, Patch 16, 224 px | `75de2d55` | 7,5 s | 141 s | 112 ms | 138 ms | 1001 MB | 2115 MB |

Der Arbeitsspeicher ist der höchste belegte Speicher des Prozesses (VmHWM) samt Python, PyTorch und Modell. Die Textmerkmale berechnet der Worker einmal je Kandidatenliste und Modell und hält sie danach im Zwischenspeicher. Sie bestimmen, wie lange der erste Auftrag mit einer neuen Liste wartet. Im Betrieb zählt danach vor allem die Zeit je Bild. Der Worker nutzt je Taxon zwei Texte mit der Taxonomie, die Messung einen kurzen Text je Name. Die Zeit für die Texte im Betrieb liegt deshalb eher darüber.

Die frühere Messung `artbestimmung-speicher-cpu-1` vom 02.12.2026 mit 512 Namen auf einem Prozessor mit 2,30 GHz ergab für BioCLIP 2 392 ms und für SigLIP 2 122 ms je Bild. Die Werte passen zu dieser Messung.

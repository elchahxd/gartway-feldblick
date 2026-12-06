# Eigener Server

Zwei Varianten ohne Cloud-Anbieter. In beiden bleibt `GPU_PROVIDER=none`, die Anwendung startet und stoppt keine Instanz. Grundlage ist `docs/installation.md`.

## Mit dauerhaft verfügbarer GPU

Ein Server mit NVIDIA-GPU, Treiber und NVIDIA Container Toolkit. Neben dem Worker auf der CPU läuft dauernd ein Worker mit CUDA für die GPU-Warteschlange.

```bash
docker compose -f compose.yml -f deploy/eigener-server/compose.gpu.yml --profile analyse --profile sprachmodell up -d --build
```

Der Worker auf der CPU bedient dann nur die CPU-Warteschlange. Ob die GPU erkannt wird, zeigt

```bash
docker compose -f compose.yml -f deploy/eigener-server/compose.gpu.yml --profile analyse exec analyse-gpu nvidia-smi
```

Die Ansicht Betrieb zeigt den Worker `analyse-gpu` mit seinem letzten Herzschlag. Kosten für die GPU zählt die Anwendung in dieser Variante nicht, `GPU_PRICE_EUR_HOUR` bleibt 0.

## Ohne GPU

Ein Rechner ohne GPU. Leichte Analysen wie Aufnahmeart und Lebensraumkontext laufen in der CPU-Warteschlange in Sekunden. Artbestimmung, Zählung und Strukturanalyse stehen in der GPU-Warteschlange. Es gibt zwei Wege.

| Einstellung | Verhalten |
|---|---|
| `ANALYSE_QUEUES=CPU,GPU` (Voreinstellung) | Der Worker auf der CPU rechnet auch die Aufträge der GPU, mit denselben Modellen, aber deutlich langsamer. So läuft die Demo. |
| `ANALYSE_QUEUES=CPU` | Nur leichte Analysen laufen. Aufträge der GPU warten, bis ein Worker mit GPU sich verbindet, etwa ein anderer Rechner mit dem Worker-Token. Die Ansicht Betrieb zeigt sie als wartend. |

```bash
docker compose --profile analyse --profile sprachmodell up -d --build
```

startet die Variante ohne GPU. Wie lange Aufträge auf der CPU dauern, steht in `docs/validierung/messung-cpu.md`.

Ein Worker mit GPU auf einem anderen Rechner verbindet sich mit dem Worker-Token aus dem Volume `geheim` und der Adresse der Anwendung, wie es `deploy/gpu/instanz-start.sh` zeigt.

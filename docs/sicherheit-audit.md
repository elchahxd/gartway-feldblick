# Prüfung auf bekannte Schwachstellen

Erzeugt mit `make audit` am 06.12.2026. Das Ergebnis gilt für die Versionen in `uv.lock` und `pnpm-lock.yaml` zu diesem Zeitpunkt.

| Bereich | Werkzeug | geprüfte Pakete | bekannte Schwachstellen |
|---|---|---:|---:|
| Python | pip-audit | 131 | 0 |
| Oberfläche | pnpm audit | 290 | 0 |

PyTorch und torchvision wurden mit ihrer Version ohne die lokale Kennung `+cpu` geprüft.

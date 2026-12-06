"""Analyse-Worker von Feldblick mit den Bildmodellen.

Das Paket spricht mit der Anwendung nur über das Worker-Protokoll. Jede
Analyseart hat eine Schnittstelle in `interfaces` und austauschbare Umsetzungen
in `models`. Gewichte liegen außerhalb des Repositorys und werden gegen
`deploy/modelle.lock` geprüft.
"""

__version__ = "0.1.0"

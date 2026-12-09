"""Simulator des Analyse-Workers.

Er spricht dasselbe Worker-Protokoll wie der echte Analyse-Worker und liefert für
jede Analyseart deterministische, plausible Ergebnisse aus einem Hash des Bildes
und festen Regeln. Er dient Tests, End-to-End-Läufen und der Entwicklung und
gehört nicht in die Produktionsabbilder.
"""

__version__ = "0.1.2"
MODEL_NAME = "feldblick-simulator"
MODEL_REVISION = "sim-1"

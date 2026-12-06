"""Deterministischer Simulator eines OpenAI-kompatiblen Endpunkts für Tests und Demo.

Der Simulator liest das Belegpaket aus der letzten Nachricht der Person und baut aus
jedem Beleg einen Satz mit Belegmarke. Szenarien erzeugen gezielt Fehler, die eine
Belegprüfung erkennen muss, oder Störungen des Endpunkts.
"""

from llm_simulator.simulator import SZENARIEN, Simulator

__all__ = ["SZENARIEN", "Simulator"]

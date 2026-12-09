"""Attrappen externer Dienste für Tests und Demo ohne Netz.

`Dienste` beantwortet Anfragen an GBIF, GloBI und EoL mit aufgezeichneten Antworten
aus `daten/`. `GbifVorwissen` liefert für das ortsbezogene Vorwissen feste, aus den
Parametern abgeleitete Zählungen. Beide zeichnen jede Anfrage auf. `Landbedeckung` und
`Schutzgebiete` liefern synthetische Geodaten für den Entwicklungsbetrieb. Das Modul
`weltkarte` liefert Rasterkacheln als zweite Grundkarte.
"""

from dienst_attrappen.aufzeichnungen import DATEN, Dienste
from dienst_attrappen.geodaten import Landbedeckung, Schutzgebiete
from dienst_attrappen.vorwissen import GbifVorwissen

__all__ = ["DATEN", "Dienste", "GbifVorwissen", "Landbedeckung", "Schutzgebiete"]

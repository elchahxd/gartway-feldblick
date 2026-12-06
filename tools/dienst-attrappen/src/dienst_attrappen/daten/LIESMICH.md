# Aufgezeichnete Antworten

Alle Antworten wurden am 01.12.2026 mit dem User-Agent `Feldblick/0.1.0 (kontakt@gartway.de)` von den echten Diensten abgerufen. Keine Datei ist von Hand gebaut.

| Ordner | Dienst | Abfragen | Bearbeitung |
|---|---|---|---|
| `gbif/` | GBIF Species API, `https://api.gbif.org/v1` | Namensabgleich für *Bellis perennis*, *Arnica montana* und einen erfundenen Namen, Artseiten, Volksnamen (`limit=500`) und Gefährdungskategorie der Schlüssel 3117424 und 5405976 | unverändert |
| `globi/` | GloBI, `https://api.globalbioticinteractions.org/interaction` | `pollinatedBy`, `visitedBy`, `eatenBy` und `hasParasite` beider Arten mit `includeObservations=true` | auf die ersten 60 Beobachtungen gekürzt |
| `eol/` | EoL API 1.0, `https://eol.org/api` | Suche nach beiden Arten, Seiten 467843 und 482128 | Seiten auf deutsche und englische Namen und die ersten acht Inhalte gekürzt, Texte auf 400 Zeichen |

Lizenzen: GBIF Backbone Taxonomy und IUCN-Datensatz über GBIF CC BY 4.0, Volksnamen je Quelle laut GBIF. GloBI-Angaben je Studie, die Zitate stehen in den Dateien. EoL-Inhalte je Inhalt, die Lizenz steht im Feld `license`.

Bekannte Eigenheit, ebenfalls aufgezeichnet: GloBI beantwortet den Interaktionstyp `parasitizedBy` mit HTTP 500. Feldblick fragt deshalb `hasParasite` ab.

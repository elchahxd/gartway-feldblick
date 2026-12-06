# Aufgezeichnete Antworten der GBIF-API

Aufgezeichnet am 01.12.2026 mit `curl` gegen `https://api.gbif.org/v1`.

| Datei | Anfrage | Kürzung |
|---|---|---|
| `facette.json` | `/occurrence/search?country=DE&taxon_key=7707728&basis_of_record=HUMAN_OBSERVATION&occurrence_status=PRESENT&year=2000,2026&limit=0&facet=speciesKey&facetLimit=3&facetOffset=0` | keine |
| `art-5376075.json` | `/species/5376075` | keine |
| `volksnamen-5376075.json` | `/species/5376075/vernacularNames?limit=300` | nur Einträge in Deutsch und Englisch und drei weitere, `count` angepasst |

Die Daten stammen aus dem GBIF Backbone (CC BY 4.0) und den dort verknüpften Checklisten.
| `umkreis-10km.json` | `/occurrence/search?geoDistance=52.525,13.425,10km&taxon_key=7707728&basis_of_record=HUMAN_OBSERVATION&year=2001,2026&limit=0&facet=speciesKey&facetLimit=5` | keine |
| `geokodierung.json` | `/geocode/reverse?lat=52.525&lng=13.425` | keine |
| `monate-5376075.json` | `/occurrence/search?country=DE&taxon_key=5376075&basis_of_record=HUMAN_OBSERVATION&limit=0&facet=month&facetLimit=12` | keine |

# Geodaten

`make geodaten` importiert die Schutzgebiete des Bundesamtes für Naturschutz (BfN) aus dem WFS in die Datenbank und schreibt in der Entwicklung `schutzgebiete/manifest.json` mit Quelle, Dienst, Lizenz (dl-de/by-2-0), Zitierweise, Abrufzeit, Zahl der Objekte je Ebene und Prüfsumme der Antworten. Die Umrisse selbst liegen nur in der Datenbank, nicht im Repository.

Die Landbedeckung aus ESA WorldCover braucht keinen Import. Die Anwendung liest sie bei Bedarf über Bereichsabfragen und hält die gelesenen Teile im Zwischenspeicher (`docs/lebensraum.md`).

Im Container schreibt `feldblick geodaten schutzgebiete` das Manifest ohne `--manifest` nach `DATA_DIR/geodaten/schutzgebiete/manifest.json`, weil das Arbeitsverzeichnis dort schreibgeschützt ist.

# Nachgebaute WFS-Antwort

`getfeature-naturschutzgebiete.json` ist eine von Hand gebaute Antwort auf eine
WFS-2.0-Anfrage `GetFeature` mit `OUTPUTFORMAT=application/json`, im GeoJSON-Format,
wie es verbreitete WFS-Server ausgeben (`totalFeatures`, `numberMatched`,
`numberReturned`, `crs`). Sie ist keine Aufzeichnung des Dienstes des BfN, weil der
Dienst aus der Entwicklungsumgebung nicht erreichbar war. Gebiete, Namen und
Kennungen sind erfunden.

Die Datei prüft drei Fälle des Imports: ein Gebiet als Polygon in der Folge Länge,
Breite, ein Gebiet als MultiPolygon in der Folge Breite, Länge und ein Objekt ohne
Geometrie, das übersprungen wird.

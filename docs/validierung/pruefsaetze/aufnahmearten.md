# Datenblatt Aufnahmearten

Kennung `aufnahmearten`, Manifest `daten/pruefsaetze/aufnahmearten/manifest.json`.

## Zweck

Bildzuordnung in Nahaufnahme, Draufsicht, Schrägaufnahme, Landschaft und Luftbild.

## Herkunft

Nahaufnahmen aus Satz 1, Draufsichten aus dem Eindhoven Wildflower Dataset (andere Landschaftstypen als in Satz 4), Luftbilder aus Satz 2, Schrägaufnahmen und Landschaften aus Kategorien von Wikimedia Commons mit offener Lizenz.

- Wikimedia Commons. Lizenz je Datei, hier nur offene Lizenzen ohne NC und ND. Zitiert als „Wikimedia Commons, Urheber und Lizenz je Datei im Manifest“.
- Eindhoven Wildflower Dataset. Lizenz CC-BY-4.0. Zitiert als „Schouten, G., Michielsen, B. S. H. T., Gravendeel, B. (2024). Eindhoven Wildflower Dataset. DataverseNL, doi:10.34894/U4VQJ6, Version 1“.
- Sätze pflanzen-de-2026 und baumkronen-neon. Lizenz CC0 1.0, CC BY 4.0. Zitiert als „Datenblätter der Sätze pflanzen-de-2026 und baumkronen-neon“.

## Auswahlverfahren

Je Klasse Kandidaten aus den genannten Quellen. Das Label kommt aus der Quelle oder Kategorie und wurde in einer Sichtprüfung auf Übersichtsbildern bestätigt, geändert oder verworfen. Die Entscheidungen stehen in `sichtpruefung.json`. Die Labels sind vorläufig, bis eine Fachperson sie bestätigt.

## Zahlen des gebauten Satzes

| Angabe | Wert |
|---|---|
| Einträge | 278 |
| Kalibrierteil | 112 |
| Prüfteil | 166 |
| Gebaut | 01.12.2026 22:12 UTC |
| Startwert | 20261201 |
| Codeversion | 0.1.0 |
| kandidaten | 305 |
| je klasse | AERIAL 56, CLOSEUP 54, LANDSCAPE 64, OBLIQUE 49, TOPDOWN 55 |
| sichtpruefung | bestaetigt 240, geaendert 38 |
| verworfen | 27 |
| lizenz abgewiesen | OBLIQUE 5, LANDSCAPE 2 |
| eintraege | 278 |

## Lizenzverteilung

| Lizenz | Einträge |
|---|---|
| CC-BY-2.0 | 8 |
| CC-BY-2.5 | 1 |
| CC-BY-3.0 | 12 |
| CC-BY-4.0 | 150 |
| CC-BY-SA-2.0 | 8 |
| CC-BY-SA-2.5 | 1 |
| CC-BY-SA-3.0 | 39 |
| CC-BY-SA-4.0 | 33 |
| CC0-1.0 | 21 |
| PD | 5 |

## Bekannte Verzerrungen

Die Grenze zwischen Schrägaufnahme und Landschaft ist fließend. Bilder aus Commons sind oft sorgfältig gestaltet und zeigen mehr Himmel als Fotos aus Erhebungen. Draufsichten stammen alle aus einer Quelle mit gleicher Kamera.

## Risiko, dass Bilder im Training der Modelle vorkamen

SigLIP 2 ist auf Bildern aus dem Netz trainiert. Fotos aus Commons können darin vorkommen. Für die Zuordnung ohne eigenes Training ist das ein geringes Risiko, weil die Klassen nicht als Labels gelernt wurden.

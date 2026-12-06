# Hauptweg gegen die Demo mit echtem Modell

Lauf vom 02.12.2026 gegen die Demo aus `make demo` mit Analyse und Sprachmodell auf der CPU. Mit echtem Modell auf CPU gemessen, eine einzelne Aufnahme, keine Kennzahl über einen Prüfsatz.

## Ablauf

1. Projekt und Erhebung über die Schnittstelle angelegt, ein neues Foto einer Sumpfdotterblume hochgeladen, das nicht zu den Demofotos gehört.
2. Bildzuordnung und Artbestimmung liefen im Analyse-Worker der Demo mit SigLIP 2 und BioCLIP 2 (Revision `2957b322090f9cb17ae72c71981c7218a28d81e0`) auf der CPU.
3. Der erste Kandidat war *Caltha palustris*, die richtige Art. Die Werte waren nicht kalibriert, weil die Demo keinen übernommenen Validierungslauf trägt, und sind in der Oberfläche als Modellwerte gekennzeichnet.
4. Die Art wurde in der Begutachtung bestätigt.
5. Der Export der Erhebung als Darwin-Core-Archiv mit Fotos endete erfolgreich.

## Dauer

Vom Hochladen bis zum fertigen Export vergingen 8273 Sekunden. Die Zeit gehört nicht zur Analyse dieses Fotos allein. Vor dem Foto standen die Aufträge der Demofotos in der Warteschlange, und der erste Auftrag der Artbestimmung berechnet einmalig die Textmerkmale aller 4000 Arten der Kandidatenliste. Laufzeiten je Bild nennt der Bericht der CPU-Messung.

## Weitere Prüfungen am selben Tag

- Die Demo startet aus einem frischen Klon mit `make demo`.
- Nach `make demo-ende` und erneutem Start waren Konten, Projekte, Fotos und Ergebnisse vorhanden.
- Kein Container der Demo lief als root, geprüft an den laufenden Containern und dauerhaft mit `test_lieferung.py::test_abbilder_ohne_root`.

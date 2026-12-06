# Kalibrierung der Artbestimmung

Alle Zahlen auf dieser Seite sind mit echtem Modell auf CPU gemessen. Auf der GPU ist keine Kalibrierung gemessen. Die Temperatur eines Modells hängt nicht vom Gerät ab, weil die Rohwerte auf CPU und GPU bis auf Rundung gleich sind. Deshalb gilt die auf der CPU bestimmte Temperatur von BioCLIP 2.5 auch auf der GPU.

## Je Modell eine eigene Fassung

BioCLIP 2 rechnet auf der CPU und auf der Webinstanz, BioCLIP 2.5 auf der GPU (E-284). Die Worker liefern Rohwerte. Die Anwendung teilt sie durch die Temperatur des Modells, das sie geliefert hat, und bildet daraus Wahrscheinlichkeiten und Vorhersagemengen. Im Modellregister ist dafür je Modell eine Fassung aktiv. Eine neue Fassung für BioCLIP 2 lässt die von BioCLIP 2.5 unberührt (E-290).

## Mitgelieferte Kalibrierung

Die Datei `config/kalibrierung/artbestimmung.json` enthält für beide Modelle Temperatur, Konformitätswerte des Kalibrierteils, Schwellen bei 80, 90 und 95 Prozent, Gewicht und Konformitätswerte mit Vorwissen sowie Prüfsatz, Version, Lauf und Artengruppe. Der Server spielt beim Start einen Eintrag ein, wenn das Modell noch keinen im Register hat. Vorhandene Fassungen bleiben unverändert, auch abgeschaltete. Gegen den Simulator spielt er nichts ein, weil dessen Werte nicht von einem echten Modell stammen. So startet eine GPU-Instanz mit BioCLIP 2.5 kalibriert, ohne dass zuerst ein Lauf übernommen werden muss.

| Modell | Lauf | Prüfsatz | Kalibrierteil | Temperatur | Gewicht des Vorwissens |
|---|---|---|---|---|---|
| BioCLIP 2 | [`9e3596a4`](laeufe/artbestimmung-pflanzen-de-2026-cpu-3/bericht.md) | `pflanzen-de-2026` 20261201 | 1116 Bilder | 0,616 | 1,00 |
| BioCLIP 2.5 | [`dd067700`](laeufe/artbestimmung-pflanzen-de-2026-bioclip25-cpu-1/bericht.md) | `pflanzen-de-2026` 20261201 | 1116 Bilder | 1,577 | 0,75 |

Die Datei entsteht aus den gespeicherten Rohwerten der Läufe, ohne dass ein Modell neu rechnet:

```
feldblick validierung kalibrierung-ausliefern --lauf <Lauf BioCLIP 2> --lauf <Lauf BioCLIP 2.5>
```

## Wirkung auf dem Prüfteil

Die Temperatur stammt aus dem Kalibrierteil, gemessen wird auf den 1674 Bildern des Prüfteils. In Klammern steht das 95-%-Intervall aus 1000 Bootstrap-Stichproben.

| Modell | ECE vor der Kalibrierung | ECE nach der Kalibrierung |
|---|---|---|
| BioCLIP 2 | 0,075 (0,064 bis 0,087) | 0,026 (0,021 bis 0,039) |
| BioCLIP 2.5 | 0,021 (0,016 bis 0,032) | 0,013 (0,010 bis 0,024) |

BioCLIP 2 ist ohne Kalibrierung zu unsicher. Seine Temperatur unter 1 schärft die Wahrscheinlichkeiten, die Intervalle vorher und nachher überschneiden sich nicht. BioCLIP 2.5 ist ohne Kalibrierung zu sicher. Seine Temperatur über 1 glättet die Wahrscheinlichkeiten. Der Fehler sinkt von 0,021 auf 0,013, die Intervalle überschneiden sich aber. Auf diesem Prüfteil ist die Verbesserung für BioCLIP 2.5 deshalb nicht gesichert. Sie schadet auch nicht. Ohne eigene Temperatur würde BioCLIP 2.5 auf der GPU mit der Temperatur von BioCLIP 2 rechnen und dadurch deutlich zu sicher werden, wenn beide Modelle eine Fassung teilten.

## Grenzen

- Kalibriert ist nur für Gefäßpflanzen auf der Liste `pflanzen-de`. Für andere Artengruppen gilt eine Bestimmung als nicht kalibriert (E-251).
- Die Prüfbilder stammen aus GBIF und Pl@ntNet. Fotos aus einer Erhebung können anders aussehen. Ein Nachtest auf dem Begutachtungs-Prüfsatz zeigt, ob die Kalibrierung dort trägt (`docs/qualitaet.md`).
- Die Abdeckung der Vorhersagemengen behandelt `docs/validierung/messung-cpu.md`.

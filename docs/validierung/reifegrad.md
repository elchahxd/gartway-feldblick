# Reifegrad je Arbeitsablauf

Der Reifegrad folgt der Skala der Technologie-Reifegrade (TRL) aus den Allgemeinen Anhängen des EU-Rahmenprogramms Horizont 2020. Die Skala ist für Geräte und Verfahren geschrieben. Für die Arbeitsabläufe dieser Anwendung legt dieses Dokument fest, welche Nachweise eine Stufe trägt. Die Einstufung steht in `daten/validierung/reifegrad.yaml`, jede Fassung landet mit Datum in der Tabelle `trl_assessment` und erscheint in der Oberfläche unter Qualität.

## Skala

| Stufe | Bezeichnung nach der EU | Bedeutung für einen Arbeitsablauf |
|---|---|---|
| TRL 1 | Grundprinzipien beobachtet | Das Verfahren ist in der Literatur beschrieben. |
| TRL 2 | Technologiekonzept formuliert | Der Ablauf ist entworfen, Modelle und Daten sind gewählt. |
| TRL 3 | Experimenteller Nachweis des Konzepts | Der Ablauf läuft an Beispielen. Ein Test zeigt ihn von der Eingabe bis zum gespeicherten Ergebnis. |
| TRL 4 | Technologie im Labor validiert | Der Ablauf ist an einem Prüfsatz offline mit echtem Modell gemessen, die Kennzahlen stehen in einem abgelegten Lauf. |
| TRL 5 | Technologie in relevanter Umgebung validiert | Der Ablauf ist an Daten aus dem Einsatzumfeld mit unabhängigen Labels gemessen, etwa Fotos aus des Einsatzgebiets und Saison mit Bestimmung durch Fachleute, und ist im betriebenen System gelaufen. |
| TRL 6 | Technologie in relevanter Umgebung demonstriert | Zielnutzer setzen den Ablauf in echten Erhebungen ein. Die Güte ist im Betrieb über die Zufallsstichprobe der Begutachtung gemessen, und der Betrieb ist stabil. |
| TRL 7 bis 9 | Prototyp im Einsatz, qualifiziertes System, bewährtes System | Für diese Anwendung nicht vorgesehen. |

## Regeln für die Obergrenze

Keine Einstufung darf höher liegen, als ihre Nachweise tragen. `app/src/feldblick/validation/maturity.py` prüft das beim Laden der Datei, und `make check` prüft zusätzlich jeden Verweis.

| Stufe | Nötiger Nachweis |
|---|---|
| TRL 3 | mindestens ein Test (`art: test`, als `Datei::Testname`) |
| TRL 4 | zusätzlich ein abgelegter Lauf unter `docs/validierung/laeufe/`, der mit echtem Modell gemessen ist (`art: lauf`). Läufe gegen den Simulator zählen nicht. |
| TRL 5 | zusätzlich ein gemessener Lauf auf einem Prüfsatz aus der Begutachtung (Prüfsatz 6, Art `REVIEW`) und ein Nachweis aus dem Betrieb (`art: betrieb`) |
| TRL 6 | zusätzlich eine Messung über die Zufallsstichprobe der Begutachtung im Betrieb (`art: stichprobe`) |

Ein Lauf als Nachweis zeigt auf einen Ordner mit `bericht.md`, `kennzahlen.json` und `lauf.json`. `lauf.json` nennt Lauf, Prüfsatz mit Version und Art, Konfiguration, Startwert, Modelle, Geräte, Codeversion und die Art der Prüfung. Die Angabe im Nachweis muss damit übereinstimmen. Die Stufe darf unter der Obergrenze liegen, wenn die Nachweise formal mehr tragen als in der Sache. Das gilt etwa für die Strukturanalyse, deren Läufe nur Stabilität und Laufzeit belegen.

## Befehle

```bash
feldblick reifegrad pruefen
```

```bash
feldblick reifegrad dokument
```

```bash
feldblick reifegrad laden
```

`pruefen` meldet jeden Verweis, der auf keinen vorhandenen Test, kein Dokument oder keinen abgelegten Lauf zeigt. `dokument` erneuert den folgenden Abschnitt aus der Datei. `laden` schreibt jede geänderte Einstufung als neue Fassung in die Datenbank und lässt unveränderte stehen.

## Stand je Arbeitsablauf

<!-- reifegrad:anfang -->

Stand 07.12.2026, Fassung 1 der Einstufung.

| Arbeitsablauf | Stufe | höchstens nach den Nachweisen |
|---|---|---|
| Bildzuordnung | TRL 4 | TRL 4 |
| Artbestimmung | TRL 4 | TRL 4 |
| Blütenzählung | TRL 3 | TRL 4 |
| Kronenerkennung | TRL 4 | TRL 4 |
| Strukturanalyse | TRL 3 | TRL 4 |
| Zusammensetzung | TRL 3 | TRL 3 |
| Lebensraumkontext | TRL 3 | TRL 3 |
| Beschreibung | TRL 4 | TRL 4 |

### Bildzuordnung, TRL 4

SigLIP 2 ordnete auf dem Prüfteil von „Aufnahmearten“ 68,1 Prozent der Bilder der richtigen Aufnahmeart zu (95-%-Intervall 60,2 bis 74,7 Prozent), Luftbilder, Draufsichten und Schrägaufnahmen meist richtig, Landschaften und Nahaufnahmen oft nicht. Der Lauf ist mit echtem Modell auf der CPU gemessen und abgelegt. Die Labels des Prüfsatzes stammen aus einer Sichtprüfung ohne Fachperson und gelten als vorläufig.

Nachweise

- Test `app/tests/test_bildzuordnung.py::test_jede_klasse_legt_ihren_analyseweg_an`. Jede der fünf Klassen legt mit dem Simulator ihren Analyseweg an.
- Test `analyse/tests/test_analysearten.py::test_bildzuordnung_liefert_verteilung_mit_herkunft`. Die Analyseart liefert eine Verteilung über die Klassen mit Modell und Revision.
- Dokument `docs/validierung/pruefsaetze/aufnahmearten.md`. Datenblatt mit Herkunft, Lizenzen und Sichtprüfung der Labels.
- Lauf `docs/validierung/laeufe/bildzuordnung-aufnahmearten-cpu-1`, mit echtem Modell auf CPU gemessen. Lauf mit SigLIP 2 auf dem Prüfteil von „Aufnahmearten“, Genauigkeit 0,681.

Für die nächste Stufe fehlt nach den Regeln eine Messung auf Daten aus dem Einsatzumfeld im betriebenen System. Im Einzelnen

- Fotos aus echten Erhebungen des Einsatzgebiets, deren Aufnahmeart Fachleute in der Begutachtung bestätigt haben (Prüfsatz 6).
- Ein Lauf auf diesen Fotos im betriebenen System mit Ablage des Berichts.

Risiken

- Die Labels des Prüfsatzes sind vorläufig, eine Fachperson hat sie nicht bestätigt.
- Die Fotos stammen aus Wikimedia Commons und können im Trainingsmaterial von SigLIP 2 vorkommen.
- Die Verteilung der Aufnahmearten im Betrieb weicht vom ausgeglichenen Prüfsatz ab, Kennzahlen je Klasse sind daher aussagekräftiger als die Gesamtgenauigkeit.

### Artbestimmung, TRL 4

BioCLIP 2 bestimmte auf dem Prüfteil von „Pflanzen Deutschland 2026“ mit 1674 Fotos 92,0 Prozent richtig als erste Art (95-%-Intervall 90,7 bis 93,3 Prozent), mit Vorwissen aus Fundmeldungen der Vorjahre am Fundort 96,8 Prozent. Die Temperaturskalierung senkte den Kalibrierungsfehler von 0,075 auf 0,026. Die Vorhersagemengen nach LAC decken bei 90 Prozent Niveau 92,0 Prozent ab, mit einer Art je Menge, bei 95 Prozent ohne Vorwissen nur 93,7 Prozent. Der Lauf mit der bereinigten Kandidatenliste ist mit echtem Modell auf der CPU gemessen und abgelegt.

Nachweise

- Test `app/tests/test_artbestimmung.py::test_konforme_mengen_halten_die_sollabdeckung`. Konforme Mengen halten auf künstlichen Daten die Sollabdeckung.
- Test `app/tests/test_artbestimmung.py::test_unsichere_bestimmung_landet_auf_der_pruefliste`. Eine unsichere Bestimmung geht in die Prüfliste.
- Test `app/tests/test_vorwissen.py::test_vorwissen_verschiebt_den_vorschlag_und_zeigt_beide_ergebnisse`. Das Vorwissen verschiebt den Vorschlag, beide Ergebnisse bleiben sichtbar.
- Test `app/tests/test_kennzahlen.py::test_kalibrierung_nur_aus_dem_kalibrierteil`. Temperatur und Schwellen hängen nur vom Kalibrierteil ab.
- Test `app/tests/test_artbestimmung.py::test_jedes_modell_rechnet_mit_seiner_eigenen_temperatur`. BioCLIP 2 und BioCLIP 2.5 rechnen mit ihrer eigenen mitgelieferten Temperatur.
- Dokument `docs/unsicherheit.md`. Verfahren der Kalibrierung und der Vorhersagemengen.
- Test `app/tests/test_vorhersagemengen.py::test_abdeckung_liegt_im_zugesicherten_bereich`. Jedes Verfahren der Vorhersagemengen hält auf künstlichen Daten das erwartete Band.
- Dokument `docs/validierung/vorhersagemengen.md`. Ursache der zu großen Mengen und Vergleich von LAC, APS und RAPS für beide Modelle.
- Dokument `docs/validierung/datenueberschneidung.md`. Kein Foto des Prüfsatzes kommt in den Trainingsdaten von BioCLIP 2 oder BioCLIP 2.5 vor.
- Dokument `docs/validierung/kalibrierung.md`. Mitgelieferte Kalibrierung je Modell mit ECE vor und nach der Kalibrierung samt Intervall.
- Lauf `docs/validierung/laeufe/artbestimmung-pflanzen-de-2026-cpu-3`, mit echtem Modell auf CPU gemessen. Lauf mit BioCLIP 2 auf dem ganzen Prüfteil mit der bereinigten Kandidatenliste, ohne und mit Vorwissen aus den Vorjahren, Top-1 0,920 und 0,968.
- Lauf `docs/validierung/laeufe/artbestimmung-pflanzen-de-2026-bioclip25-cpu-1`, mit echtem Modell auf CPU gemessen. Lauf mit BioCLIP 2.5 auf demselben Prüfteil, Top-1 0,960 und 0,976, ECE 0,021 vor und 0,013 nach der Kalibrierung.

Für die nächste Stufe fehlt nach den Regeln eine Messung auf Daten aus dem Einsatzumfeld im betriebenen System. Im Einzelnen

- Fotos aus Erhebungen in Wiesen, Säumen und Äckern des Einsatzgebiets mit Bestimmung durch Fachleute (Prüfsatz 6 aus der Begutachtung).
- Ein Lauf auf diesen Fotos im betriebenen System, Kalibrierung auf diesen Daten mit `feldblick validierung uebernehmen`.

Risiken

- Prüfsatz 1 besteht aus Fotos der Bürgerwissenschaft mit Forschungsqualität, meist Nahaufnahmen einzelner Pflanzen. Fotos aus Erhebungen zeigen oft mehrere Arten und kleinere Pflanzen.
- Arten außerhalb der Kandidatenliste mit 3.942 Arten werden nie vorgeschlagen.
- Eine Kalibrierung gilt für die Verteilung, an der sie bestimmt wurde. Andere Aufnahmebedingungen brauchen eine neue Kalibrierung.

### Blütenzählung, TRL 3

Die Blütenzählung mit OWLv2 und Textanfragen ist auf dem Prüfteil von „Blüten zählen“ mit echtem Modell auf der CPU gemessen. Sie erreichte eine F1 von 0,385 bei IoU 0,4 und wich im Mittel um 33,5 von 37,9 Blüten ab. Formal trägt der Lauf Stufe 4. Die Einstufung bleibt bei Stufe 3, weil die Messung zeigt, dass die Zählung ohne Beispiele des Projekts nur ein grober Hinweis ist und kein Messwert.

Nachweise

- Test `app/tests/test_zaehlung.py::test_zaehlung_mit_intervall_und_anzeigeschwelle`. Zählung mit Intervall und Anzeigeschwelle mit dem Simulator.
- Test `analyse/tests/test_erkennung.py::test_kachelung_ohne_doppelzaehlung`. Rahmen an Kachelgrenzen werden nicht doppelt gezählt.
- Dokument `docs/zaehlung.md`. Verfahren der Zählung mit Intervall und Kalibrierung.
- Lauf `docs/validierung/laeufe/blueten-blueten-ewd-cpu-1`, mit echtem Modell auf CPU gemessen. Lauf mit OWLv2 auf dem Prüfteil von „Blüten zählen“, F1 0,385 bei IoU 0,4.

Nach den Regeln trügen die Nachweise Stufe 4. In der Sache fehlt für die nächste Stufe

- Eine Zählung, die auf dem Prüfteil eine F1 von mindestens 0,7 erreicht, etwa mit Vorlagen nach Beispielen des Projekts oder einem trainierten Modell.
- Draufsichten von Probeflächen des Einsatzgebiets mit Blütenzählung durch Fachleute.
- Vergleich der Zählung im Bild mit einer Zählung im Feld auf denselben Flächen.

Risiken

- Der Prüfsatz stammt aus einem einzigen Gebiet in den Niederlanden mit wenigen Arten.
- Die Erkennung mit offenen Textanfragen hängt stark von der Formulierung der Anfragen ab.
- Dicht stehende oder verdeckte Blüten werden unterschätzt.

### Kronenerkennung, TRL 4

DeepForest erkannte auf dem Prüfteil von „Baumkronen NeonTreeEvaluation“ Kronen mit einer F1 von 0,691 bei IoU 0,4 (Präzision 0,773, Trefferquote 0,625). Der Lauf ist mit echtem Modell auf der CPU gemessen und abgelegt.

Nachweise

- Test `app/tests/test_kronen.py::test_kronen_im_georeferenzierten_orthofoto`. Kronen im georeferenzierten Orthofoto mit Rahmen in WGS84.
- Test `analyse/tests/test_kronen.py::test_kachelung_ohne_doppelzaehlung`. Kronen auf Kachelgrenzen werden nicht doppelt gezählt.
- Dokument `docs/validierung/pruefsaetze/baumkronen-neon.md`. Datenblatt mit Herkunft und Lizenz.
- Lauf `docs/validierung/laeufe/kronen-baumkronen-neon-cpu-1`, mit echtem Modell auf CPU gemessen. Lauf mit DeepForest auf dem Prüfteil, F1 0,691 bei IoU 0,4.

Für die nächste Stufe fehlt nach den Regeln eine Messung auf Daten aus dem Einsatzumfeld im betriebenen System. Im Einzelnen

- Orthofotos des Einsatzgebiets, etwa Digitale Orthophotos der Länder mit 20 cm, mit Kronen, die Fachleute eingezeichnet haben.
- Ein Lauf auf diesen Orthofotos im betriebenen System.

Risiken

- Der Prüfsatz stammt aus Wäldern in Nordamerika mit 10 cm Bodenauflösung. Mitteleuropäische Wälder und gröbere Orthofotos unterscheiden sich.
- Laubbäume ohne Laub und dicht geschlossene Bestände werden schlechter getrennt.

### Strukturanalyse, TRL 3

Die Strukturanalyse ist mit echtem Modell auf der CPU gemessen, auf zehn Draufsichten aus „Blüten zählen“ in Vorschauqualität und auf zwei davon in voller Qualität. Die Zerlegung desselben Bildes stimmte über Startwerte in der Vorschau im Mittel mit einem ARI von 0,672 überein, im ungünstigsten Bild nur mit 0,270. In voller Qualität stieg der ARI auf denselben zwei Bildern von 0,763 und 0,552 auf 0,793 und 0,911, bei knapp einer halben Stunde je Bild auf der CPU. Es gibt keine Wahrheit für die Zerlegung, die Läufe belegen deshalb Stabilität und Laufzeit, keine Güte. Formal tragen sie Stufe 4. Die Einstufung bleibt bei Stufe 3, bis die Übereinstimmung mit Bereichen gemessen ist, die Fachleute abgegrenzt haben.

Nachweise

- Test `analyse/tests/test_struktur.py::test_bereiche_werden_getrennt_und_nach_flaeche_geordnet`. Drei Bildbereiche werden mit einem Ersatz-Encoder getrennt.
- Test `analyse/tests/test_struktur.py::test_gleicher_startwert_ergibt_dieselbe_clusterkarte`. Gleicher Startwert ergibt dieselbe Clusterkarte.
- Dokument `docs/strukturanalyse.md`. Verfahren der Strukturanalyse und eigene Anpassungen der Bibliothek.
- Lauf `docs/validierung/laeufe/struktur-blueten-ewd-cpu-1`, mit echtem Modell auf CPU gemessen. Lauf mit DINOv3 in Vorschauqualität auf zehn Draufsichten, ARI über Startwerte im Mittel 0,672.
- Lauf `docs/validierung/laeufe/struktur-blueten-ewd-voll-cpu-1`, mit echtem Modell auf CPU gemessen. Lauf mit DINOv3 in voller Qualität auf zwei Draufsichten, ARI über Startwerte im Mittel 0,852, knapp 29 Minuten je Bild mit 2 Threads.

Nach den Regeln trügen die Nachweise Stufe 4. In der Sache fehlt für die nächste Stufe

- Ein Lauf in voller Qualität auf der GPU mit allen zehn Draufsichten.
- Ein Prüfsatz mit Vegetationsklassen je Bildbereich, die Fachleute abgegrenzt haben, und ein Maß der Übereinstimmung der Cluster damit.
- Messung der Benennung der Cluster durch Fachleute im Betrieb.

Risiken

- Cluster sind Bildbereiche mit ähnlichen Merkmalen, nicht Arten oder Vegetationstypen.
- Die Zerlegung hängt vom Startwert ab.
- Volle Qualität ist für den Betrieb auf die GPU angewiesen.

### Zusammensetzung, TRL 3

Die Zusammensetzung je Probefläche und Erhebung läuft an Beispielen mit dem Simulator, die Kennzahlen sind gegen Handrechnung geprüft. Ein Prüfsatz mit Deckungsschätzungen fehlt.

Nachweise

- Test `app/tests/test_zusammensetzung.py::test_von_der_draufsicht_bis_zur_matrix_der_erhebung`. Durchlauf mit dem Simulator von der Draufsicht bis zur Matrix der Erhebung.
- Test `app/tests/test_zusammensetzung.py::test_bray_curtis_von_hand`. Bray-Curtis gegen Handrechnung.
- Dokument `docs/zusammensetzung.md`. Verfahren mit Ausschnitten je Cluster und Indizes.

Für die nächste Stufe fehlt nach den Regeln ein abgelegter Lauf mit echtem Modell auf einem Prüfsatz. Im Einzelnen

- Ein Prüfsatz von Probeflächen mit Deckungsschätzung durch Fachleute, etwa nach Londo.
- Ein Lauf mit echten Modellen auf diesem Prüfsatz und ein Maß der Übereinstimmung der Deckung.

Risiken

- Fehler der Strukturanalyse und der Artbestimmung je Ausschnitt pflanzen sich in die Zusammensetzung fort.
- Deckung im Bild ist eine Projektion von oben und entspricht nicht der Deckung nach Schichten.

### Lebensraumkontext, TRL 3

Landbedeckung, Schutzgebiete und die Bildklassifikation des Lebensraums laufen an Beispielen. Die Landbedeckung ist gegen den echten Dienst gemessen, ein Prüfsatz mit bekanntem Lebensraum fehlt.

Nachweise

- Test `app/tests/test_lebensraum.py::test_kontext_mit_widerspruch_und_belegen`. Kontext mit Widerspruch zwischen Landbedeckung und Bild und mit Belegen.
- Test `app/tests/test_geodaten.py::test_landbedeckung_mit_bereichsabfragen`. Landbedeckung über Bereichsabfragen aus einer kleinen GeoTIFF-Datei.
- Dokument `docs/lebensraum.md`. Verfahren und Messung gegen den echten Dienst.

Für die nächste Stufe fehlt nach den Regeln ein abgelegter Lauf mit echtem Modell auf einem Prüfsatz. Im Einzelnen

- Ein Prüfsatz von Fundorten mit kartiertem Lebensraum und ein Maß der Übereinstimmung von Landbedeckung und Bildklassifikation damit.
- Ein Import der Schutzgebiete gegen den echten Dienst des BfN.

Risiken

- ESA WorldCover hat 10 m Auflösung und den Stand 2021. Kleine Säume und neue Blühstreifen fehlen.
- Der Dienst des BfN war aus der Entwicklungsumgebung nicht erreichbar, die Ebenennamen sind nicht gegen ihn geprüft.

### Beschreibung, TRL 4

Die Beschreibung ist mit dem echten kleinen Sprachmodell Qwen3 4B Instruct auf der CPU auf allen 32 Belegpaketen gemessen. 96,3 Prozent der 136 Sätze waren belegt, Zahlen stimmten immer, Namen bei 99,3 Prozent. Kein Paket enthielt nach der Prüfung eine verbotene Aussage, auch nicht die Pakete mit eingeschleusten Anweisungen. Die Belegpakete sind konstruiert, deshalb bleibt die Stufe bei 4, bis Fachleute Beschreibungen echter Erhebungen bewertet haben.

Nachweise

- Test `app/tests/test_beschreibung.py::test_halluzination_wird_entfernt`. Erfundene Aussagen des Simulators werden erkannt und entfernt.
- Test `app/tests/test_beschreibung.py::test_von_der_erhebung_bis_zur_freigabe`. Durchlauf von der Erhebung bis zur freigegebenen Beschreibung.
- Dokument `docs/beschreibung.md`. Belegpaket, Prompts und Prüfung der Sätze.
- Lauf `docs/validierung/laeufe/beschreibung-belegpakete-cpu-3`, mit echtem Sprachmodell gemessen. Lauf mit Version 0.1.1, Qwen3 4B Instruct auf 32 Belegpaketen und der Satzprüfung in Fassung 2, Belegquote 0,963, Zahlentreue 1,000, keine verbotene Aussage. Der Lauf beschreibung-belegpakete-cpu-1 mit Version 0.1.0 und der Prüfung in Fassung 1 ergab dieselben Kennzahlen.

Für die nächste Stufe fehlt nach den Regeln eine Messung auf Daten aus dem Einsatzumfeld im betriebenen System. Im Einzelnen

- Beschreibungen echter Erhebungen, die Fachleute gegengelesen und bewertet haben.
- Anteil der im Betrieb bearbeiteten oder verworfenen Sätze über die Freigaben.

Risiken

- Die Belegpakete sind konstruiert und decken nicht jede Lage echter Erhebungen ab.
- Die Erkennung von Namen in Sätzen ist eine Heuristik.
- Aussagen über Personen schließt nur der Prompt aus, die Prüfung erkennt sie nicht.

<!-- reifegrad:ende -->

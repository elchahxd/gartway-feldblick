# Strukturanalyse

Die Strukturanalyse macht die Feinstruktur der Vegetation auf einem Foto sichtbar. Sie zerlegt das Bild in überlappende Ausschnitte, beschreibt jeden Bildpunkt mit dichten Merkmalen eines Bildgrundmodells, fasst die Merkmale in wenige Achsen zusammen und gruppiert ähnliche Bildbereiche zu Clustern.

**Farben zeigen Bildmerkmale, keine Arten.** Ein Cluster ist ein Bereich mit ähnlicher Bildstruktur. Ob er einer Art, einer Wuchsform, Boden oder Schatten entspricht, entscheiden Fachleute, die Cluster benennen.

## Herkunft der Methode

Feldblick nutzt die Bibliothek vividRGB von Masahiro Ryo (MIT-Lizenz, https://github.com/masahiroryo-1988/vividRGB) in der Fassung 0.1.0. Die Fassung ist in `analyse/pyproject.toml` und im Lockfile festgeschrieben. Feldblick ruft nur die öffentliche Schnittstelle der Bibliothek auf und verändert sie nicht. Eigene Ergänzungen liegen im Adapter `analyse/src/feldblick_analyse/analyses/structure.py` und sind unten beschrieben.

## Ablauf

1. **Arbeitsgröße.** Das Foto wird in Aufnahmerichtung geladen und auf höchstens 2048 Pixel an der langen Seite verkleinert, in der Vorschauqualität auf 768 Pixel.
2. **Projektion.** vividRGB berechnet aus Merkmalen des ganzen Bildes und aus Stichproben lokaler Ausschnitte mehrerer Größen eine zentrierte PCA mit 16 Achsen (`calibrate`). Die Varimax-Drehung dieser Achsen (`varimax`) ergibt eine zweite, leichter deutbare Darstellung. Hat die Erhebung eine gemeinsame Projektion, wird sie statt einer eigenen genutzt.
3. **Dichte Merkmale.** `extract_features` schneidet überlappende quadratische Ausschnitte (5 oder 10 Prozent der kurzen Bildseite), vergrößert sie auf die Eingabegröße des Encoders, berechnet die Merkmale, mittelt auf Wunsch über vier Spiegelungen und setzt die projizierten Merkmale mit Hann-Gewichten zu einer Karte in Bildgröße zusammen.
4. **Cluster.** K-Means (`cluster_kmeans`) mit fester Clusterzahl oder automatischer Wahl über die Silhouette auf räumlich getrennten Blöcken mit der Ein-Standardfehler-Regel. Alternativ ein Gaußsches Mischmodell (`cluster_gmm`) mit Auswahl über ein verschärftes Informationskriterium.
5. **Ausgaben.** Merkmalskarte aus den ersten drei PCA-Achsen und aus den ersten drei Varimax-Achsen als RGB, Clusterkarte, Flächenanteile je Cluster, Projektion als JSON und die Angaben zum Lauf (`details.json`) mit Zahl der Ausschnitte, Schrittweite, Auswahl der Clusterzahl, Varimax-Konvergenz und Laufzeiten.

## Encoder

| Encoder | Herkunft | Lizenz | Hinweis |
|---|---|---|---|
| DINOv3 ViT-B/16 | Meta AI, `facebook/dinov3-vitb16-pretrain-lvd1689m` | DINOv3 License | Standard, mit dem vividRGB entwickelt wurde. Die Gewichte lädt der Betreiber mit eigenem Zugang. |
| DINOv2 Base | Meta AI, `facebook/dinov2-base` | Apache-2.0 | Alternative mit derselben Schnittstelle, wenn DINOv3 nicht verfügbar ist |

Das Ergebnis nennt den genutzten Encoder mit Revision. Eine gemeinsame Projektion gilt nur für Merkmale desselben Encoders. Läuft ein Worker mit einem anderen Encoder, kalibriert er neu und vermerkt `encoder_abweichend`.

## Parameter

| Parameter | Werte | Standard | Wirkung |
|---|---|---|---|
| `patch_fraction` | 0,05 oder 0,10 | 0,10 | Größe der Ausschnitte als Anteil der kurzen Bildseite. Kleinere Ausschnitte zeigen feinere Struktur. |
| `flips` | an, aus | an | Mittelung über vier Spiegelungen, glättet richtungsabhängige Artefakte und kostet die vierfache Rechenzeit |
| `method` | `kmeans`, `gmm` | `kmeans` | Verfahren der Clusterbildung |
| `clusters` | `auto` oder 2 bis 12 | `auto` | Clusterzahl. Die automatische Wahl bevorzugt Werte nahe fünf und ist keine Schätzung der Artenzahl. |
| `quality` | `voll`, `vorschau` | `voll` | Siehe unten |
| Startwert | aus dem Auftrag | | Gleicher Startwert und gleiche Eingabe ergeben dieselbe Clusterkarte |

## Vorschauqualität

Auf der CPU läuft die Strukturanalyse in einer Vorschauqualität, auch bei Aufträgen der Warteschlange GPU, die ein Worker ohne GPU übernimmt. Maßgeblich ist das Gerät des Workers. Nur der Parameter `quality: voll` erzwingt die volle Qualität auf der CPU, so wie in `config/validierung/cpu-struktur-voll.yaml`. Das Bild wird auf 768 Pixel verkleinert, die Ausschnitte werden auf 224 statt 384 Pixel gebracht und überlappen zur Hälfte statt zu drei Vierteln, Spiegelungen entfallen und die Kalibrierung nutzt weniger Stichproben. Ergebnisse dieser Qualität sind in Schnittstelle und Oberfläche mit „Vorschauqualität auf der CPU, verkleinert und ohne Spiegelungen“ gekennzeichnet. Sie zeigen grobe Strukturen und eignen sich nicht für Vergleiche mit Ergebnissen in voller Qualität.

## Eigene Anpassungen im Adapter

- **Ausschnittgröße des Encoders.** vividRGB bringt Ausschnitte für die Kalibrierung fest auf 384 Pixel. DINOv2 arbeitet mit Ausschnitten von 14 Pixeln, 384 ist kein Vielfaches davon. `PatchAligned` passt jede Eingabe auf das nächste Vielfache an (bei DINOv2 378 Pixel). Die Merkmale werden danach wie vorgesehen auf die Ausschnittgröße interpoliert.
- **Arbeitsgröße.** vividRGB rechnet in der Originalgröße. Bei Fotos mit 12 Megapixeln wären Merkmalskarte und Ausschnittzahl zu groß. Der Adapter verkleinert deshalb vorab.
- **Projektion als JSON.** PCA-Basis, Mittelwert, Farbgrenzen der PCA, Varimax-Drehung und Farbgrenzen der Varimax-Darstellung liegen in `projektion.json`. Mit derselben Datei erhalten weitere Bilder einer Erhebung dieselben Farben.
- **Ordnung der Cluster.** Cluster werden nach Flächenanteil absteigend nummeriert. Die Farben stammen aus den Paletten von Okabe und Ito und „muted“ von Paul Tol. Orange, Himmelblau und Blaugrün stehen am Ende, weil sie die Rahmen von Blüten, Insekten und Kronen tragen. So hat eine Farbe auf der Fotoseite nur eine Bedeutung (E-226).

## Kennwert der Vielfalt

Der Kennwert ist der Shannon-Index H = -Σ p ln p über die Flächenanteile der Cluster. Er heißt in der Oberfläche „Vielfalt der Bildstruktur, nicht der Arten“. Er hängt von Clusterzahl, Ausschnittgröße, Bildausschnitt, Licht und Aufnahmehöhe ab. Vergleiche sind nur zwischen Bildern mit gleicher Projektion, gleichen Parametern und ähnlicher Aufnahme sinnvoll.

## Gemeinsame Projektion einer Erhebung

`POST /api/v1/structure/{result_id}/projection` macht die Projektion eines Ergebnisses zur Projektion seiner Erhebung. Danach nutzen alle Strukturanalysen von Fotos dieser Erhebung sie, auch die automatisch angelegten. Mit `apply_to_survey` werden die übrigen Fotos der Erhebung mit denselben Parametern neu analysiert. Die Projektion geht dem Worker als Eingabe `projektion` über eine signierte Adresse zu.

Mit `share_clusters` übernimmt die Erhebung zusätzlich die Clusterzentren des Ergebnisses. Die Datei `projektion.json` enthält dazu `cluster_zentren`, die mittleren Merkmale je Cluster. Weitere Analysen mit `shared_clusters` ordnen jeden Bildpunkt dem nächsten Zentrum zu, ohne neu zu clustern, und behalten Nummern und Farben. Fehlen Zentren oder passt der Encoder nicht, clustert der Worker eigenständig und vermerkt `keine_cluster_der_erhebung` oder `encoder_abweichend`. Einzelheiten in `docs/zusammensetzung.md`.

## Ausgaben und Kacheln

Die Karten liegen als PNG in der Arbeitsgröße vor. Ab 1024 Pixel an der langen Seite legt die Anwendung zusätzlich eine Kachelpyramide im Deep-Zoom-Format an, die Clusterkarte verlustfrei. Der Bildbetrachter legt die Karten über das Foto. Schnittstellen:

- `GET /api/v1/photos/{photo_id}/structure` mit Clustern, Flächenanteilen, Kennwert, Qualität, Encoder, Gerät und Laufzeit
- `GET /api/v1/structure/{result_id}/files/{role}` für `pca`, `varimax`, `clusters`, `projection` und `details`
- `GET /api/v1/structure/{result_id}/pyramid/{role}` und `.../tiles/{role}/{level}/{tile}.webp`
- `POST /api/v1/photos/{photo_id}/structure` für eine Analyse mit eigenen Parametern

## Grenzen

- Die Merkmale stammen aus Modellen, die auf allgemeinen Fotos trainiert wurden. Ähnliche Farben und Texturen verschiedener Arten können in einem Cluster landen, eine Art kann sich je nach Licht auf mehrere Cluster verteilen.
- Schatten, Gegenlicht und Bewegungsunschärfe erzeugen eigene Cluster.
- Die automatische Clusterzahl folgt einer statistischen Vorliebe für Werte nahe fünf. Sie ist keine Aussage über die Zahl der Arten.
- Die räumlichen Blöcke der automatischen Wahl bleiben über die überlappenden Ausschnitte voneinander abhängig. Die Silhouettenwerte sind deshalb optimistisch.
- Die Güte der Trennung auf echten Fotos ist nicht geprüft. Die Messung folgt mit dem Prüfsatz der Struktur in der Validierung.

# Vegetationszusammensetzung

Aus den Clustern der Strukturanalyse von Draufsichten entsteht die Zusammensetzung einer Probefläche und einer Erhebung. Cluster sind Bereiche ähnlicher Bildstruktur. Erst die Benennung durch Fachleute macht sie zu Klassen der Vegetation.

## Vorschläge je Cluster

Nach jeder Strukturanalyse einer Draufsicht läuft im App-Worker die Aufgabe `composition`.

1. Sie liest die Clusterkarte und sucht für jeden Cluster mit mindestens 5 Prozent Fläche bis zu drei Quadrate mit 15 Prozent der kurzen Bildseite, in denen der Cluster die Mehrheit hat. Die Quadrate überlappen sich nicht. Hat ein Cluster nirgends die Mehrheit, nimmt sie das beste Quadrat mit mindestens einem Viertel Anteil.
2. Für jedes Quadrat legt sie eine Artbestimmung des Ausschnitts an. Der Anteil des Clusters im Ausschnitt steht im Auftrag (`anteil_im_ausschnitt`).
3. Mit jedem Ergebnis berechnet die Anwendung die Vorschläge des Clusters neu. Ein Vorschlag ist die mittlere Wahrscheinlichkeit eines Taxons über alle Ausschnitte des Clusters, mit der Zahl der Ausschnitte, in denen das Taxon unter den ersten zehn stand. Gespeichert werden die fünf besten.

Eine Artbestimmung löst nur die frühere Bestimmung desselben Ausschnitts für denselben Cluster ab. Haben zwei Cluster in einem Quadrat je die Hälfte, erhalten beide dasselbe Quadrat, und beide Bestimmungen bleiben bestehen. Bestimmungen eines ganzen Fotos oder eines frei gezogenen Ausschnitts lösen keine Ausschnitte für Cluster ab. Läuft die Aufgabe für ein neues Strukturergebnis, gelten die Ausschnitte früherer Ergebnisse des Fotos nicht mehr.

Die Vorschläge tragen die Herkunft `automatisch` und die Angabe, ob die Artbestimmung kalibriert war. Sie benennen den Cluster nicht. Ausschnitte für Cluster erscheinen nicht in der Prüfliste der Artbestimmung und nicht in der Liste der Artvorschläge eines Fotos, außer mit `?clusters=true`. Das Vorwissen aus Standort und Jahreszeit wird auf sie nicht angewandt, weil die Vorschläge nur der Benennung dienen. Das gilt auch, wenn die Projektleitung das Vorwissen für das Projekt ein- oder ausschaltet. Die Karte einer Erhebung zählt Ausschnitte für Cluster wie die Prüfliste nicht als unsicher. Bestimmungen von Ausschnitten, auf die eine frühere Version das Vorwissen angewandt hat, rechnet der App-Worker nach der Aktualisierung auf 0.1.1 einmal aus dem Bild allein neu, zusammen mit den Vorschlägen ihres Clusters.

## Benennung

`PUT /api/v1/structure/{result_id}/clusters/{index}` benennt einen Cluster mit genau einer Angabe.

- `cover_class` ist eine Deckungsklasse: Gräser, Kräuter in Blüte, Kräuter ohne Blüte, Gehölz, Moos, Streu, offener Boden, Schatten oder Sonstiges (`GET /api/v1/cover-classes`).
- `taxon_id` ist ein Taxon aus der Taxonomie.
- Ein leerer Aufruf entfernt die Benennung.

Schatten und Sonstiges sind keine Vegetation. Sie erscheinen in der Zusammensetzung als ausgeschlossene Anteile, nicht in Matrix, Ordination und Indizes. Nicht benannte Cluster ebenso. Jede Benennung steht im Protokoll (`cluster.benennen`).

## Gemeinsame Cluster einer Erhebung

Cluster werden je Bild gebildet und nach Fläche nummeriert. Cluster 1 in einem Bild ist deshalb nicht Cluster 1 im nächsten. Damit Cluster zwischen Probeflächen dieselbe Bedeutung haben, lassen sich Projektion und Cluster einer Erhebung gemeinsam rechnen.

`POST /api/v1/structure/{result_id}/projection` mit `share_clusters` macht Projektion und Clusterzentren dieses Ergebnisses zur Grundlage der Erhebung. Mit `apply_to_survey` werden die übrigen Fotos neu analysiert. Der Analyse-Worker ordnet jeden Bildpunkt dem nächsten Zentrum im gemeinsamen Merkmalsraum zu. Die Nummern und Farben bleiben gleich, auch wenn ein Cluster in einem Bild fehlt. Das Ergebnis trägt `shared_clusters`. Eine Benennung gilt dann für denselben Cluster in allen aktuellen Ergebnissen der Projektion und im Ergebnis, aus dem sie stammt.

Die Zentren sind die mittleren Merkmale je Cluster im Quellbild. Was im Quellbild nicht vorkommt, kann in anderen Bildern nur dem ähnlichsten vorhandenen Cluster zufallen. Das Quellbild sollte deshalb alle wichtigen Strukturen der Erhebung zeigen.

## Zusammensetzung je Probefläche

`GET /api/v1/plots/{plot_id}/composition` summiert die Flächenanteile der Cluster je benannter Klasse und mittelt über die analysierten Draufsichten der Probefläche mit gleichem Gewicht. Die Anteile sind Flächenanteile im Bild, keine Deckungsgrade im Sinne einer Vegetationsaufnahme, weil sich Schichten im Foto überdecken.

## Erhebung

`GET /api/v1/surveys/{survey_id}/composition` liefert:

- **Matrix** aus Probeflächen (Zeilen) und Klassen (Spalten) mit den Flächenanteilen. Taxa stehen vor den Deckungsklassen.
- **Bray-Curtis** zwischen Probeflächen mit mindestens einem Anteil: D = Σ|x − y| / Σ(x + y), dazu die Ähnlichkeit 1 − D.
- **Ordination** als PCA auf Hellinger-transformierten Anteilen (Wurzel der relativen Anteile je Zeile) ab drei Probeflächen und zwei Klassen, mit erklärtem Varianzanteil, Koordinaten und Ladungen. Das Vorzeichen jeder Achse ist so festgelegt, dass die betragsgrößte Ladung positiv ist.
- **Indizes** je Probefläche und über die mittlere Zusammensetzung der Erhebung: Klassenzahl, Shannon-Index H = −Σ p ln p, Simpson-Index 1 − Σ p² und Gleichmäßigkeit H / ln S.

Die Indizes heißen in Schnittstelle und Oberfläche „Vielfalt über die benannten Klassen“. Sind alle Klassen Taxa, heißen sie „Vielfalt über die benannten Taxa“. Sammelklassen wie Gräser umfassen viele Arten, die Werte sind dann keine Artenvielfalt.

NMDS ist nicht umgesetzt. Die einzige verbreitete Umsetzung mit erlaubter Lizenz für Python liegt in scikit-learn, das die Anwendung sonst nicht braucht. Für wenige Probeflächen und Klassen zeigt die PCA auf Hellinger-Anteilen dieselben Gradienten.

## Grenzen

- Die Vorschläge je Cluster sind so gut wie die Artbestimmung auf kleinen Ausschnitten. Ausschnitte mit gemischten Pflanzen ergeben flache Verteilungen.
- Flächenanteile im Bild hängen von Aufnahmehöhe, Licht und Jahreszeit ab. Vergleiche sind nur zwischen ähnlich aufgenommenen Draufsichten sinnvoll.
- Ob Cluster echten Vegetationsklassen entsprechen, ist nicht geprüft. Die Messung folgt mit dem Prüfsatz der Struktur in der Validierung.

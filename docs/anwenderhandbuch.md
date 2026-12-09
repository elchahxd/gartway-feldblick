# Anwenderhandbuch

Dieses Handbuch führt durch die Arbeit mit Feldblick, vom Anlegen einer Erhebung bis zum Lesen der Ergebnisse. Es richtet sich an Fachleute, die Fotos erheben und auswerten. Die Begutachtung unsicherer Ergebnisse beschreibt das [Begutachtungshandbuch](begutachtungshandbuch.md).

Die Bilder stammen aus einer Demonstration mit Fotos aus offenen Quellen. Die Ergebnisse darin hat der Analyse-Simulator erzeugt, sie zeigen die Oberfläche und sagen nichts über die Güte eines Modells. Wie gut die Modelle auf echten Fotos abschneiden, steht im Bereich Qualität und in `docs/validierung/`.

## Rollen

Was ein Konto sehen und tun darf, folgt aus seinen Rollen und aus der Mitgliedschaft im Projekt. Ein Konto kann mehrere Rollen haben.

| Rolle | Aufgaben in diesem Handbuch |
|---|---|
| Erfassung | Fotos hochladen, Ergebnisse lesen, Analysen anfordern |
| Projektleitung | Erhebungen anlegen und Mitglieder aufnehmen |
| Begutachtung | Ergebnisse bestätigen und korrigieren, siehe Begutachtungshandbuch |
| Administration | Projekte und Konten anlegen, Einstellungen der Instanz |

## Erhebung anlegen

Eine Erhebung gehört zu einem Projekt und beschreibt einen Durchgang im Gelände mit Methode, Gebiet und Probeflächen.

1. Öffnen Sie unter **Projekte** das Projekt und wählen Sie **Neue Erhebung**. Die Schaltfläche sehen Konten mit der Rolle Projektleitung.
2. Im Schritt **Angaben** tragen Sie **Name**, **Methode**, **Stichprobenplan**, **Beginn**, **Ende**, **Größe der Probefläche in m²** und **Beobachtende** ein. Die Größe der Probefläche ist die Grundlage für Dichte und Hochrechnung. Mit **Weiter** geht es zum Gebiet.

![Assistent Neue Erhebung im Schritt Angaben mit Name, Methode, Stichprobenplan, Zeitraum, Größe der Probefläche und Beobachtenden](bilder/handbuch/erhebung-angaben.png)

3. Im Schritt **Gebiet** zeichnen Sie das Gebiet auf der Karte. **Gebiet zeichnen** startet die Eingabe, jeder Klick setzt einen Eckpunkt, **Fläche schließen** beendet sie. Alternativ lädt **GeoJSON laden** ein Polygon aus einer Datei. Mit dem Stichprobenplan **Ohne Plan** ist das Gebiet freiwillig, und **Erhebung anlegen** speichert die Erhebung sofort.

![Schritt Gebiet mit einem aus GeoJSON geladenen Gebiet auf der Grundkarte](bilder/handbuch/erhebung-gebiet.png)

4. Im Schritt **Probeflächen** erzeugt **Vorschau erzeugen** die Flächen nach dem Plan, beim systematischen Raster mit **Abstand der Flächen in m** und **Drehung des Rasters in Grad**, beim Zufallsplan mit **Anzahl der Flächen** und **Mindestabstand in m**. Die Flächen erscheinen auf der Karte und in einer Tabelle und sind damit gespeichert. **Neuer Startwert** zieht einen neuen zufälligen Start. **Erhebung öffnen** beendet den Assistenten.

Gleicher Startwert, gleiches Gebiet und gleiche Angaben ergeben denselben Plan. Ohne Stichprobenplan ist keine Hochrechnung auf das Gebiet möglich. Einzelheiten stehen in [Erhebungen](erhebungen.md).

## Gute Fotos aufnehmen

Feldblick ordnet jedes Foto nach dem Upload automatisch einer Aufnahmeart zu und startet die passenden Analysen. Die Zuordnung ist ein Vorschlag und lässt sich in der Begutachtung korrigieren.

| Aufnahmeart | Analysen nach der Zuordnung |
|---|---|
| Nahaufnahme | Artbestimmung, Lebensraumkontext am Ort |
| Draufsicht | Strukturanalyse mit Zusammensetzung der Vegetation, Blütenzählung, Lebensraumkontext |
| Schrägaufnahme | Blütenzählung, Artbestimmung, Lebensraum aus dem Foto, Lebensraumkontext |
| Landschaft | Lebensraum aus dem Foto, Lebensraumkontext |
| Luftbild | Baumkronen, Strukturanalyse, Lebensraumkontext |

Für alle Aufnahmearten gilt Folgendes.

- **Ort.** Lassen Sie die Ortung der Kamera eingeschaltet. Mit Ort ordnet Feldblick das Foto der Probefläche zu, in der es liegt, oder der nächsten Fläche im Umkreis der Ortsgenauigkeit, höchstens 30 m. Ohne Ort fehlen Zuordnung, Vorwissen aus Fundmeldungen und Lebensraumkontext. Fotos ohne Ort setzen Sie nachträglich in der Erhebung mit **Auf Karte setzen**. Ist ein Ort nur grob bekannt, ab 100 m Unsicherheit, zeigt die Karte beim Auswählen des Fotos den Umkreis, in dem der Aufnahmeort liegt, und nennt den Wert, etwa **Ort verallgemeinert, etwa ± 6 km** bei einem übernommenen Ort oder **Ort ungenau, etwa ± 250 m** bei einer ungenauen Ortung.
- **Schärfe, Licht und Auflösung.** Die Bildprüfung meldet unscharfe, über- oder unterbelichtete Fotos und eine kurze Seite unter 800 Pixeln. Die Befunde stehen im Reiter **Übersicht** unter **Qualität**. Sie sind Hinweise und halten keine Analyse auf.
- **Metadaten.** Von den Bilddaten speichert Feldblick nur Aufnahmezeit, Ort, Ausrichtung, Kameramodell und Brennweite.

### Nahaufnahme

Eine Nahaufnahme zeigt eine einzelne Pflanze, Blüte oder ein Blatt formatfüllend und scharf. Die Artbestimmung vergleicht das Foto mit einer Kandidatenliste. Eine Art, die nicht auf der Liste steht, kann sie nicht vorschlagen, und sie wählt dann die ähnlichste Art der Liste. Zeigt ein Foto mehrere Pflanzen, bestimmt **Ausschnitt bestimmen** im Bildbetrachter die Art für einen gewählten Ausschnitt.

### Draufsicht mit Rahmen bekannter Größe

Eine Draufsicht zeigt die Vegetation senkrecht von oben. Halten Sie die Kamera waagrecht über der Mitte der Fläche, damit das Bild die Fläche ohne Verzerrung zeigt. Eine Dichte je Quadratmeter entsteht nur mit bekannter Fläche, auf einem von zwei Wegen.

- **Probefläche.** Gehört die Draufsicht zu einer Probefläche mit Flächenangabe, gilt deren Fläche. Annahme ist, dass das Foto genau die Probefläche zeigt. Fotografieren Sie deshalb die ganze Probefläche und nicht mehr.
- **Rahmen im Bild.** Ein quadratischer Rahmen mit bekannter Kantenlänge liegt flach auf dem Boden und ist mit allen vier Ecken im Bild. Gezählt werden die Markierungen, deren Mitte im Rahmen liegt. Die Ecken des Rahmens setzt die Begutachtung derzeit über die Schnittstelle (`PUT /api/v1/photos/{id}/scale`), die Oberfläche bietet dafür noch kein Werkzeug.

Verdeckte und nicht erkannte Blüten fehlen in der Zählung. Die Dichte ist deshalb eine Untergrenze für sichtbare Objekte. Einzelheiten stehen in [Zählung](zaehlung.md).

### Luftbild

Luftbilder laden Sie am besten als GeoTIFF mit Bezugssystem hoch. Daraus kennt Feldblick die Bodenauflösung, rechnet Kronenflächen und Kronen je Hektar und legt die Kronen georeferenziert auf die Karte der Erhebung. Das Luftbild selbst erscheint dort mit Umriss und Vorschau in der Ebene **Luftbilder**, die sich wie jede Ebene ausblenden und in der Deckkraft einstellen lässt. Das Modell der Kronenerkennung wurde an Orthofotos mit etwa 10 cm Bodenauflösung trainiert. Weicht die Auflösung deutlich davon ab, bringt der Worker das Bild vorab auf 10 cm. Ein GeoTIFF, dessen Bezugssystem sich nicht auswerten lässt, etwa mit benutzerdefinierter Projektion, lehnt Feldblick mit einer Meldung ab. Exportieren Sie es dann mit EPSG-Code oder laden Sie es ohne Georeferenz hoch. Ohne Georeferenz gibt es Zahl und Intervall der Kronen, aber keine Flächen und keine Dichte, bis die Begutachtung die Bodenauflösung über die Schnittstelle angibt (`PUT /api/v1/photos/{id}/ground-resolution`). Bei Drohnenfotos nutzt die Zuordnung Kamerawinkel und Flughöhe aus den Metadaten als Hinweis. Senkrecht aus mindestens 15 m spricht für ein Luftbild, darunter für eine Draufsicht.

## Hochladen

1. Öffnen Sie die Erhebung und wählen Sie **Fotos hochladen**. Eine Erhebung ohne Fotos zeigt den Bereich sofort.
2. Wählen Sie die **Lizenz für diesen Stapel**. Bei CC BY verlangt Feldblick einen Namen unter **Urheberin oder Urheber, Pflichtangabe**, ohne ihn bleibt das Hochladen gesperrt.
3. Ziehen Sie Fotos oder ZIP-Archive in die Fläche oder wählen Sie **Dateien wählen**. Angenommen werden JPEG, PNG, TIFF und GeoTIFF, auch als ZIP.

![Upload mit Lizenz, Urheber und zwei Dateien, eine wird übertragen, die zweite wartet](bilder/handbuch/upload.png)

Jede Datei geht einzeln an die Anwendung. Je Datei stehen Fortschritt und Ergebnis da, also **angenommen**, **Dublette** oder **abgelehnt** mit Grund. Ein Foto, das im Projekt schon vorhanden ist, gilt als Dublette und wird nicht doppelt gespeichert. Nach dem Upload laufen Bildprüfung, Zuordnung und Analysen von selbst. Analysen, die eine GPU brauchen, warten, bis sie bereit ist. Die Anzeige im Kopf der Seite zeigt den Zustand der Analyse und nennt, wie viele dieser Aufträge warten. Mit einer GPU heißt sie **GPU** und nennt deren Zustand, etwa „GPU startet, 27 Aufträge warten“. Ist keine GPU eingerichtet, steht dort **Analyse auf der CPU**, und der Analyse-Worker rechnet auch diese Analysen auf der CPU. Steht dort **Analyse ohne Worker**, ist zurzeit kein Analyse-Worker verbunden. Die Aufträge warten dann, bis die Administration ihn startet.

## Ergebnisse lesen

In der Erhebung öffnet der Dateiname im Reiter **Liste** die Fotoansicht, auf der Karte führt ein gewähltes Foto mit **Foto öffnen** dorthin. Liegen mehrere Fotos am selben Ort, steht auf der Karte ein Bündel mit ihrer Anzahl. Ein Klick vergrößert den Ausschnitt, bis sich das Bündel teilt. Haben die Fotos dieselbe Koordinate, trägt das Bündel einen doppelten Rand, und der Klick öffnet die Auswahl **Fotos an diesem Ort** mit Vorschaubild, Dateiname und Status. Mit den Pfeiltasten wechseln Sie den Eintrag, die Eingabetaste wählt das Foto, Escape schließt die Auswahl. Links steht das Foto im Bildbetrachter, rechts stehen die Ergebnisse in Reitern. Der Kopf nennt Dateiname, Erhebung, Status, Aufnahmeart und die wahrscheinlichste Art. **Voriges** und **Nächstes** blättern durch die Fotos der Erhebung. Automatisch erstellte Ergebnisse tragen das Abzeichen **automatisch**.

![Fotoansicht mit Reiter Übersicht, Wahrscheinlichkeit je Aufnahmeart und Qualität](bilder/handbuch/foto-uebersicht.png)

| Reiter | Inhalt |
|---|---|
| Übersicht | Aufnahmeart mit Wahrscheinlichkeit je Art, Qualität, Aufnahmeort und Aufnahmedaten |
| Arten | Artkandidaten mit Wahrscheinlichkeit und Vorhersagemenge, Vergleich mit und ohne Vorwissen, Steckbrief und Ausschnitte |
| Zählung | erwartete Anzahl mit Intervall, Dichte mit Annahmen und die Markierungen |
| Struktur | Cluster mit Flächenanteilen und Kennwert der Bildstruktur |
| Kontext | Landbedeckung, Schutzgebiete und Lebensraum am Aufnahmeort |
| Belege | Quellen mit Zitierweise, Lizenz und Abrufzeit |
| Verlauf | Aufträge mit Modell, Wartezeit und Laufzeit |

Fehlt ein Ergebnis, bietet der Reiter an, es anzufordern, etwa mit **Arten bestimmen**, **Blüten zählen** oder **Struktur analysieren**.

Der Bildbetrachter vergrößert mit **+** und **-** und mit dem Mausrad. **Ebenen** blendet Markierungen und Karten über dem Foto ein und aus, **Vergleich** legt eine Ebene mit Schieberegler neben das Foto. Die Tastenkürzel des Betrachters zeigt das Tastatursymbol in seiner Leiste.

### Arten

Die Liste nennt die wahrscheinlichsten Arten mit wissenschaftlichem und deutschem Namen und einem Balken für die Wahrscheinlichkeit. Eine Linie am linken Rand kennzeichnet die Arten der Vorhersagemenge, die Zeile **Ende der Vorhersagemenge** schließt sie ab. **Liste ohne Vorwissen zeigen** stellt das Ergebnis nach dem Bild allein daneben.

![Reiter Arten mit Prüfhinweis, Vorhersagemenge von zwölf Arten und den ersten Kandidaten](bilder/handbuch/foto-arten.png)

### Zählung

Die Zählung nennt die **erwartete Anzahl** mit einem Intervall zu 90 Prozent. Die erwartete Anzahl ist die Summe der Wahrscheinlichkeiten aller Erkennungen und weicht deshalb von der Zahl der Markierungen ab. Im Foto stehen die Markierungen über der Anzeigeschwelle als Rahmen, Rahmen unter 50 Prozent sind gestrichelt. Mit bekannter Fläche folgt die **Dichte** je Quadratmeter mit Intervall. **Annahmen** klappt auf, worauf die Dichte beruht.

![Reiter Zählung mit erwarteter Anzahl der Blüten, Intervall, Dichte und Rahmen im Foto](bilder/handbuch/foto-zaehlung.png)

### Struktur

Die Strukturanalyse fasst ähnliche Bildbereiche zu Clustern zusammen. Die Farben zeigen Bildmerkmale und keine Arten. Erst eine Benennung durch Fachleute gibt einem Cluster eine fachliche Bedeutung, etwa Gräser oder Kräuter in Blüte. Der Kennwert **Vielfalt der Bildstruktur, nicht der Arten** misst, wie gleichmäßig sich das Bild auf die Cluster verteilt. Er ist kein Maß für Artenvielfalt.

![Reiter Struktur mit Clusterkarte und Foto im Vergleich und den Flächenanteilen der benannten Cluster](bilder/handbuch/foto-struktur.png)

### Auswertung der Erhebung

**Auswertung** auf der Seite der Erhebung fasst alle Fotos zusammen, in den Abschnitten **Beschreibung**, **Arten**, **Dichte**, **Zusammensetzung** und **Export**. Die Artenliste trennt Taxa, die Fachleute bestätigt haben, von solchen, die nur automatisch vorgeschlagen sind. Die Beschreibung ist ein Entwurf eines Sprachmodells, jeder Satz verweist auf seine Belege. Vor einer Weitergabe liest eine Fachperson jeden Satz.

## Unsicherheit verstehen

Jede automatische Angabe ist ein Vorschlag und erscheint mit ihrer Unsicherheit. Die Seite **Hilfe** in der Navigation erklärt die Begriffe ausführlich, ebenso [Unsicherheit](unsicherheit.md).

- **Wahrscheinlichkeit.** Mit übernommener Kalibrierung passt die Wahrscheinlichkeit im Mittel über viele Fotos zur Trefferquote. Ohne Kalibrierung sind die Werte Modellwerte. Die Oberfläche kennzeichnet sie mit einem Streifenmuster und dem Hinweis **nicht kalibriert**, sie zeigen dann nur die Rangfolge.
- **Vorhersagemenge.** Die Menge enthält die Arten, unter denen die richtige Art mit dem eingestellten Niveau liegt, Standard 90 Prozent. Diese Abdeckung gilt im Mittel über viele Fotos, für ein einzelnes Foto ist sie keine Gewissheit. Bei 90 Prozent enthält die Menge meist eine Art. Mehrere Arten zeigen, dass das Foto für das Modell schwer ist, auch wenn die erste Art einen hohen Wert hat. Der Verweis **Warum … Arten?** im Kopf der Fotoansicht und **Wie die Menge entsteht** im Reiter erklären die Größe.
- **Höherer Rang.** Ist die beste Art unsicher, die Summe innerhalb einer Gattung oder Familie aber hoch, schlägt Feldblick zusätzlich die Gattung oder Familie vor.
- **Vorwissen.** Fundmeldungen aus GBIF um den Fundort verschieben die Werte zugunsten von Arten, die in der Gegend gemeldet sind. Das benachteiligt seltene und übersehene Arten. Ein Hinweis wie keine Fundmeldung im Umkreis ist deshalb ein Anlass zur Prüfung und kein Ausschluss. An externe Dienste geht dabei nur eine Rasterzelle, nie das Foto.
- **Zählungen und Dichten.** Das Intervall zu 90 Prozent beschreibt die Unsicherheit der Markierungen. Übersehene Objekte erfasst es nicht.
- **Prüfung.** Unsichere Bestimmungen tragen ein Abzeichen wie **unsicher, Menge über der Grenze** oder **unsicher, geringer Wert** und stehen in der Prüfliste der Begutachtung. Was dort geschieht, beschreibt das [Begutachtungshandbuch](begutachtungshandbuch.md).

Was die Ergebnisse grundsätzlich nicht leisten, steht in [Grenzen](grenzen.md).

## Bildnachweis

Die Bilder in `docs/bilder/handbuch/` erzeugt `pnpm docs:screenshots -g "Bilder der Handbücher"` im Verzeichnis `web/` (siehe [Gestaltung](gestaltung.md)). Die Fotos darin stammen aus dem Eindhoven Wildflower Dataset (Schouten, G., Michielsen, B. S. H. T., Gravendeel, B. 2024, DataverseNL, doi:10.34894/U4VQJ6, CC BY 4.0). Sie sind verkleinert, Ort und Aufnahmezeit sind für das erfundene Beispiel am Blühstreifen gesetzt.

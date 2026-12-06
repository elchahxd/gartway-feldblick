# Auswertung je Erhebung

Die Auswertung fasst die Ergebnisse einer Erhebung auf einer Seite zusammen, mit Beschreibung und Belegmarken, Artenliste, Dichte, Zusammensetzung und Export. Sie liegt unter `/erhebungen/{id}/auswertung` und ist von der Erhebungsseite aus verlinkt. Die Druckansicht im Format A4 liegt unter `/erhebungen/{id}/bericht`.

## Abschnitte

| Abschnitt | Inhalt | Quelle |
|---|---|---|
| Kennzahlen | Fotos, Probeflächen, bestätigte und nur vorgeschlagene Taxa, mittlere Dichte mit 95-Prozent-Intervall | Erhebung, Artenliste, Dichte |
| Beschreibung | Sätze mit Belegmarken, Belegliste, Prüfbericht, Versionen je Sprache, Bearbeiten, Neu erzeugen, Freigeben | `GET /api/v1/surveys/{id}/summaries`, `GET /api/v1/summaries/{id}` |
| Arten | bestätigte und nur vorgeschlagene Taxa in getrennten Tabellen, je Taxon Fotos, Probeflächen, Fundmeldungen laut GBIF, Gefährdung laut IUCN Red List über GBIF, Interaktionen laut GloBI | `GET /api/v1/surveys/{id}/species` |
| Dichte | Intervall der Erhebung, Methode, Hochrechnung, Hinweise, ausklappbare Annahmen, Dichte je Probefläche als Punkt mit Intervall | `GET /api/v1/surveys/{id}/density` |
| Zusammensetzung | gestapelte Anteile je Probefläche, Bray-Curtis als Wärmekarte, Ordination mit den stärksten Klassen als Pfeile, Karte der Probeflächen nach gewählter Kennzahl | `GET /api/v1/surveys/{id}/composition`, `GET /api/v1/surveys/{id}/plots` |
| Export | Format, nur bestätigte Ergebnisse, Orte verallgemeinern, Fotos beilegen, Sprache, Liste der Exporte mit Prüfsumme | `POST /api/v1/surveys/{id}/exports`, `GET /api/v1/projects/{id}/exports` |

Jedes Diagramm hat einen Umschalter zur Tabelle mit denselben Zahlen. Export, Bearbeiten, Neu erzeugen und Freigeben sehen nur Konten mit der Rolle Projektleitung.

## Artenliste

`GET /api/v1/surveys/{id}/species` zählt die aktuellen Artbestimmungen der Fotos der Erhebung. Bestätigt heißt Status bestätigt oder korrigiert mit dem endgültigen Taxon, vorgeschlagen heißt Status vorgeschlagen mit dem wahrscheinlichsten Taxon. Ein Taxon, das auf einem Foto bestätigt ist, steht nur bei den bestätigten. Für Vorschläge steht die höchste Wahrscheinlichkeit über alle ganzen Fotos. Nur wenn das Taxon allein in Ausschnitten vorgeschlagen ist, gilt der höchste Wert eines Ausschnitts (E-223).

Der Kontext stammt nur aus dem Zwischenspeicher. Fundmeldungen kommen aus dem kleinsten Umkreis, für den ein Beleg des Vorwissens vorliegt, Gefährdung und Interaktionen aus den Zusammenfassungen je Taxon (`taxon_source`). Unter den Tabellen steht das älteste Abrufdatum je Dienst.

## Belegmarken

Jeder Satz trägt seine Marken als kleine Schaltflächen. Überfahren oder Fokussieren einer Marke hebt den Eintrag in der Belegliste hervor, Überfahren eines Eintrags hebt die Sätze hervor, die ihn nennen. Ein Klick öffnet den Beleg.

`GET /api/v1/summaries/{id}/evidence/{marke}` löst den Eintrag auf:

- Verweise auf Fotos, Artbestimmungen, Zählungen und Lebensraumkontext werden zu Fotos mit Probefläche, höchstens 24. Jedes Foto führt zur Fotoansicht.
- Verweise auf Probeflächen werden zu Kennungen.
- Verweise auf Belege werden zu Quelle, Titel, Abrufzeit, Lizenz, Zitierweise und Adresse.

Einträge ohne solche Verweise stammen aus den Angaben der Erhebung. Entfernte Sätze lassen sich mit ihren Befunden aufklappen. Schlägt die letzte Erzeugung fehl, nennt die Seite die Fehlerklasse und bietet einen neuen Versuch an. Die Liste der Beschreibungen gibt dafür `failed_job` mit Fehlerklasse und kurzem Code zurück, nie den Text einer Fehlermeldung.

## Dichte je Probefläche

Die Dichte einer Probefläche ist die Summe der erwarteten Anzahlen ihrer Draufsichten geteilt durch deren Fläche. Das Intervall je Probefläche ist die Summe der Grenzen je Foto geteilt durch dieselbe Fläche. Bei einer Draufsicht ist das genau das Intervall der Zählung, bei mehreren ist es eher zu weit, weil sich Grenzen nicht addieren wie Anzahlen. Die Seite sagt das unter dem Diagramm. Das Intervall der Erhebung bleibt das aus `docs/dichte.md`.

## Diagramme

Die Diagramme zeichnet ECharts als SVG. Achsen und Raster sind leise, Werte stehen in Textfarben. Kategorien nutzen Okabe-Ito in fester Reihenfolge ohne Schwarz, ab der achten Klasse fasst „Weitere“ den Rest zusammen. Stetige Werte nutzen viridis. Tooltips liefern Text mit Klassen und ohne eingebettete Stile, damit die Inhaltsrichtlinie ohne Ausnahme gilt. Die Grafik selbst ist für Vorleser stumm, der Rahmen trägt die Beschriftung, die Tabelle die Werte. Die Seite und ECharts werden erst beim Öffnen der Auswertung geladen.

## Druckansicht

Die Druckansicht ist eine eigene Seite ohne Navigation mit Kopf (Name der Instanz, Erhebung, Projekt, Methode, Zeitraum, Stand), Kennzahlen, Beschreibung mit Marken in eckigen Klammern und den genannten Belegen als Liste, Artenlisten, Dichte mit Tabelle und Annahmen, Zusammensetzung als Tabelle und einem Fuß mit dem Hinweis auf automatische Ergebnisse. Sie nimmt die freigegebene Fassung der Beschreibung, sonst den neuesten Entwurf mit Hinweis. Der Druck nutzt `@page` im Format A4 und blendet die Bedienelemente aus.

## Prüfung

`web/e2e/auswertung.spec.ts` legt über die Schnittstelle eine Erhebung mit drei Probeflächen, Draufsichten, Zählungen, benannten Clustern und einer bestätigten Art an. Die Projektleitung öffnet die Auswertung, sieht Intervall und Annahmen, schaltet ein Diagramm auf die Tabelle, erzeugt die Beschreibung, überfährt und öffnet eine Belegmarke, folgt einem Beleg zum Foto, gibt die Beschreibung frei, exportiert ein Darwin-Core-Archiv und lädt es herunter und öffnet die Druckansicht. axe-core prüft Seite, offenen Beleg und Druckansicht, fremde Hosts und Konsolenfehler sind ausgeschlossen. `app/tests/test_beschreibung.py` prüft Artenliste und aufgelöste Belege gegen die Datenbank.

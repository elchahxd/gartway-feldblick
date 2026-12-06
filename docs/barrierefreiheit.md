# Barrierefreiheit

Feldblick zielt auf die Konformitätsstufe AA der WCAG 2.1. Dieses Dokument nennt, was dafür geprüft ist und wie, und ebenso deutlich, was nicht geprüft ist. Alle Prüfungen sind maschinell. Der Tastaturdurchgang ist als Test aufgezeichnet. Eine Prüfung mit Vorleseprogrammen (Screenreadern) hat nicht stattgefunden, auch keine Prüfung mit Menschen, die auf Hilfsmittel angewiesen sind. Maschinelle Prüfungen finden erfahrungsgemäß nur einen Teil der Hürden. Kein Satz in diesem Dokument ist deshalb als Zusage einer vollständigen Konformität zu lesen.

## Was geprüft ist

| Prüfung | Verfahren | Ort |
| --- | --- | --- |
| Regeln der WCAG 2.0, 2.1 und 2.2 in A und AA sowie bewährte Praxis | axe-core 4.14 in einer Zustandsmatrix, jeder Zustand in vier Darstellungen | `web/e2e/barrierefreiheit.spec.ts` |
| Umbruch bei 320 px (WCAG 1.4.10) | Fenster von 320 mal 256 CSS-Pixeln, die Seite darf nicht seitlich rollen | `web/e2e/barrierefreiheit.spec.ts` |
| 200 Prozent Zoom (WCAG 1.4.4) | Fenster von 640 mal 400 CSS-Pixeln, die Seite darf nicht seitlich rollen | `web/e2e/barrierefreiheit.spec.ts` |
| Erzwungene Farben (`forced-colors`) | Nachbildung in Chromium, gewählte Zustände und Fokus müssen ohne Farben der Gestaltung erkennbar bleiben | `web/e2e/barrierefreiheit.spec.ts` |
| Kontrast der Status- und Datenfarben | Berechnung nach WCAG aus `web/src/styles/tokens.css` | `web/src/test/farben.test.ts` |
| Tastaturdurchgang über einen Hauptweg | Folge der Fokusziele mit Rolle und Namen, auch in erzwungenen Farben | `web/e2e/barrierefreiheit.spec.ts` |
| Statusmeldungen beim Fortschritt der Analysen | Inhalt der Statusmeldung im Browser und die Regel der Ansagen | `web/e2e/barrierefreiheit.spec.ts`, `web/src/test/ansage.test.ts` |

Die Prüfungen laufen in Chromium mit den Versionen aus `pnpm-lock.yaml` gegen den Entwicklungsbetrieb mit Simulatoren und Attrappen. Sie gehören zu `make e2e` und `make check`. Einzeln laufen sie so.

```sh
pnpm build
pnpm e2e --trace off e2e/barrierefreiheit.spec.ts
cd web && pnpm exec vitest run src/test/farben.test.ts src/test/ansage.test.ts
```

## Zustandsmatrix

Jeder Zustand wird in vier Darstellungen geprüft, am Arbeitsplatz mit 1440 mal 900 Pixeln, bei 320 Pixeln Breite, bei 200 Prozent Zoom und in erzwungenen Farben. Ein Test sammelt alle Befunde eines Zustands und meldet sie zusammen. Das Akzeptanzkriterium lautet, dass kein Verstoß nach axe-core auftritt. Die Regeln werden dafür nicht abgeschaltet, mit der einen Ausnahme, die der Abschnitt über erzwungene Farben begründet.

| Gruppe | Zustände |
| --- | --- |
| Formularfehler | Anmeldung mit falschem Passwort, Konto mit zu kurzem Passwort im Dialog, Einstellungen mit ungültiger Farbe, Upload ohne die Urheberangabe, die die Lizenz verlangt |
| Offene Dialoge | Neues Projekt, Lauf starten, Schlüssel anlegen, Beleg in der Fotoansicht |
| Bildbetrachter | Foto, Foto mit Ebenenwahl, Foto im Vergleich mit Schieberegler, Foto mit gewähltem Ausschnitt, alle Reiter der Fotoansicht |
| Karte mit Listenansicht | Erhebung mit Karte, Karte mit Landbedeckung, dieselben Daten als Liste |
| Diagramme mit Tabellenansicht | Auswertung, Validierungslauf der Bildzuordnung und GPU-Betrieb, jeweils mit Diagrammen und mit allen Diagrammen als Tabelle |
| Laufende Analyse | Foto mit einer Artbestimmung, die auf die GPU wartet |
| Weitere Bereiche | Komponentenübersicht, Prüfliste, Entwicklerseite, Reifegrad |

Die wartende Analyse entsteht, indem der Test das Budget der GPU auf null setzt. Der Auftrag bleibt dann mit Hinweis in der Warteschlange stehen. Danach setzt der Test das Budget zurück, die GPU startet über den Simulator-Anbieter, und der Test verfolgt die Statusmeldungen bis zum Ende der Analyse.

## Darstellungen

**Umbruch bei 320 px.** WCAG 1.4.10 verlangt, dass Inhalte bei 320 CSS-Pixeln Breite ohne seitliches Rollen nutzbar sind. Das entspricht einem Fenster von 1280 Pixeln bei 400 Prozent Zoom. Ausgenommen sind Inhalte, die zweidimensional bleiben müssen. Tabellen, Diagramme, Karten und das Foto rollen deshalb in ihrem eigenen Rahmen, die Seite als Ganzes nicht. Rollende Rahmen sind mit der Tastatur erreichbar. Unter 720 Pixeln liegt die Navigation fest am unteren Rand über dem Inhalt. Die Matrix prüft die beiden schmalen Darstellungen deshalb am Ende der Seite, wo der Abstand des Inhalts die Navigation freihält. Sonst wäre die Prüfung der Zielgrößen davon abhängig, welches Feld beim Laden zufällig unter der Navigation liegt.

**200 Prozent Zoom.** Der Zoom des Browsers verkleinert das Fenster in CSS-Pixeln. Ein Fenster von 1280 mal 800 Pixeln bei 200 Prozent entspricht 640 mal 400 CSS-Pixeln, so prüft es der Test. Eine Vergrößerung nur des Textes, wie sie manche Browser zusätzlich anbieten, ist nicht geprüft.

**Erzwungene Farben.** Chromium bildet den Modus mit `emulateMedia({ forcedColors: "active" })` nach. Das System ersetzt dann Farben, Hintergründe und Schatten der Gestaltung durch eigene. Zwei Dinge gingen dabei verloren und sind deshalb eigens geregelt (E-262). Jedes Element mit Tastaturfokus erhält einen Umriss in der Systemfarbe `CanvasText`, weil Fokusringe aus Schatten verschwinden. Gedrückte, ausgewählte und aktuelle Elemente (`aria-pressed`, `aria-selected`, `aria-current`) nehmen die Systemfarben der Auswahl `Highlight` und `HighlightText` an. Die Matrix prüft in dieser Darstellung, dass sich jedes gewählte Element von einem nicht gewählten Geschwister in einer Eigenschaft unterscheidet, die das System stehen lässt. Die Regel `color-contrast` von axe-core läuft hier nicht (E-261). axe-core liest die Textfarbe aus `-webkit-text-fill-color`, und Chromium gibt dort in erzwungenen Farben weiter die Farbe der Gestaltung an, während es den Text in der Systemfarbe zeichnet. Hellgrauer Text auf dunkler Fläche erschiene so als hellgrau auf weiß, obwohl er schwarz auf weiß steht. Der Kontrast in diesem Modus ist Sache der Systemfarben, die die Person selbst gewählt hat. In den drei anderen Darstellungen läuft die Regel vollständig.

## Farben und Kontrast

Der Test `web/src/test/farben.test.ts` liest die Farben aus `web/src/styles/tokens.css` und rechnet den Kontrast nach WCAG. Er läuft mit Vitest in `make check` und braucht keinen Browser.

**Statusfarben** stehen als Text in Abzeichen und Meldungen, immer zusammen mit Symbol und Wort. Text braucht 4,5 zu 1 (WCAG 1.4.3), und zwar auf jeder hellen Fläche und auf der eigenen Fläche der Statusfarbe.

| Status | Fläche | Grund | Fläche zwei | eigene Fläche |
| --- | --- | --- | --- | --- |
| Erfolg | 6,51 | 6,11 | 5,79 | 5,66 |
| Warnung | 6,85 | 6,44 | 6,10 | 6,11 |
| Fehler | 7,10 | 6,67 | 6,31 | 6,06 |
| Hinweis | 7,83 | 7,36 | 6,97 | 6,74 |
| unsicher | 6,80 | 6,39 | 6,05 | 6,06 |

**Datenfarben** folgen Okabe-Ito in fester Reihenfolge. Grafische Elemente, die eine Aussage tragen, brauchen 3 zu 1 gegen ihre Umgebung (WCAG 1.4.11). Für Linien und Punkte der Diagramme gilt das ohne Ausnahme. Welche Datenfarben dort vorkommen, liest der Test aus den Diagrammen selbst, eine neue Reihe bleibt also nicht unbemerkt (E-263).

| Datenfarbe | Wert | Kontrast zur Tafel | Verwendung |
| --- | --- | --- | --- |
| daten-1 Blau | #0072b2 | 5,19 | Linien und Punkte, Flächen |
| daten-2 Orange | #e69f00 | 2,25 | nur flächig oder auf dem Foto |
| daten-3 Blaugrün | #009e73 | 3,42 | Linien und Punkte, Flächen |
| daten-4 Rotpurpur | #cc79a7 | 3,06 | Linien und Punkte, Flächen |
| daten-5 Himmelblau | #56b4e9 | 2,31 | nur flächig oder auf dem Foto |
| daten-6 Zinnober | #d55e00 | 3,87 | Linien und Punkte, Flächen |
| daten-7 Gelb | #f0e442 | 1,32 | nur flächig oder auf dem Foto |
| daten-8 Schwarz | #000000 | 21,00 | Ränder und Fundort |

Die drei hellen Farben erreichen 3 zu 1 auf der Tafel nicht. Sie erscheinen nur als Flächen in gestapelten Balken, in der Landbedeckung, als Kartensymbole mit eigener Form und als Markierungen auf dem Foto. Jedes dieser Diagramme hat eine Tabellenansicht, jede Karte eine Liste und jede Zählung eine Liste der Markierungen, dazu nennt eine Legende jede Farbe in Worten. Die Aussage ist damit nicht an die Farbe gebunden. Der Test hält fest, welche Farben unter 3 zu 1 liegen, und schlägt an, wenn eine davon als Linie oder Punkt verwendet wird. Gegen Grundkarte und Foto lässt sich der Kontrast nicht rechnen, weil beide jede Farbe annehmen können. Er ist dort nicht geprüft.

Die stetige Skala viridis wird von Stufe zu Stufe heller, ihre Enden liegen 12,07 zu 1 auseinander. Ihre Reihenfolge bleibt damit auch in Graustufen und bei Farbfehlsichtigkeit lesbar, ihre Werte stehen zusätzlich in der Tabellenansicht.

## Tastatur

Der Tastaturdurchgang geht einen Hauptweg nur mit der Tastatur. Er meldet sich an, ruft die Projektliste auf, springt mit der Sprungmarke in den Inhalt, öffnet Projekt und Erhebung, wechselt mit der Pfeiltaste von der Karte zur Liste, öffnet ein Foto, bedient die Bildfläche mit ihren Tasten, wechselt durch die Reiter zu den Belegen, öffnet einen Beleg im Dialog und schließt ihn mit Escape, geht mit Umschalt und Tab zurück zum Pfad und weiter zur Auswertung und schaltet dort ein Diagramm auf die Tabelle. Bei jedem Halt zeichnet er das Fokusziel mit Rolle und Namen auf und prüft drei Dinge. Das Ziel hat einen Namen, seine Fokusmarkierung ist sichtbar, und es liegt im Fenster, ohne von einer festen Leiste verdeckt zu sein (WCAG 2.4.7 und 2.4.11). Derselbe Weg läuft ein zweites Mal in erzwungenen Farben, dort zählt nur ein Umriss als Markierung.

Die Aufzeichnung hängt am Testergebnis. Mit `TASTATUR_PROTOKOLL=<Pfad ohne Endung>` schreibt der Test sie zusätzlich als Textdatei. Es folgt ein Auszug aus einem Lauf gegen den Entwicklungsbetrieb.

```text
  6 Tab → link "Zum Inhalt springen"
  7 Enter → main
  8 Tab → button "Neues Projekt"
 30 Tab → tab "Karte" [selected]
 31 ArrowRight → tab "Liste" [selected]
 45 Tab → application "Foto, mit Pfeiltasten oder W, A, S, D verschieben, mit Plus und Minus vergrößern"
 64 Tab → button "Beleg öffnen, GBIF-Nachweise in Sachsen-Anhalt": Beleg öffnen
 65 Enter → button "Schließen"
 66 Escape → button "Beleg öffnen, GBIF-Nachweise in Sachsen-Anhalt": Beleg öffnen
```

Beim Laden einer Seite ist die Sprungmarke das erste Ziel. Innerhalb der Anwendung setzt jeder Seitenwechsel den Fokus auf den Inhalt, der nächste Tab führt zum ersten Bedienelement der neuen Seite. Ein Dialog nimmt den Fokus auf und gibt ihn beim Schließen an das auslösende Element zurück, der Durchgang prüft das am Belegdialog. Band, Kopf und die Reiterleiste der Fotoansicht stehen beim Rollen fest. Die Seite hält deshalb einen Abstand nach oben ein, damit ein Ziel mit Fokus unter ihnen hervorrollt (E-265). Auf schmalen Bildschirmen gilt das ebenso für die Navigation am unteren Rand.

## Statusmeldungen

Die Fotoansicht hat eine Statusmeldung für Vorleseprogramme (`role="status"`, höflich). Sie sagt an, wenn eine Analyse des Fotos ihren Stand wechselt, etwa „Artbestimmung wartet, die GPU startet.“, „Artbestimmung läuft.“ oder „Artbestimmung ist fertig.“, und zum Schluss „Alle Analysen zu diesem Foto sind abgeschlossen.“ Aufträge, die beim Öffnen der Seite schon fertig sind, sagt sie nicht an. Die sichtbare Zeile über den Reitern nennt weiterhin die Zahl offener Analysen, ist aber selbst keine Live-Region mehr, damit nichts doppelt angesagt wird (E-264). Weitere Statusmeldungen gab es vorher schon, etwa beim Upload je Datei, beim Fortschritt eines Validierungslaufs und nach jeder Entscheidung in der Begutachtung.

Geprüft ist, welcher Text in der Statusmeldung steht und wann er wechselt. `web/src/test/ansage.test.ts` prüft die Regel, welche Wechsel angesagt werden. Die Zustandsmatrix verfolgt die Statusmeldung im Browser während einer echten Analyse gegen den Simulator. Ob und wie ein Vorleseprogramm den Text vorliest, ist nicht geprüft.

## Behobene Befunde

Die Matrix und der Tastaturdurchgang fanden bei ihrer Einführung die folgenden Mängel. Alle sind in der Oberfläche behoben, keine Regel ist dafür abgeschaltet.

| Befund | Ort | Behebung |
| --- | --- | --- |
| Gewählte Reiter, gedrückte Schalter und der aktuelle Eintrag der Navigation waren in erzwungenen Farben nicht zu unterscheiden | alle Seiten | Systemfarben der Auswahl, `styles/base.css` |
| Fokusringe aus Schatten verschwanden in erzwungenen Farben | alle Seiten, Dateiwahl des Uploads | Umriss in Systemfarbe, `styles/base.css`, `styles/erhebung.css` |
| Die Bildfläche des Fotos hatte keinen sichtbaren Fokusring, weil ein Schattenwert als Umriss angegeben war | Fotoansicht | heller Ring mit dunkler Innenlinie, `styles/foto.css` |
| Ziele mit Fokus rollten unter die feste Reiterleiste | Fotoansicht | Abstand beim Rollen, `styles/shell.css`, `styles/foto.css` |
| Seite rollte bei 320 px seitlich | Liste der Erhebung, Ordination, Ebenenwahl der Karte, Konten, Einstellungen | Spalten, die schrumpfen dürfen, `styles/components.css`, `styles/erhebung.css`, `styles/auswertung.css`, `styles/betrieb.css` |
| Zwei Bereiche mit demselben Namen „Abfragegebiet des Vorwissens“ ineinander | Fotoansicht, Begutachtung | äußerer Bereich ohne eigenen Namen |
| Rollende Tabellen ohne Tastaturzugang | Vergleich mit und ohne Vorwissen im Reiter Arten bei schmaler Breite, Verwechslungen im Validierungslauf, dieselbe Bauart im Vergleich zweier Läufe | Rahmen der Tabelle nimmt den Fokus an |
| Verweise im Pfad bei 640 px kleiner als 24 px ohne genügend Abstand (WCAG 2.5.8) | Kopf | Mindestgröße der Verweise, `styles/shell.css` |
| Name eines Reiters mit Zahl ohne Trennung, etwa „Belege10“ | Fotoansicht, Projekt | Komma für Vorleseprogramme, `components/Struktur.tsx` |

## Nicht geprüft

- Keine Prüfung mit Vorleseprogrammen wie NVDA, JAWS, VoiceOver oder TalkBack und keine mit Sprachsteuerung oder Bildschirmlupe.
- Keine Prüfung mit Menschen mit Behinderungen.
- Nur Chromium. Firefox und Safari sind für die Barrierefreiheit nicht geprüft.
- Erzwungene Farben nur in der Nachbildung von Chromium, nicht im Kontrastmodus von Windows.
- Textabstände nach WCAG 1.4.12, Inhalte beim Überfahren nach WCAG 1.4.13 und die Bedienung über Touch-Gesten sind nicht eigens geprüft.
- Der Kontrast von Kartensymbolen zur Grundkarte und von Markierungen zum Foto ist nicht gemessen.
- Zustände außerhalb der Matrix, etwa die öffentliche Freigabe, die Druckansicht, der Vergleich zweier Läufe und die Begutachtung einzelner Fälle, prüfen andere End-to-End-Tests mit axe-core in einer Darstellung, aber nicht in allen vier.

# Fotoansicht

Die Fotoansicht unter `/fotos/{id}` zeigt ein Foto mit allen automatischen Ergebnissen. Links steht das Foto, rechts stehen die Ergebnisse in Reitern. Ab 1100 Pixel Breite rollt nur die Seite, das Foto bleibt dabei unter dem Kopf stehen, und der freie Platz unter dem Foto zeigt Rasterzelle, Umkreis und Fundort des Vorwissens mit den Fundmeldungen der drei wahrscheinlichsten Arten als farbige Punkte. Dieselbe Farbe steht in der Tabelle der Fundmeldungen vor dem Artnamen. Umkreis, Zelle und Prüfkreis sind grau gezeichnet, damit Farbe auf der Karte nur Arten trägt (E-221). Reicht der Platz nicht, steht diese Karte im Reiter Arten (E-216). Unter 1100 Pixel Breite stehen Foto und Reiter untereinander, ab 390 Pixel bleibt die Seite ohne waagrechtes Scrollen bedienbar.

## Kopf

Der Kopf nennt Dateiname, Erhebung, Status, Aufnahmeart und die wahrscheinlichste Art mit Wahrscheinlichkeit. Verdrängt das Vorwissen den ersten Kandidaten des Bildes, steht das Ergebnis nach dem Bild allein gleichrangig daneben (E-215). Liegt die Artbestimmung zur Prüfung an, steht dort „unsicher, zur Prüfung“. Rechts führt die Navigation zum vorigen und nächsten Foto der Erhebung in der Reihenfolge des Hochladens und nennt die Stelle des Fotos unter allen Fotos der Erhebung.

## Foto und Ebenen

OpenSeadragon zeigt das Foto als Kachelpyramide, sonst in großer Vorschau. Über dem Foto liegen wahlweise die Merkmalskarten aus PCA und Varimax, die Clusterkarte, Erkennungen, Kronen und bestimmte Ausschnitte. Der Vergleich zeigt eine Ebene links und das Foto rechts, getrennt durch einen Schieberegler.

Mit „Ausschnitt bestimmen“ wird ein Rechteck im Foto aufgezogen oder der sichtbare Ausschnitt übernommen. Die Artbestimmung läuft dann nur für diesen Ausschnitt, das Ergebnis erscheint im Reiter „Arten“. Im Reiter „Zählung“ bestimmt „Art bestimmen“ den Rahmen einer Markierung auf dieselbe Weise, Insekten auf Blüten mit der Liste der Bestäuber. Über den Kandidaten nennt der Reiter „Arten“ die Kandidatenliste und den Grund ihrer Wahl (`docs/artengruppen.md`).

| Taste | Wirkung |
| --- | --- |
| 1 bis 6 | Ebene ein oder aus |
| e | Ebenen zeigen |
| v | Vergleich ein oder aus |
| [ und ] | Vergleich um 5 Prozent verschieben |
| b | sichtbaren Ausschnitt wählen |
| Eingabe | Art im Ausschnitt bestimmen |
| Escape | Auswahl abbrechen |
| ? | Tastenkürzel zeigen |

## Reiter

| Reiter | Inhalt |
| --- | --- |
| Übersicht | Aufnahmeart mit Werten je Art, Qualität, Aufnahmeort und Aufnahmedaten |
| Arten | Kandidaten mit Vorhersagemenge, Vergleich mit und ohne Vorwissen, Hinweise, Steckbrief, Bestimmungszettel und Ausschnitte |
| Zählung | Erwartungswert mit Intervall, Dichte mit Annahmen und die Markierungen als Tabelle |
| Struktur | Anteile der Cluster mit Artvorschlägen, Kennwert der Bildstruktur und Parameter |
| Kontext | Landbedeckung, Schutzgebiete, Höhe, Vorschlag zum Lebensraum, Widersprüche und Quellen |
| Belege | alle Quellen mit Zitierweise, Lizenz und Abrufzeit |
| Verlauf | alle Aufträge mit Modell, Wartezeit, Laufzeit und GPU-Zeit, darunter die Summen von GPU-Zeit und Kosten |

Jeder Reiter zeigt eigene Zustände für leer, laden, Fehler mit „Erneut versuchen“, wartend auf GPU und laufend mit Fortschritt. Solange Aufträge offen sind, fragt die Seite alle zwei Sekunden nach und lädt die Ergebnisse neu, sobald sich die offenen Aufträge ändern. Bereiche, die später eintreffen, haben reservierten Platz, damit nichts springt. Wechselt eine Analyse ihren Stand, sagt eine Statusmeldung für Vorleseprogramme das an, etwa „Artbestimmung läuft.“ und am Ende „Alle Analysen zu diesem Foto sind abgeschlossen.“ (`docs/barrierefreiheit.md`).

## Erklärungen

Die Seite `/hilfe/unsicherheit` erklärt, wie Wahrscheinlichkeiten, Vorhersagemengen und Intervalle zu lesen sind. Jede Vorhersagemenge verlinkt dorthin.

## Prüfung

`web/e2e/foto.spec.ts` lädt ein Foto hoch, wartet auf die Auswertung und bedient die Ansicht nur mit der Tastatur. Der Test misst die Verschiebung des Layouts nach dem Laden (unter 0,05), prüft Barrierefreiheit mit axe auf Foto, Belegdialog, Erklärseite und bei 390 Pixel Breite und stellt sicher, dass keine fremden Hosts angefragt werden.

# Gestaltungssystem

Feldblick ist ein Fachwerkzeug. Die Oberfläche soll ruhig und genau sein und die Fotos in den Mittelpunkt stellen. Bedienelemente treten zurück, Unsicherheit wird sichtbar gemacht und nie geglättet. Die Komponentenübersicht unter `/gestaltung` zeigt alle Bausteine in allen Zuständen. Sie ist nur für die Administration sichtbar.

## Größen

Alle Bausteine lesen ihre Werte aus `web/src/styles/tokens.css`.

| Bereich | Festlegung |
|---|---|
| Neutralskala | `--grau-0` bis `--grau-950`, grau mit leichtem Grünstich |
| Rollen | `--grund`, `--flaeche`, `--flaeche-zwei`, `--text`, `--text-zwei`, `--text-leise`, `--rand` |
| Akzent | `--akzent` aus den Einstellungen der Instanz, Ableitungen über `color-mix` |
| Status | Erfolg, Warnung, Fehler, Hinweis und unsicher, je Farbe und Fläche, immer mit Symbol und Text |
| Kartensymbole | Status der Fotos als Form und Farbe, Ring für hochgeladen, Raute für in Auswertung, Kreis für ausgewertet, Dreieck für fehlgeschlagen, unsicher mit dunklem Rand (`karte/symbole.ts`). Bündel als dunkler Kreis mit Anzahl, mit doppeltem Rand, wenn sie sich durch Vergrößern nicht teilen lassen. Ortsunsicherheit als Kreis mit gestricheltem Rand und schwacher Füllung, in der Legende als gestrichelter Ring |
| Modellwerte | Nicht kalibrierte Werte mit schraffierten Balken und einer Kopfzeile, kalibrierte mit vollen Balken |
| Feldränder | `--rand-stark`, mindestens 3 zu 1 zur Fläche, wie es Bedienelemente brauchen |
| Datenfarben | `--daten-1` bis `--daten-8` nach Okabe-Ito in fester Reihenfolge |
| Stetige Skala | viridis in neun Stützstellen (`--viridis-0` bis `--viridis-8`) |
| Abstände | 4-px-Raster, `--r1` (4 px) bis `--r16` (64 px) |
| Radien und Linien | 4, 6 und 8 px, Linien 1 px |
| Schrift | Source Sans 3 und Source Code Pro, beide OFL-1.1 und selbst ausgeliefert (E-117) |
| Typoskala | 12, 13, 15, 18, 22 und 28 px, Zeilenhöhe 1,45 |
| Bewegung | 150 ms, bei `prefers-reduced-motion` ohne Übergang |

Tabellen und Kennzahlen nutzen tabellarische Ziffern. Wissenschaftliche Namen stehen kursiv, der deutsche Name daneben.

## Bausteine

| Datei | Bausteine |
|---|---|
| `components/Grundbausteine.tsx` | Schaltfläche, Feld, Textbereich, Auswahl, Datumswahl, Kontrollkasten, Statusmeldung, Abzeichen, Chip, Tooltip |
| `components/Struktur.tsx` | Reiter mit Pfeiltasten, Dialog mit dem nativen Element, Tabelle mit Sortierung und festem Kopf |
| `components/Zustaende.tsx` | Skelett, leerer Zustand mit nächstem Schritt, Fehler mit „Erneut versuchen“, Warten auf die GPU mit Position und erwarteter Startzeit |
| `components/Daten.tsx` | Schieberegler, Ebenenwahl mit Deckkraft, Legende, Wahrscheinlichkeitsbalken mit Vorhersagemenge, Intervallanzeige |
| `components/Rahmen.tsx` | Kartenrahmen mit immer sichtbarer Quellenangabe, Bildbetrachter-Rahmen auf dem Lichttisch |
| `components/Bestimmungszettel.tsx` | Bestimmungszettel und Zettelstapel (E-119) |
| `shell/Rahmen.tsx` | Rahmen mit einklappbarer Navigation je Rolle, Signet oder Logo, GPU-Anzeige, Sprachwahl, Konto und Hinweisband |

## Motive

**Bestimmungszettel.** Jede Bestimmung erscheint wie ein Etikett auf einem Herbarbeleg mit det., conf. oder rev., Bearbeiter oder Modell und Datum. Automatische Zettel haben einen gestrichelten Rand und das Abzeichen „automatisch“.

**Lichttisch.** Fotos liegen auf einer dunklen, neutralen Fläche. Markierungen, Ebenen und Werkzeuge liegen darüber und verfälschen die Farben im Bild nicht.

## Texte

Alle Texte stehen in `web/src/i18n/de.ts` und `en.ts`. Fehlt ein Text, gilt die andere Sprache und zuletzt der Schlüssel, Anzeigen mit festem Rückfall wie Dateinamen nutzen diesen. Zahlen, Anteile und Daten formatiert `Intl` nach der gewählten Sprache. Ein reines Datum wie `2026-06-01` ist ein Kalendertag und erscheint in jeder Zeitzone am selben Tag, Zeitpunkte erscheinen in Ortszeit. Die Texte folgen den Sprachregeln des Projekts. Ein Test prüft beide Kataloge auf gleiche Schlüssel, Emojis, Gedankenstriche und Semikolons.

## Sicherheit und Datenschutz im Browser

Die Content Security Policy erlaubt nur Quellen der Anwendung selbst. Ausnahmen sind `blob:` für die Worker von MapLibre, die Herkunft der eingestellten Grundkarte und die Herkunft der zweiten Grundkarte, sobald ihr Dienst `basemap_world` freigegeben ist. Es gibt kein `unsafe-inline`. Stile stehen in Dateien, berechnete Werte setzt die Oberfläche über das CSS-Objektmodell.

## Prüfung

| Prüfung | Ort |
|---|---|
| Kontrast aller Text- und Statuspaare mindestens 4,5 zu 1 | `web/src/test/farben.test.ts` |
| Sortierung der Tabelle, Tastatur der Reiter, Zustände | `web/src/test/bausteine.test.tsx` |
| Kataloge und Formate | `web/src/test/sprache.test.ts` |
| Keine Anfrage an fremde Hosts, keine Konsolenfehler, axe-core ohne Verstoß auf Anmeldung, Rahmen und Komponentenübersicht, 390 px ohne waagerechten Bildlauf | `web/e2e/rahmen.spec.ts` |
| Kontrast der Status- und Datenfarben, Reihenfolge von viridis | `web/src/test/farben.test.ts` |
| Zustandsmatrix mit axe-core bei 1440 px, 320 px, 200 Prozent Zoom und in erzwungenen Farben, Tastaturdurchgang, Statusmeldungen der Analysen | `web/e2e/barrierefreiheit.spec.ts`, Umfang und Grenzen in `docs/barrierefreiheit.md` |

Die End-to-End-Tests starten den Entwicklungsbetrieb mit frischer Datenbank (E-120) und laufen mit `make e2e` und in `make check`.

## Bildschirmfotos

`pnpm docs:screenshots` im Verzeichnis `web/` nimmt die Kernzustände der Oberfläche als PNG mit doppelter Pixeldichte auf. Ohne weitere Angaben startet der Lauf einen eigenen Entwicklungsbetrieb mit frischer Datenbank `feldblick_bilder` und einem Kaltstart der GPU von 25 Sekunden, damit der Zustand „startet“ zu sehen ist. Mit `FELDBLICK_URL`, `FELDBLICK_EMAIL` und `FELDBLICK_PASSWORT` läuft er gegen eine beliebige Instanz mit einem Konto der Administration. Den Upload nimmt er bei gedrosselter Verbindung auf, damit der Fortschritt zu sehen ist. Fehlen dort die Daten, legt er Projekt, Erhebung, Probeflächen, Fotos, Zählungen, benannte Cluster und einen Validierungslauf über die Schnittstelle an und findet sie bei jedem weiteren Lauf wieder. `BILDER_ZIEL` setzt das Zielverzeichnis, sonst landen die Bilder in `docs/bilder/`.

Im eigenen Entwicklungsbetrieb setzt der Lauf die Schwelle `review.min_probability` vor dem Hochladen auf 0,95, sonst bliebe die Prüfliste mit den Wahrscheinlichkeiten des Simulators leer (E-298).

`make bilder` erledigt alles in einem Schritt. Es legt bei Bedarf mit `tools/grundkarte/auszug.py` einen Auszug der Grundkarte von basemap.de im grauen Stil an, baut die Oberfläche und nimmt die Bilder auf. Die Fotos sind echte Wiesen und Pflanzen unter CC BY 4.0 und CC0, Herkunft und Änderungen stehen in `web/bildschirmfotos/fotos/quellen.json`. `tools/testdaten/bildschirmfotos.py` erzeugt sie neu. Das Beispiel liegt in offener Ackerlandschaft. Vor den Fotos übernimmt der Lauf den Validierungslauf über die Oberfläche als Kalibrierung. Ohne Vorwissen zeigen die Fotos dann kalibrierte Werte. Mit Vorwissen bleiben es Modellwerte, solange das Gewicht des Vorwissens nicht am Kalibrierteil bestimmt ist. Die GPU arbeitet wie im Betrieb nur in Sitzungen nach Bedarf. Jede Ansicht wird in jeder Breite darauf geprüft, dass nichts seitlich über den Rand ragt.

| Zustand | Datei | Breiten |
|---|---|---|
| Projektübersicht | `projekte` | 1440, 1280 |
| Erhebung mit Karte und Kontextebene | `erhebung-karte` | 1440, 1280 |
| Upload mit Fortschritt | `upload` | 1440, 1280, 390 |
| Foto mit Arten und Vorhersagemenge | `foto-arten` | 1440, 1280, 390 |
| Foto mit Vorwissen aus Fundmeldungen | `foto-vorwissen` | 1440 |
| Foto mit Clusterkarte im Vergleich | `foto-struktur` | 1440, 1280 |
| Foto mit Zählung | `foto-zaehlung` | 1440, 1280 |
| Foto mit Kontext | `foto-kontext` | 1440, 1280 |
| Prüfliste | `pruefliste` | 1440, 1280, 390 |
| Begutachtung mit Markierungen | `begutachtung` | 1440, 1280 |
| Auswertung mit Beschreibung | `auswertung-beschreibung` | 1440, 1280 |
| Auswertung mit Ordination | `auswertung-ordination` | 1440, 1280 |
| Validierungslauf mit Herkunft, Dauer und Kosten | `lauf` | 1440, 1280 |
| Validierungslauf mit Zuverlässigkeit und Vorhersagemengen | `lauf-diagramme` | 1440, 1280 |
| Reifegrad | `reifegrad` | 1440, 1280 |
| Betrieb mit startender GPU | `betrieb-gpu` | 1440, 1280 |
| Kosten der GPU | `betrieb-kosten` | 1440, 1280 |
| Entwicklerseite | `entwickler` | 1440, 1280 |
| Komponentenübersicht | `gestaltung` | 1440, 1280 |
| Foto, Prüfliste, Lauf und GPU auf Englisch | `en-…` | 1440 |

Ein zweiter Test „Bilder der Handbücher“ nimmt zwölf Bilder für das [Anwenderhandbuch](anwenderhandbuch.md) und das [Begutachtungshandbuch](begutachtungshandbuch.md) nach `docs/bilder/handbuch/` auf, bei 1440 Pixeln Breite und einfacher Pixeldichte, damit die Dateien klein bleiben. `pnpm docs:screenshots -g "Bilder der Handbücher"` startet ihn allein. Für die Dauer der Aufnahme setzt er das Hinweisband der Instanz auf den Text der Demonstration und stellt danach das vorige Band wieder her. Vor jedem Bild prüft er, dass das Band zu sehen ist und dass weder das Passwort des Kontos noch ein API-Schlüssel oder Worker-Token auf der Seite oder in einem Eingabefeld steht. Der Browser läuft mit deutscher Sprache des Prozesses, damit Datumsfelder deutsch erscheinen. `app/tests/test_lieferung.py` prüft, dass jedes Bild der Handbücher vorhanden ist und jedes Bild des Ordners genutzt wird.

Die Fotos im Entwicklungsbetrieb sind erzeugte Testbilder und die Grundkarte ist leer, weil der Betrieb ohne Netz läuft. Für Aufnahmen mit echten Fotos und Grundkarte läuft der Befehl mit `FELDBLICK_URL` gegen eine Instanz, die solche Daten hat.

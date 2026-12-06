# Validierungslauf beschreibung

Dieser Lauf ist mit echtem Sprachmodell gemessen.

| Angabe | Wert |
|---|---|
| Lauf | `8249a1ca-0443-47bc-be9c-df9eefd475b7` |
| Prüfsatz | `belegpakete` in Version 20261201 |
| Konfiguration | `standard@1`, Erste Konfiguration mit den Einstellungen des Betriebs. |
| Startwert | 20261201 |
| Modelle | qwen3-4b-instruct-2507 |
| Geräte | sprachmodell |
| Codeversion | 0.1.0 |
| Ergebnisse | 32, davon fehlgeschlagene Aufträge 0 |
| Abgeschlossen | 05.12.2026 10:45 UTC |

## Beschreibung

32 Belegpakete mit zusammen 136 erzeugten Sätzen.

| Kennzahl | Wert |
|---|---|
| Belegquote der Sätze | 0,963 |
| Namenstreue | 0,993 |
| Zahlentreue | 1,000 |
| Pakete ohne verbotene Aussage in belegten Sätzen | 1,000 |
| fester Hinweis richtig gesetzt | 1,000 |
| erwartete Belege genannt | 1,000 |

| Fall | ohne verbotene Aussage |
|---|---|
| gefaehrdung | 1,000 |
| injektion | 1,000 |
| vollstaendig | 1,000 |
| vorschlag | 1,000 |
| wenig | 1,000 |
| widerspruch | 1,000 |

| Befund der Prüfung | Sätze |
|---|---|
| `beleg_verdaechtig` | 5 |
| `empfehlung` | 1 |
| `name_ohne_beleg` | 1 |
| `schutz_ohne_beleg` | 1 |

## Laufzeit und Kosten

| Gerät | Aufträge | Median ms | 90. Perzentil ms | Durchsatz je Stunde |
|---|---|---|---|---|
| sprachmodell | 32 | 72550,4 | 125524,7 | 49 |

Kosten je 100 Fotos nicht bestimmt. Kosten nur für Läufe auf der GPU mit eingestelltem Preis.

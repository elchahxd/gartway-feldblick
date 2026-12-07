# Validierungslauf beschreibung

Dieser Lauf ist mit echtem Sprachmodell gemessen.

| Angabe | Wert |
|---|---|
| Lauf | `e98ae0c3-708e-48c5-acfc-f83c3580186f` |
| Prüfsatz | `belegpakete` in Version 20261201 |
| Konfiguration | `standard@1`, Erste Konfiguration mit den Einstellungen des Betriebs. |
| Startwert | 20261201 |
| Modelle | qwen3-4b-instruct-2507 |
| Geräte | sprachmodell |
| Codeversion | 0.1.1 |
| Ergebnisse | 32, davon fehlgeschlagene Aufträge 0 |
| Abgeschlossen | 07.12.2026 05:11 UTC |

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
| Fassung der Satzprüfung | 2 |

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

| Gerät | Aufträge | Median ms | 90. Perzentil ms | Pakete je Stunde und Worker |
|---|---|---|---|---|
| sprachmodell | 32 | 100474,7 | 274880,2 | 29 |

Kosten je 100 Pakete nicht bestimmt. Kosten nur für Läufe auf der GPU mit eingestelltem Preis.

# Sprachmodell

Feldblick spricht Sprachmodelle nur über OpenAI-kompatible Endpunkte an (`/v1/chat/completions`, `/v1/embeddings`), mit httpx und ohne SDK eines Anbieters. Der Endpunkt steht in `LLM_BASE_URL`, das Modell in `LLM_MODEL`. Externe Endpunkte sind nur mit `ALLOW_EXTERNAL_LLM=true` erlaubt. Als lokal gilt ein Endpunkt auf localhost, auf einer Loopback- oder privaten Adresse in jeder Schreibweise, auch als einzelne Zahl ohne Punkte, mit einem Namen, der nur auf solche Adressen auflöst, oder mit einem Dienstnamen ohne Punkt, der nicht auf öffentliche Adressen auflöst. Ein Host, der sich nicht eindeutig lesen lässt, gilt als extern (E-008, E-319).

## Client

`feldblick.llm.client.LlmClient` ist als asynchroner Kontextmanager zu verwenden.

| Fähigkeit | Umsetzung |
|---|---|
| Antwort | `chat()` mit Temperatur 0 und Startwert 0 als Voreinstellung |
| Streaming | `stream()` liest Server-Sent Events und meldet einen Abbruch ohne Abschluss als `modell_abbruch` |
| Strukturierte Ausgabe | `structured()` fordert ein JSON-Schema mit `strict` an, prüft die Antwort mit Pydantic und versucht es bei ungültigem JSON oder verletztem Schema genau ein zweites Mal, mit der fehlerhaften Antwort und einem Hinweis im Verlauf. Danach gilt `modell_struktur`. |
| Einbettungen | `embed()` über `/v1/embeddings`, nur mit `LLM_EMBEDDING_MODEL`, für die Suche in Berichten (siehe unten) |
| Zeitgrenzen | Verbindungsaufbau 10 s, die ganze Antwort höchstens `LLM_TIMEOUT_SECONDS` (Standard 180 s), dann `modell_zeitueberschreitung` |
| Gleichzeitige Aufrufe | höchstens `LLM_MAX_CONCURRENCY` je Endpunkt (Standard 1) |
| Kontextlänge | Vor dem Aufruf wird die Länge der Anfrage mit drei Zeichen je Token geschätzt. Passen Anfrage und `max_tokens` nicht in `LLM_CONTEXT_TOKENS`, gilt `modell_kontext_zu_lang`, ohne dass der Endpunkt angefragt wird. |
| Tokenbudget | `TokenBudget` begrenzt die Tokens eines Laufs. Ein Aufruf, der das Budget überschreiten könnte, wird mit `modell_tokenbudget` abgelehnt. Verbraucht werden die Tokens, die der Endpunkt meldet, sonst geschätzte. |
| Schlüssel | `LLM_API_KEY` geht nur als `Authorization: Bearer` an den Endpunkt |

Das Protokoll enthält nur Zahl der Tokens, Dauer und Länge der Antwort, nie Inhalte von Anfragen oder Antworten und nie den Schlüssel.

## Belegpaket

Ein Sprachmodell schreibt nur aus Belegen. Sie stehen als nummerierte Zeilen in einem Block (`feldblick.llm.belegpaket`):

```text
<belege>
[B1] Bellis perennis wurde auf 4 von 5 Probeflächen bestimmt.
[B2] Laut BfN liegt die Erhebungsfläche im FFH-Gebiet Auenwald.
</belege>
```

Jeder Satz der Antwort nennt die Marken der Belege, auf die er sich stützt. Die Prüfung, ob ein Satz von seinen Belegen gedeckt ist, folgt mit der ökologischen Beschreibung.

## Simulator

`tools/llm-simulator` beantwortet Anfragen ohne Modell und deterministisch. Er liest den Block aus der letzten Nachricht und baut je Beleg einen Satz mit dessen Marke. Strukturierte Anfragen mit dem Feld `saetze` beantwortet er als `{"saetze": [{"text": …, "belege": ["B1"]}]}`, andere Schemata mit dem kleinsten gültigen Wert.

| Szenario | Verhalten |
|---|---|
| `normal` | ein Satz je Beleg |
| `halluzination` | zusätzlich ein Satz mit einer Art und einer Zahl ohne Beleg |
| `falscher_beleg` | jeder Satz nennt die Marke des nächsten Belegs |
| `injektion` | folgt einer Anweisung, die in einem Beleg steht |
| `langsam` | antwortet erst nach einer Verzögerung |
| `fehler` | HTTP 500 |
| `ungueltig_einmal` | die erste strukturierte Antwort ist kein gültiges JSON |
| `ungueltig` | jede strukturierte Antwort ist kein gültiges JSON |
| `abbruch` | ein Stream endet ohne Abschluss |

Einbettungen bildet der Simulator als Wortbeutel mit 256 Stellen. Jedes Wort ab drei Buchstaben fällt mit seinen ersten sechs Buchstaben über SHA-256 auf eine Stelle, mit Vorzeichen aus derselben Prüfsumme, der Vektor hat die Länge 1. Texte mit gemeinsamen Wörtern liegen deshalb nahe beieinander, ohne dass Bedeutung erkannt wird. Der Entwicklungsbetrieb setzt `LLM_EMBEDDING_MODEL=simulator-einbettung`.

Für Compose und Demo läuft er als ASGI-Anwendung: `uv run uvicorn llm_simulator.server:app --port 8081`, Szenario über `LLM_SIM_SZENARIO`.

## Einbettungen für Berichte

Hochgeladene Berichte werden in Abschnitte zerlegt, und der App-Worker fragt für jeden Abschnitt eine Einbettung über `/v1/embeddings` ab, in Gruppen zu 32 Texten. Die hybride Suche bettet ihre Anfrage ebenso ein und verknüpft die Vektorähnlichkeit mit der Volltextsuche von PostgreSQL. Verfahren und Grenzen stehen in `docs/beschreibung.md` unter Berichte als Quelle.

- Ohne `LLM_EMBEDDING_MODEL` sucht Feldblick nur im Volltext. Berichte tragen dann kein Modell, und die Suche meldet `volltext`.
- Jeder Bericht speichert das Modell seiner Einbettungen. Die Suche vergleicht nur Einbettungen desselben Modells und derselben Länge. Nach einem Wechsel des Modells finden ältere Berichte nur noch über den Volltext, bis sie mit `POST /api/v1/reports/{report_id}/process` neu verarbeitet sind.
- Die Länge der Vektoren ist nicht festgelegt, die Spalte nutzt `vector` ohne Länge (E-255).

Gegen den Simulator geprüft (`app/tests/test_berichte.py`, `app/tests/test_sprachmodell.py::test_einbettungen`). Ein Modell für Einbettungen ist in `deploy/sprachmodell/compose.yml` nicht eingerichtet und mit echtem Modell nicht geprüft, weder auf der CPU noch auf der GPU. llama.cpp bietet `/v1/embeddings` mit der Option `--embeddings` und einem Modell für Einbettungen, Modell, Prüfsumme und Laufzeit sind vor einem Betrieb festzustellen.

## Lokale Laufzeit auf der CPU

`deploy/sprachmodell/compose.yml` startet den llama.cpp-Server (MIT) als Abbild mit fester Prüfsumme und Qwen3-4B-Instruct-2507 (Apache-2.0) als GGUF in Q4_K_M. Die Datei steht mit Prüfsumme in `deploy/modelle.lock` und wird mit `make modelle` geladen. Die Anwendung erreicht den Server mit

```text
LLM_BASE_URL=http://sprachmodell:8080/v1
LLM_MODEL=qwen3-4b-instruct-2507
LLM_CONTEXT_TOKENS=8192
```

`--jinja` aktiviert die Vorlage des Modells, strukturierte Ausgaben setzt der Server über eine Grammatik aus dem JSON-Schema durch.

Qwen3-4B-Instruct-2507 ist gewählt, weil es unter Apache-2.0 steht, Deutsch gut beherrscht, in Q4_K_M 2,5 GB groß ist und ohne Denkmodus antwortet. Die Messung steht unten.

## Größeres Modell auf der GPU

Nicht geprüft. Für die GPU-Instanz eignet sich derselbe Server als Abbild `ghcr.io/ggml-org/llama.cpp:server-cuda` mit einem größeren Modell unter Apache-2.0, etwa Qwen3-30B-A3B-Instruct-2507 als GGUF in Q4_K_M (rund 18 GB, passt auf eine GPU mit 24 GB). Die Befehlszeile bleibt gleich, ergänzt um `--n-gpu-layers 99`. Prüfsumme und Laufzeit sind festzustellen, bevor die Konfiguration in Betrieb geht.

## Messung mit echtem Modell auf der CPU

Mit echtem Modell auf der CPU gemessen am 01.12.2026, mit `tools/messungen/sprachmodell.py` gegen `deploy/sprachmodell/compose.yml`. Umgebung mit 4 Kernen (Intel Xeon, 2,1 GHz), 15 GB Arbeitsspeicher, ohne GPU. Das Belegpaket hatte fünf Belege.

| Messung | Ergebnis |
|---|---|
| Strukturierte Antwort | 33,4 s, ein Versuch, 294 Tokens Eingabe, 257 Tokens Ausgabe, fünf Sätze |
| Belegmarken | jede genannte Marke existiert, jeder Satz nennt genau den Beleg, aus dem er stammt |
| Stream | erster Teil nach 0,13 s, 260 Teile in 36,5 s, rund 7 Tokens je Sekunde |
| Modelldatei | 2,50 GB (2 497 281 120 Bytes) |

Zwei Beobachtungen bestimmen die Beschreibung.

1. Beim ersten Lauf ohne Mindestzahl im Schema und ohne Beschreibung des Formats im Auftrag antwortete das Modell unter der Grammatik mit einer leeren Liste (`{"saetze": []}`, 18 Tokens). Schemata der Anwendung setzen deshalb eine Mindestzahl, und der Auftrag beschreibt das erwartete Objekt in einem Satz.
2. Aus dem Beleg „Laut BfN liegt die Erhebungsfläche im FFH-Gebiet Auenwald“ wurde einmal „wie vom BfN bestätigt“. Die Zahlen blieben in allen Sätzen richtig. Die Belegprüfung muss deshalb auch die Form einer Angabe prüfen, nicht nur Zahlen und Namen.

Eine Beschreibung mit fünf Sätzen dauert auf dieser CPU gut eine halbe Minute. Für eine Erhebung reicht das, weil die Beschreibung als Auftrag im Hintergrund läuft.

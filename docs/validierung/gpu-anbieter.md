# GPU-Anbieter und Steuerung

Stand 01.12.2026. Die Tabelle trennt, was gegen den Simulator geprüft ist, was gegen
nachgebildete Antworten geprüft ist und was nicht geprüft ist.

| Gegenstand | Stand | Nachweis |
|---|---|---|
| Steuerung mit dem Anbieter `simulator`: Start bei Bedarf, Abarbeitung, Leerlauf und Stopp, gemeldeter Leerlauf, von innen heruntergefahrene Instanz, Budgetsperre vor dem Start, Budget während der Sitzung, Instanz wird nie bereit, Instanz ohne Herzschlag, Höchstlaufzeit, gleichzeitige Takte und Starts ohne Doppelstart, fehlgeschlagener Start mit Pause, manueller Start und Stopp, Kostenverteilung nach GPU-Sekunden | gegen den Simulator geprüft | `app/tests/test_gpu_steuerung.py` |
| `gce`: Anmeldung mit Dienstkonto (signierte Anfrage RS256, Token wiederverwendet), Anmeldung über den Metadatendienst, Start, Stopp, Zustände `TERMINATED`, `STAGING`, `RUNNING`, `STOPPING`, Fehler 403 ohne Token im Fehlerbild | gegen nachgebildete Antworten geprüft | `app/tests/test_gpu_anbieter.py`, Antworten in `app/tests/daten/gpu/` |
| `scaleway`: `poweron`, `poweroff`, Zustände `stopped`, `starting`, `running`, `stopping`, Fehler 404, Verbindungsfehler, Schlüssel nur in `X-Auth-Token` | gegen nachgebildete Antworten geprüft | `app/tests/test_gpu_anbieter.py` |
| Echte Aufrufe an Compute Engine | nicht geprüft | folgt mit der Messung beim Betreiber |
| Echte Aufrufe an Scaleway Instances | nicht geprüft | folgt mit der Messung beim Betreiber |
| `deploy/gpu/instanz-start.sh` auf einer echten Instanz mit GPU | nicht geprüft | Syntax mit shellcheck geprüft |
| Kaltstart und Kosten einer echten Sitzung | nicht geprüft | folgt mit der Messung beim Betreiber |

Die nachgebildeten Antworten folgen den öffentlichen API-Referenzen beider Anbieter und
sind auf die Felder gekürzt, die die Steuerung liest. Sie ersetzen keine Aufzeichnung
echter Antworten. Für eine echte Prüfung braucht es ein Konto beim Anbieter, eine Instanz
mit GPU und ein Dienstkonto oder einen Schlüssel mit den Rechten zum Starten, Stoppen und
Lesen dieser einen Instanz.

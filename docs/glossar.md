# Glossar

Bezeichner im Code, in Tabellen und Spalten sind englisch. Die Oberfläche und die Dokumentation sind deutsch. Die Tabelle ordnet beide einander zu.

| Deutsch | Englisch (Code) | Erläuterung |
|---|---|---|
| Konto | `account` | Lokales Konto mit E-Mail und Passwort |
| Rolle Erfassung | `CONTRIBUTOR` | Erhebungen anlegen, Fotos hochladen, Ergebnisse sehen |
| Rolle Begutachtung | `REVIEWER` | zusätzlich Prüfliste, bestätigen und korrigieren |
| Rolle Projektleitung | `MANAGER` | zusätzlich Projekte, Mitglieder, Auswertung, Export, Validierungsläufe |
| Rolle Administration | `ADMIN` | zusätzlich Betrieb, Modelle, Einstellungen, Konten, Protokoll |
| Sitzung | `session` | Serverseitige Anmeldung im Browser |
| API-Schlüssel | `api_key` | Zugang zur Schnittstelle für Programme |
| Projekt | `project` | Rahmen für Erhebungen und Mitglieder |
| Mitglied | `project_member` | Konto mit Zugang zu einem Projekt |
| Erhebung | `survey` | Zeitraum, Gebiet, Methode und Stichprobenplan |
| Methode | `survey_method` | frei (`FREE`), Quadrat (`QUADRAT`), Transekt (`TRANSECT`), Luftbild (`AERIAL`) |
| Stichprobenplan | `sampling_design` | zufällig (`RANDOM`), systematisch (`SYSTEMATIC`), gelegentlich (`OPPORTUNISTIC`) |
| Probefläche | `plot` | Fläche mit Geometrie und Größe in Quadratmetern |
| Foto | `photo` | Hochgeladenes Bild mit Metadaten |
| Aufnahmeart | `capture_kind` | Nahaufnahme (`CLOSEUP`), Draufsicht (`TOPDOWN`), Schrägaufnahme (`OBLIQUE`), Landschaft (`LANDSCAPE`), Luftbild (`AERIAL`) |
| Herkunft | `provenance` | Woher eine Angabe stammt (Modell, Metadaten, Begutachtung, EXIF, Karte, Gerät, GeoTIFF, Import) |
| Qualitätsbefund | `quality_findings` | Unschärfe, Belichtung, Auflösung, fehlender Ort |
| Auftrag | `job` | Eintrag der Warteschlange |
| Worker | `worker` | Prozess, der Aufträge abholt |
| Warteschlange | `queue` | `APP` für den App-Worker, `CPU` und `GPU` für Analyse-Worker |
| Lease | `lease_until` | Frist, bis zu der ein Auftrag einem Worker zugeteilt bleibt |
| Herzschlag | `heartbeat` | Lebenszeichen eines Workers, verlängert den Lease |
| Rückstellung | `run_after` | Zeitpunkt, ab dem ein zurückgestellter Auftrag wieder zugeteilt wird |
| Analyseart | `kind` | Art eines Auftrags, etwa Bildzuordnung (`capture_kind`) oder Artbestimmung (`species`) |
| Startwert | `seed` | Startwert für Zufallszahlen, macht Ergebnisse wiederholbar |
| Codeversion | `code_version` | Fassung des Codes, mit der ein Ergebnis entstand |
| Taxon | `taxon` | Art, Gattung oder Familie mit GBIF-Schlüssel |
| Kandidatenliste | `candidate_list` | Taxa, unter denen die Artbestimmung wählt |
| Artengruppe | `group` | Gruppe einer Kandidatenliste, etwa Gefäßpflanzen, Bestäuber, Großpilze oder Moose |
| Motiv | `subjects` | Zuordnung einer Nahaufnahme zu Pflanze, Bestäuber, Pilz oder Moos, wählt die Kandidatenliste |
| Wahl der Liste | `species_lists` | Regeln, nach denen eine Artbestimmung ihre Kandidatenliste erhält |
| Artbestimmung | `species_prediction` | Kandidaten mit kalibrierter Wahrscheinlichkeit |
| Vorhersagemenge | `prediction_set` | Konforme Menge mit einstellbarer Abdeckung |
| Vorwissen | `prior` | Ortsbezogene Häufigkeit aus GBIF-Nachweisen. Im Validierungslauf nur aus den Jahren vor der Beobachtung |
| Erkennung, Markierung | `detection` | Blüte, Krone oder Objekt im Bild |
| Strukturanalyse | `structure_result` | Merkmalskarte, Cluster und Flächenanteile |
| Gemeinsame Projektion | `structure_projection` | PCA-Basis, die für mehrere Fotos gilt |
| Cluster | `structure_cluster` | Gruppe ähnlicher Bildmerkmale mit Flächenanteil |
| Lebensraumkontext | `habitat_context` | Landbedeckung, Schutzgebiete, Höhe, Lebensraumvorschlag |
| Lebensraumvorschlag | `habitat_suggestion` | Zero-Shot-Einstufung des Fotos in Lebensraumtypen |
| Lebensraumtyp | `habitat` | Grünland, Acker, Blühstreifen, Saum und Hecke, Wald, Feuchtgebiet, Siedlung |
| Landbedeckung | `landcover` | Klasse aus ESA WorldCover am Ort und Anteile im Umkreis |
| Schutzgebiet | `protected_area` | Gebiet aus dem Import der Daten des BfN, mit Kategorie |
| Widerspruch | `conflict` | Lebensraumvorschlag passt nicht zur Landbedeckung |
| Bytebereich | `range` | Teil einer Datei, per HTTP-Range-Anfrage gelesen |
| Beleg | `evidence` | Quelle mit Zitierweise, Lizenz, Abrufzeit und Prüfsumme |
| Taxoninformation | `taxon_source` | Zusammenfassung eines externen Dienstes zu einem Taxon |
| Interaktion | `interaction` | Beziehung zu einem Partnertaxon laut GloBI, etwa bestäubt von |
| Namensabgleich | `match` | Zuordnung eines Namens zum GBIF Backbone |
| Gefährdungskategorie | `iucn_category` | Kategorie der IUCN Red List laut GBIF |
| Dienst-Attrappe | `dienst_attrappen` | Ersatz externer Dienste mit aufgezeichneten Antworten |
| Ökologische Beschreibung | `summary` | Text aus belegten Aussagen |
| Begutachtung | `review` | Entscheidung von Fachleuten zu einem Ergebnis |
| Vier-Augen-Prüfung | `four_eyes` | Zweite Bestätigung durch ein anderes Konto |
| Prüfsatz | `dataset` | Daten mit Labels für die Validierung |
| Aufteilung | `split` | Kalibrierteil (`CALIBRATION`) und Prüfteil (`TEST`) |
| Validierungslauf | `validation_run` | Messung eines Arbeitsablaufs auf einem Prüfsatz |
| Reifegrad | `trl_assessment` | Technology Readiness Level je Arbeitsablauf |
| GPU-Sitzung | `gpu_session` | Zeitraum von Start bis Stopp einer GPU-Instanz |
| Modellregister | `model_registry` | Modelle mit Revision, Lizenz und aktiver Konfiguration |
| Einstellungen | `instance_settings` | Fachliche Einstellungen der Instanz |
| Zwischenspeicher | `external_cache` | Antworten externer Dienste je Rasterzelle |
| Protokoll, Audit | `audit_event` | Unveränderliche Aufzeichnung von Aktionen |
| Kaltstart | `gpu_session.ready_at` | Zeit von der Startanforderung bis zur laufenden GPU-Instanz |
| Leerlaufmeldung | `worker.idle_reported_at` | Meldung eines Workers, dass er seit einer Frist keinen Auftrag erhielt |
| Budgetsperre | `gpu_budget` | Kein GPU-Start, weil das Restbudget des Monats nicht reicht |
| Takt | `TICKS` | Regelmäßige Aufgabe des App-Workers, etwa die GPU-Steuerung |
| Analyseweg | `pathways` | Analysen, die je Aufnahmeart auf die Bildzuordnung folgen |
| Folgeanalyse | `then` | Analyse, die nach erfolgreichem Abschluss einer anderen entsteht |
| Generation | `params.generation` | Nummer einer Analysekette, steigt mit jeder Korrektur der Bildzuordnung |
| Qualitätsbefund | `quality_findings` | Hinweis zu Unschärfe, Belichtung, Auflösung oder fehlendem Ort |
| Metadatenhinweis | `capture_kind.hints` | Regel, die Wahrscheinlichkeiten der Bildzuordnung nach Metadaten gewichtet |
| Kandidatenliste | `candidate_list` | Arten, unter denen die Artbestimmung wählt |
| Temperatur | `model_registry.config.temperature` | Teiler der Rohwerte aus der Kalibrierung |
| Vorhersagemenge | `prediction_set` | Arten, die mit dem eingestellten Niveau die richtige enthalten |
| Konformitätswert | `conformal_scores` | Kumulierte Wahrscheinlichkeit bis zur richtigen Art auf dem Kalibrierteil |
| Rangstufe | `higher_rank` | Gesicherter Vorschlag auf Ebene der Gattung oder Familie |
| Prüfliste | `needs_review` | Vorschläge, die Fachleute ansehen sollen |
| Objektsatz | `object_set` | Klassen, Gruppen und Kachelung einer Erkennung |
| Markierung | `detection` | Erkannter oder ergänzter Rahmen im Bild |
| Zählung | `count_result` | Erwartungswert und Intervall je Gruppe |
| Anzeigeschwelle | `display_threshold` | Grenze für die Darstellung, ohne Wirkung auf die Zählung |
| Maßstab | `massstab` | Rahmen mit bekannter Kantenlänge im Bild |
| Dichte | `density` | Zählung je Quadratmeter mit Annahmen |
| Strukturanalyse | `structure` | Dichte Bildmerkmale mit Projektion und Clustern |
| Merkmalskarte | `pca`, `varimax` | Erste drei Achsen der Projektion als Farbbild |
| Clusterkarte | `clusters` | Bildbereiche mit ähnlichen Merkmalen |
| Projektion | `structure_projection` | PCA mit Varimax-Drehung, gemeinsam für eine Erhebung |
| Vorschauqualität | `vorschau` | Verkleinerte Strukturanalyse auf der CPU ohne Spiegelungen |
| Vielfalt der Bildstruktur | `diversity_index` | Shannon-Index über die Flächenanteile der Cluster |
| Rasterzelle | `query_grid_degrees` | Verallgemeinerte Koordinate, die als einzige an externe Dienste geht |
| Zwischenspeicher | `external_cache` | Antworten externer Dienste mit Abrufzeit und Prüfsumme |
| Beleg | `evidence` | Quelle mit Adresse, Abrufzeit, Zitierweise und Prüfsumme |
| Glättung | `smooth` | Rückgriff von Umkreis auf Bundesland und Deutschland |
| Bodenauflösung | `ground_resolution_m` | Kantenlänge eines Pixels am Boden in Metern, bei rechteckigen Pixeln das geometrische Mittel der Kanten, aus der Georeferenz oder als Angabe |
| Kronenfläche | `area_m2` | Fläche der Ellipse im Rahmen einer Krone in Quadratmetern |
| Kronen je Hektar | `per_hectare` | Kronenzahl mit Intervall geteilt durch die Bildfläche in Hektar |
| Deckungsklasse | `cover_class` | Sammelklasse für die Benennung eines Clusters, etwa Gräser oder offener Boden |
| Gemeinsame Cluster | `shared_clusters` | Cluster, deren Zentren aus einem Ergebnis der Erhebung stammen und in allen Bildern dieselbe Nummer tragen |
| Zusammensetzung | `composition` | Flächenanteile je benannter Klasse einer Probefläche |
| Bray-Curtis | `bray_curtis` | Unähnlichkeit zweier Zusammensetzungen, Summe der Differenzen geteilt durch Summe der Anteile |
| Hochrechnung | `extrapolation` | Mittlere Dichte mal Gesamtfläche, nur mit Stichprobenplan |
| Annahmen | `assumptions` | Abschnitt jeder Schätzung zu Plan, Erfassungsbereich, Rändern, Erkennung und Unsicherheit |
| Erkennungsleistung | `leistung` | Präzision und Trefferquote aus einem Validierungslauf |
| Sprachmodell | `llm` | Modell hinter einem OpenAI-kompatiblen Endpunkt, schreibt Beschreibungen aus Belegen |
| Belegpaket | `belegpaket` | Block `<belege>` mit nummerierten Belegen `[B1]`, `[B2]` für das Sprachmodell |
| Belegmarke | `evidence marker` | Marke wie `[B2]`, mit der ein Satz seinen Beleg nennt |
| Strukturierte Ausgabe | `structured output` | Antwort nach JSON-Schema, mit Pydantic geprüft |
| Tokenbudget | `token budget` | Obergrenze der Tokens eines Laufs |
| Sprachmodell-Simulator | `llm-simulator` | Deterministischer Ersatz für das Sprachmodell in Tests und Demo |
| Ökologische Beschreibung | `summary` | Kurzer Text zu Foto, Probefläche oder Erhebung aus geprüften Sätzen |
| Belegprüfung | `check` | Prüfung jedes Satzes gegen das Belegpaket mit Befunden |
| Befund | `finding` | Grund, warum ein Satz nicht als belegt gilt, etwa `zahl_ohne_beleg` |
| Verdächtiger Beleg | `suspicious` | Eintrag mit anweisungsähnlichem Text, trägt allein keinen Satz |
| Freigabe | `release` | Veröffentlichung einer Version durch die Projektleitung |
| Bericht | `report` | PDF wie eine regionale Artenliste oder ein Kartierbericht, mit Herkunft und Nutzungsrecht, Quelle der Beschreibung |
| Herkunft eines Berichts | `origin` | Herausgeber, Jahr und Fundstelle eines Berichts |
| Nutzungsrecht | `rights` | Lizenz oder Genehmigung, unter der ein Bericht genutzt werden darf |
| Abschnitt | `report_section` | Textstück eines Berichts auf genau einer Seite, mit Volltextindex und Einbettung |
| Einbettung | `embedding` | Vektor eines Textes aus `/v1/embeddings`, für die Ähnlichkeitssuche |
| Hybride Suche | `hybrid search` | Volltext und Vektorähnlichkeit, verknüpft nach Reciprocal Rank Fusion |
| Stichprobenplan (gespeichert) | `sampling_plan` | Art, Startwert, Abstand, Versatz und Hinweise eines erzeugten Plans |
| Rasterplan | `GRID` | Probeflächen im festen Abstand mit zufälligem Start |
| Zufallsplan | `RANDOM` | Probeflächen an zufälligen Punkten mit Mindestabstand |
| Zuordnung über den Ort | `assign` | Foto zur Probefläche, in der oder nahe der sein Ort liegt |
| Abweichung | `abweichung` | Zuordnung von Hand widerspricht dem Aufnahmeort |
| Schreibschutz | `erhebung_abgeschlossen` | Abgeschlossene Erhebung nimmt nur Begutachtungen an |
| Prüfliste | `review queue` | Offene Ergebnisse nach Priorität für die Begutachtung |
| Zweitprüfung | `second review` | Zustimmung oder Ablehnung einer zweiten Person bei Vier-Augen-Prüfung |
| Begutachtungs-Prüfsatz | `begutachtung-{projekt}` | Wachsender Prüfsatz aus abgeschlossenen Begutachtungen |
| Bestätigungsquote | `sample metric` | Anteil unverändert bestätigter Vorschläge in der Zufallsstichprobe |
| Export | `export` | ZIP-Archiv einer Erhebung oder eines Projekts als CSV, GeoJSON oder Darwin Core Archive |
| Darwin Core Archive | `dwca` | Austauschformat für Biodiversitätsdaten mit Kern, Erweiterungen, `meta.xml` und `eml.xml` |
| Verallgemeinerung | `generalize` | Ort auf die Mitte einer Rasterzelle gesetzt, Umrisse entfernt |
| Prüfsatz | `dataset` | Feste Sammlung mit Labels, Herkunft und Lizenz je Eintrag, Manifest im Repository |
| Validierungsergebnis | `validation_result` | Ergebnis eines Eintrags in einem Validierungslauf mit Erwartung, Vorhersage und Laufzeit |
| Laufkonfiguration | `RunConfig` | Einstellungen eines Validierungslaufs mit Name, Version und Grund |
| Erwarteter Kalibrierungsfehler | expected calibration error (ECE) | Mittlerer Abstand zwischen Wahrscheinlichkeit und Trefferquote |
| Bereinigter Rand-Index | adjusted rand index (ARI) | Übereinstimmung zweier Zerlegungen, bereinigt um den Zufall |
| Kalibrierteil, Prüfteil | `kalibrierung`, `pruefung` | Teil zum Wählen von Kalibrierung und Schwellen, Teil zum Berichten |
| Top-1, Top-5 | `top1`, `top5` | Anteil der Fotos, bei denen die richtige Art an erster Stelle oder unter den ersten fünf steht |
| Belegquote | `belegquote` | Anteil der Sätze einer Beschreibung, die ein Beleg aus dem Belegpaket trägt |
| Zahlentreue | `zahlentreue` | Anteil der Sätze ohne Zahl, die im Belegpaket fehlt oder dort anders steht |
| McNemar-Test | McNemar test | Vergleich zweier Modelle auf denselben Fotos über die Fälle, in denen nur eines richtig liegt |
| Analyse-Simulator | `tools/analyse-simulator` | Worker mit festen Ergebnissen ohne Modelle, für Tests, Demo und Probeläufe |
| Messpaket | `deploy/messpaket/messung.sh` | Wiederholt die Validierungsläufe auf einer GPU und schreibt Bericht, Archiv und Demo-Paket |
| Feldmodus | `/feld/` | Oberfläche für Telefone mit Kamera, Ortung und Warteschlange im Gerät |
| Hinweisband | `banner_text` | Zeile über jeder Seite einer Instanz, etwa für ein Demonstrationssystem |
| Dublettengruppe | `duplicate_group` | Bilder mit fast gleichem Wahrnehmungs-Hash |
| Datenblatt | `docs/validierung/pruefsaetze/` | Herkunft, Auswahl, Zahlen, Lizenzen, Verzerrungen und Trainingsrisiko eines Prüfsatzes |
| Aufbewahrungsfrist | `retention` | Dauer, nach der der Löschjob Daten einer Art entfernt |
| Löschjob | `aufbewahrung` (Takt), `retention.run` | Täglicher Lauf, der die Fristen durchsetzt und ins Protokoll schreibt |
| Offline-Betrieb | `offline`, `OFFLINE_MODE` | Keine Anfrage an externe Dienste, nur Zwischenspeicher |
| Abgeschalteter Dienst | `services_off` | Freigegebener Dienst, den die Administration zur Laufzeit abgeschaltet hat |
| Modellsperre | `deploy/modelle.lock` | Feste Revision, Prüfsumme und Lizenz je Modellgewicht |
| Sicherung | backup, `deploy/backup.sh` | Verzeichnis unter `sicherungen/` mit Datenbankabzug, Volumes `daten` und `geheim`, `.env` und Prüfsummen |
| Abgeleitete Dateien | derivatives, `abgeleitet/` | Vorschaubilder und Kachelpyramide eines Fotos, jederzeit aus dem Original neu erzeugbar |
| Rückfall | rollback, `deploy/rollback.sh` | Rückkehr zur vorigen Version nach einem Update, wahlweise mit der Sicherung davor |
| Rückfallstand | `sicherungen/rueckfall.env` | Voriger Commit, vorige Version, Sicherung und Profile vor dem letzten Update |
| Nachtest | `retest` | Validierungslauf auf dem Begutachtungs-Prüfsatz, den der App-Worker nach einer Änderung an Modell oder Schwellen anlegt, mit Verweis auf den vorherigen Stand |
| Stand der Modellkonfiguration | `fingerprint` | Prüfsumme aus aktivem Registereintrag der Artbestimmung und Schwellen der Prüfliste |
| Anlass eines Laufs | `context` | Angaben in `validation_run.context`, etwa Stand und Vorgänger eines Nachtests |
| Fehleranalyse | `errors` | Falsche Artbestimmungen aus Läufen und Begutachtungen mit Filtern und Export |
| Beobachtung | `monitoring` | Wochenverlauf von Wahrscheinlichkeit und Mengengröße je Projekt mit Warnschwellen |
| Idempotenzschlüssel | `Idempotency-Key` | Kennung einer schreibenden Anfrage, die der Server je Absender genau einmal bearbeitet |
| ETag | `ETag`, `If-None-Match` | Prüfwert einer Antwort, mit dem ein Programm unveränderte Daten ohne Übertragung erkennt |
| Webhook | `webhook` | Adresse, an die der Server fertige Aufträge eines Projekts mit Signatur meldet |
| Zustellung | `webhook_delivery` | Eine Nachricht an einen Webhook mit allen Versuchen, Antwortcode und Dauer |
| Vertragstest | Schemathesis | Prüfung der Antworten gegen die OpenAPI-Beschreibung mit erzeugten Anfragen |
| Referenz | `/api/v1/docs` | Seite zum Lesen und Ausprobieren der OpenAPI-Beschreibung |

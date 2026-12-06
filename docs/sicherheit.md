# Sicherheit

Dieses Dokument beschreibt Schutzziele, Vertrauensgrenzen und Bedrohungen von Feldblick mit der jeweiligen Maßnahme und dem Test, der sie prüft. Betriebliche Schritte wie Sicherung, Aktualisierung und Geheimnisverwaltung stehen im Betriebshandbuch.

## Schutzziele

- **Vertraulichkeit.** Fotos, genaue Orte, Konten und Geheimnisse bleiben in der Installation. Fotos verlassen das System nie, Orte nur als Rasterzelle.
- **Integrität.** Ergebnisse, Begutachtungen und Freigaben ändern nur berechtigte Konten, und jede Änderung steht mit Person und Zeitpunkt im Protokoll. Modelle laufen nur mit geprüften Gewichten.
- **Verfügbarkeit und Kosten.** Fehlerhafte oder böswillige Eingaben legen weder Anwendung noch Worker lahm. Die GPU kostet höchstens das eingestellte Budget.
- **Nachvollziehbarkeit.** Jedes Ergebnis nennt Modell, Revision, Parameter, Startwert und Codeversion.

## Vertrauensgrenzen

| Grenze | Was sie trennt | Schutz |
|---|---|---|
| Browser und Anwendung | Konten mit Rollen von der API | Sitzungscookie mit `HttpOnly`, `Secure` und `SameSite=Strict`, CSRF-Token und Prüfung der Herkunft, Rechte je Route und Projekt |
| Programme und Anwendung | API-Schlüssel von der API | Schlüssel nur als Hash, begrenzt auf Projekte und Rechte, Ablauf und Widerruf, eigene Anfragegrenze |
| Worker und Anwendung | Analyse-Worker von Aufträgen und Dateien | Worker-Token nur als Hash, Dateien über signierte Adressen mit kurzer Gültigkeit, Ergebnisse gegen Schema und Lease geprüft |
| Anwendung und externe Dienste | Installation vom Netz | feste Hosts je Dienst, Schalter je Dienst und Offline-Betrieb, Koordinaten nur als Rasterzelle, keine Fotos |
| Anwendung und Sprachmodell | Belegpaket von der Beschreibung | Belege als Daten in einem festen Schema, Antwort nach Schema, Belegprüfung jedes Satzes, externer Endpunkt nur mit `ALLOW_EXTERNAL_LLM=true` |
| Anwendung und GPU-Anbieter | Steuerung der Instanz | eigenes Dienstkonto mit Start, Stopp und Abfrage, Budget, Leerlaufgrenze und Höchstdauer |
| Modellquellen und Worker | Gewichte aus dem Netz | Sperrdatei mit Revision und SHA-256 je Datei, nur `safetensors` und GGUF |

## Bedrohungen

| Bedrohung | Maßnahme | Test |
|---|---|---|
| Sitzungsdiebstahl | Cookie mit `HttpOnly`, `Secure`, `SameSite=Strict`, neue Kennung bei jeder Anmeldung, nur der Hash der Kennung in der Datenbank, Leerlaufgrenze | `app/tests/test_anmeldung.py::test_cookie_attribute_und_neue_sitzungskennung`, `::test_leerlauf_beendet_sitzung` |
| Erraten von Passwörtern | Argon2id, Begrenzung der Anmeldeversuche, allgemeine Anfragegrenze mit `Retry-After` | `app/tests/test_anmeldung.py::test_falsches_passwort_und_begrenzung`, `app/tests/test_anfragegrenze.py::test_grenze_greift_mit_retry_after` |
| CSRF | CSRF-Token für jede ändernde Anfrage einer Sitzung, Prüfung von `Origin` | `app/tests/test_anmeldung.py::test_csrf_und_herkunft` |
| Rechteausweitung und Zugriff auf fremde Projekte | Zugriffsklasse an jeder Route, Rolle und Mitgliedschaft je Projekt, Schlüssel mit Rechten und Projekten | `app/tests/test_rechtematrix.py::test_jede_route_hat_eine_zugriffsklasse`, `::test_rechtematrix`, `app/tests/test_anmeldung.py::test_schluessel_ablauf_widerruf_und_begrenzung` |
| Direkter Zugriff auf Dateien ohne Berechtigung | keine Auslieferung der Ablage, Dateien für Worker nur über signierte Adressen mit Ablauf, Fotos nur über Routen mit Rechteprüfung | `app/tests/test_warteschlange.py::test_falsches_token_und_signierte_adressen`, `app/tests/test_rechtematrix.py::test_rechtematrix` |
| Schädliche Dateien | Prüfung des Dateiinhalts statt der Endung, Grenzen für Pixel und Größe, ZIP ohne Pfadausbruch, Fotos werden ohne fremde Metadaten neu geschrieben, SVG für das Logo bereinigt | `app/tests/test_bildaufnahme.py::test_dekompressionsbombe_und_falscher_typ`, `::test_zip_mit_pfadausbruch_und_gueltiges_zip`, `::test_uebergrosse_datei`, `::test_exif_mit_ort_und_datensparsamkeit`, `app/tests/test_verwaltung.py::test_svg_entfernt_skripte_ereignisse_und_fremde_verweise` |
| Eingeschleuster Code im Browser | Content Security Policy ohne `unsafe-inline`, `frame-ancestors 'none'`, `X-Content-Type-Options`, `Referrer-Policy`, HSTS | `app/tests/test_sicherheitskopf.py::test_richtlinie_ohne_unsafe_inline` |
| SSRF | externe Dienste nur mit festen Hosts, Webhooks nur per HTTPS an Hosts aus `WEBHOOK_HOSTS` und ohne Zugangsdaten in der Adresse, HTTP nur an den eigenen Rechner, Sprachmodell-Endpunkt nach Lage eingestuft | `app/tests/test_schnittstelle.py::test_ziele_nur_auf_freigegebenen_hosts`, `::test_webhook_hosts_werden_geprueft`, `app/tests/test_config.py::test_einstufung_der_endpunkte` |
| Diebstahl des Worker-Tokens | nur der Hash in der Datenbank, Vergleich in konstanter Zeit, eigene Anfragegrenze für Worker, Token nie in Protokollen | `app/tests/test_paket.py::test_worker_token_mit_hash`, `app/tests/test_warteschlange.py::test_falsches_token_und_signierte_adressen`, `app/tests/test_anfragegrenze.py::test_worker_haben_einen_eigenen_topf`, Köderprüfung in `web/e2e/hauptweg.spec.ts` |
| Diebstahl von Cloud-Zugangsdaten | Schlüsseldatei außerhalb des Repositorys, nur RSA-Schlüssel, Zugangsdaten nie in Fehlermeldungen oder Protokollen | `app/tests/test_gpu_anbieter.py::test_gce_metadatendienst_und_fehler`, `::test_gce_nur_rsa_schluessel`, `::test_scaleway_unbekannter_server` |
| Kostenmissbrauch über die GPU | Start nur bei Bedarf oder durch die Administration, Monatsbudget mit Sperre, Leerlaufgrenze, Höchstdauer je Sitzung | `app/tests/test_gpu_steuerung.py::test_budgetsperre_und_cpu_laeuft_weiter`, `::test_budget_waehrend_der_sitzung_erreicht`, `app/tests/test_verwaltung.py::test_gpu_kosten_und_budget_aus_der_verwaltung` |
| Eingeschleuste Anweisungen in Belegen | Belege als Daten im festen Schema, Belege mit Anweisungen werden als verdächtig markiert, auch Abschnitte aus Berichten, Antwort nach JSON-Schema, jeder Satz braucht passende Belege, Sätze auf verdächtigen Belegen werden entfernt | `app/tests/test_beschreibung.py::test_injektion_wird_abgefangen`, `app/tests/test_berichte.py::test_szenarien_mit_berichten` |
| Schädliche PDF-Dateien in Berichten | Upload nur für die Projektleitung, Größengrenze, Typ an den ersten Bytes, Ablage nur unter der Prüfsumme, Textgewinnung mit pypdf ohne Ausführung von JavaScript, Aktionen oder eingebetteten Dateien in einem Kindprozess ohne Umgebung und mit Grenzen für Speicher, Rechenzeit und Dauer, Herunterladen nur als Anhang | `app/tests/test_berichte.py::test_textgewinnung_mit_seiten_ohne_ausfuehrung`, `::test_ungueltige_dateien`, `::test_verschluesselte_und_zu_langsame_dateien`, `::test_vom_upload_bis_zum_beleg_mit_seite` |
| Abfluss über externe Abfragen | Koordinaten nur als Mitte einer Rasterzelle, keine Fotos, Schalter je Dienst, Offline-Betrieb nur mit Zwischenspeicher, Orte in Protokolltexten verallgemeinert | `app/tests/test_vorwissen.py::test_zellmitte_verallgemeinert_die_koordinate`, `app/tests/test_dienste.py::test_offline_abgeschaltet_und_ausfall`, `app/tests/test_protokolle.py::test_koordinaten_in_texten_werden_verallgemeinert`, Netz- und Köderprüfung in `web/e2e/hauptweg.spec.ts` |
| Einblick in den Betrieb über die Kennzahlen | `/metrics` nur für API-Schlüssel und Sitzungen der Administration, keine Namen, Orte oder Geheimnisse in den Kennzahlen, Benachrichtigungen ohne Passwort und Signaturgeheimnis im Protokoll | `app/tests/test_ueberwachung.py::test_kennzahlen_fuer_prometheus_und_stoerungen`, `::test_fehler_beim_versand_haelt_den_takt_nicht_an` |
| Geheimnisse in Protokollen und Antworten | Schlüssel nur im Kopf der Anfrage, Fehlermeldungen ohne Eingabewerte, Köderwerte im Hauptweg | `app/tests/test_sprachmodell.py::test_schluessel_nur_im_kopf_und_nie_im_protokoll`, Köderprüfung in `web/e2e/hauptweg.spec.ts` |
| Lieferkette der Modelle | Sperrdatei mit fester Revision und SHA-256 je Datei, Laden mit Prüfung, Worker startet nicht bei Abweichung, nur `safetensors` und GGUF, kein `torch.load` und kein `pickle` | `analyse/tests/test_modelle.py::test_manipulierte_quelle_wird_verworfen`, `::test_worker_verweigert_start_bei_abweichender_pruefsumme`, `::test_echte_sperre_ist_vollstaendig`, `::test_nur_sichere_gewichtsformate` |
| Verwundbare Abhängigkeiten | feste Versionen in `uv.lock` und `pnpm-lock.yaml`, `make audit` mit pip-audit und pnpm audit, Lizenzprüfung bei jedem `make check` | `make audit`, Ergebnis in `docs/sicherheit-audit.md`, `app/tests/test_lieferung.py::test_lizenzen_zulaessig_und_liste_aktuell` |
| Abbilder mit zu vielen Rechten | Container ohne Root-Rechte mit schreibgeschütztem Dateisystem | `app/tests/test_lieferung.py::test_abbilder_ohne_root` |
| Öffentliche Leseansicht verrät mehr als gewollt | Zugang mit 192 Bit nur als Hash, Widerruf mit sofortiger Wirkung, keine Zwischenspeicherung, keine Dateinamen, EXIF-Angaben und Konten, Orte bei sensiblen Taxa nur als Rasterzelle, interne Fotos ohne Bild | `app/tests/test_freigabe.py::test_liste_freigabe_und_export` |
| Personen und Kennzeichen in freigegebenen Fotos | Erkennung mit offenem Vokabular vor der Auslieferung, vergröberte und verwischte Stellen, neu geschriebenes WebP ohne Metadaten, Original nur angemeldet | `app/tests/test_freigabe.py::test_personen_und_kennzeichen_unkenntlich` |

## Kopfzeilen und Anfragegrenze

Jede Antwort trägt eine Content Security Policy ohne `unsafe-inline` mit `frame-ancestors 'none'`, dazu `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, `Cross-Origin-Opener-Policy` und eine `Permissions-Policy`. Die Referenz der Schnittstelle erlaubt als einzige Seite Stilangaben im Dokument, weil RapiDoc seine Darstellung so setzt.

Eine allgemeine Anfragegrenze gilt je Adresse für alle Pfade unter `/api/`, Worker haben einen eigenen Topf. Wird sie überschritten, antwortet die API mit 429 und `Retry-After`. Der Wert steht in `REQUEST_LIMIT_PER_MINUTE` mit der Voreinstellung 600, null schaltet die Grenze ab. Für Anmeldungen und API-Schlüssel gelten zusätzlich eigene, engere Grenzen.

## Prüfung der Abbilder

Ein Scan der Abbilder auf bekannte Schwachstellen braucht einen Scanner wie Trivy oder Grype. In der Entwicklungsumgebung stand keiner bereit, der Scan wurde nicht ausgeführt. Die SBOM unter `deploy/sbom/` lässt sich jedem Scanner übergeben, der CycloneDX liest.

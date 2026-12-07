# Arbeitsbefehle von Feldblick. Alle Ziele laufen aus dem Wurzelverzeichnis.
SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

UV ?= uv
PNPM ?= pnpm
PY_SRC := app/src protokoll/src analyse/src tools/analyse-simulator/src tools/dienst-attrappen/src \
	tools/llm-simulator/src
PY_ALL := app protokoll analyse tools conftest.py

# Datenbank der Tests. Jede Variable aus der Umgebung geht vor.
TEST_DATABASE_URL ?= postgresql://feldblick:feldblick@localhost:5432/feldblick_test
export TEST_DATABASE_URL

.PHONY: help dev build openapi verweise grundkarte bilder lint typecheck test e2e sim modelle kandidaten geodaten schemata pruefsaetze validierung e2e-container abdeckung abdeckung-pruefen testbericht lizenzen audit aktuell demo demo-paket demo-ende demo-loeschen check testdb

help: ## Übersicht der Ziele
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

dev: ## Entwicklungsbetrieb mit Simulatoren und Dienst-Attrappen gegen die Datenbank aus make testdb
	$(UV) run python -m feldblick.entwicklung

build: openapi ## Oberfläche bauen und OpenAPI-Beschreibung nach docs/openapi.json schreiben
	$(PNPM) build

verweise: ## Interne Verweise aller Markdown-Dateien prüfen
	$(UV) run python tools/dokumente/verweise.py

openapi: ## OpenAPI-Beschreibung der Schnittstelle nach docs/openapi.json schreiben
	$(UV) run python tools/dokumente/openapi.py

grundkarte: ## Auszug der Grundkarte basemap.de für Entwicklung und Bildschirmfotos laden
	$(UV) run python tools/grundkarte/auszug.py

bilder: ## Bildschirmfotos der Kernzustände nach docs/bilder, mit Auszug der Grundkarte
	@test -f web/public/karten/grundkarte.pmtiles || $(MAKE) grundkarte
	$(PNPM) build
	cd web && $(PNPM) docs:screenshots

lint: ## Stilprüfung für Python, Shell und TypeScript, Lizenzen, Verweise der Dokumente, Ausgabe von Geheimnissen
	$(UV) run ruff check $(PY_ALL)
	$(UV) run ruff format --check $(PY_ALL)
	shellcheck -x deploy/*.sh deploy/gpu/*.sh deploy/gcp/*.sh deploy/messpaket/*.sh
	$(PNPM) lint
	$(UV) run python tools/lizenzen/lizenzen.py --pruefen
	$(UV) run python tools/dokumente/verweise.py
	$(UV) run python tools/sicherheit/ausgaben.py

typecheck: ## Typprüfung (mypy strict, tsc strict)
	$(UV) run mypy $(PY_SRC)
	$(PNPM) typecheck

test: ## Einheiten- und Integrationstests
	$(UV) run pytest
	$(PNPM) test

e2e: ## End-to-End-Tests mit Playwright gegen den Entwicklungsbetrieb (Simulatoren und Attrappen)
	$(PNPM) build
	$(PNPM) e2e --trace off

# Die Projektnamen stehen fest, damit COMPOSE_PROJECT_NAME aus Umgebung oder .env nie eine
# Instanz trifft.
TEST_COMPOSE = docker compose -p feldblick-test -f compose.test.yml

e2e-container: ## End-to-End-Tests wie e2e, aber ganz in Containern nach compose.test.yml
	status=0; $(TEST_COMPOSE) run --rm --build e2e || status=$$?; \
		$(TEST_COMPOSE) down --volumes; exit $$status

sim: ## Analyse-Simulator als Worker starten
	$(UV) run python -m analyse_simulator

modelle: ## Modellgewichte nach deploy/modelle.lock laden und prüfen
	deploy/modelle-laden.sh

KANDIDATEN_GROESSE ?= 4000

kandidaten: ## Kandidatenliste Gefäßpflanzen Deutschland aus GBIF bauen und alle Listen in die Datenbank laden
	$(UV) run feldblick kandidaten bauen --groesse $(KANDIDATEN_GROESSE) --ziel daten/kandidaten
	$(UV) run feldblick kandidaten laden daten/kandidaten/*/

geodaten: ## Schutzgebiete des BfN aus dem WFS importieren, Manifest in daten/geodaten
	$(UV) run feldblick geodaten schutzgebiete --manifest daten/geodaten/schutzgebiete/manifest.json

schemata: ## JSON-Schema der Regeldateien und ER-Diagramm neu erzeugen
	$(UV) run python tools/dokumente/schemata.py
	$(UV) run python tools/dokumente/er_diagramm.py

pruefsaetze: ## Prüfsätze im Hintergrund bauen (setzt nach Abbrüchen fort)
	mkdir -p $(HOME)/feldblick-daten/pruefsaetze
	nohup $(UV) run feldblick pruefsaetze bauen --alle > $(HOME)/feldblick-daten/pruefsaetze/bau.log 2>&1 &
	@echo "Bau läuft im Hintergrund, Protokoll in ~/feldblick-daten/pruefsaetze/bau.log"

validierung: ## Validierungslauf gegen den Simulator mit Mindestwerten (auch Teil von make check)
	$(UV) run pytest app/tests/test_validierung.py app/tests/test_kennzahlen.py

KERN = feldblick.jobs.queue feldblick.gpu feldblick.analysis.uncertainty feldblick.analysis.prior \
	feldblick.analysis.density feldblick.export feldblick.summary.check feldblick.server.deps \
	feldblick.auth feldblick.apikeys

abdeckung: ## Python-Tests mit Zeilenabdeckung der Kernmodule nach abdeckung.json
	$(UV) run pytest -p no:cacheprovider $(addprefix --cov=,$(KERN)) --cov-report=term \
		--cov-report=json:abdeckung.json

abdeckung-pruefen: abdeckung ## Tests mit Abdeckung, scheitert unter 85 Prozent je Kernmodul
	$(UV) run python tools/dokumente/tests.py --abdeckung abdeckung.json --nur-pruefen

testbericht: abdeckung ## docs/tests.md mit Zahl der Tests je Ebene und Abdeckung erzeugen
	$(UV) run python tools/dokumente/tests.py --abdeckung abdeckung.json

lizenzen: ## THIRD_PARTY_LICENSES.md und die SBOM in deploy/sbom aus den Sperrdateien erneuern
	$(UV) run python tools/lizenzen/lizenzen.py

audit: ## Abhängigkeiten auf bekannte Schwachstellen prüfen, Bericht in docs/sicherheit-audit.md
	$(UV) run python tools/lizenzen/audit.py

aktuell: ## Prüfen, dass SBOM, Lizenzliste, Schemata, ER-Diagramm und Reifegrad zum Stand passen, braucht git
	$(UV) run python tools/lizenzen/lizenzen.py --pruefen
	$(MAKE) schemata
	$(UV) run feldblick reifegrad pruefen
	$(UV) run feldblick reifegrad dokument
	@git rev-parse --git-dir >/dev/null 2>&1 || { echo "make aktuell vergleicht mit git und braucht einen Klon."; exit 2; }
	git diff --exit-code -- config docs/architektur.md docs/validierung/reifegrad.md

# Demo: compose.yml mit der Ergänzung compose.demo.yml, Analyse und Sprachmodell auf der CPU.
# Steht CA_BUNDLE in .env oder in der Umgebung, kommen die Ergänzungen für die eigene
# Zertifizierungsstelle dazu, für Bau, Betrieb und das Laden der Demofotos.
CA_BUNDLE ?= $(shell sed -n 's/^CA_BUNDLE=//p' .env 2>/dev/null | tail -n 1)
DEMO_CA = $(if $(strip $(CA_BUNDLE)),-f deploy/ca-bundle.yml -f deploy/ca-bundle-demo.yml)
DEMO = docker compose -p feldblick-demo -f compose.yml -f compose.demo.yml $(DEMO_CA) --profile analyse --profile sprachmodell
FELDBLICK_COMMIT ?= $(shell git rev-parse --short HEAD 2>/dev/null || echo unbekannt)
export FELDBLICK_COMMIT

demo: ## Demo mit einem Befehl starten, danach die Zugänge der Demokonten anzeigen
	$(DEMO) up -d --build
	@echo "Die Demo richtet sich ein. Fortschritt mit $(DEMO) logs -f demo modelle"
	$(DEMO) wait demo
	@echo "Feldblick läuft unter http://localhost:$${FELDBLICK_PORT:-8000}"
	@echo "Zugänge der Demokonten, sie erscheinen nur hier"
	@$(DEMO) exec -T app cat /geheim/demo-zugaenge

demo-paket: ## Ergebnisse der laufenden Demo als Demo-Paket nach daten/demo/paket schreiben
	$(DEMO) exec -T app feldblick demo paket --ziel /daten/demo-paket
	mkdir -p daten/demo/paket
	$(DEMO) cp app:/daten/demo-paket/. daten/demo/paket/

demo-ende: ## Demo anhalten, die Daten bleiben in den Volumes
	$(DEMO) down

demo-loeschen: ## Demo anhalten und alle ihre Volumes löschen
	$(DEMO) down --volumes

check: lint typecheck test e2e ## Lint, Typprüfung, alle Tests und End-to-End-Tests

testdb: ## PostgreSQL 16 mit PostGIS und pgvector für die Tests in Docker starten
	docker build -t feldblick-db:16 deploy/db
	docker rm -f feldblick-testdb >/dev/null 2>&1 || true
	docker run -d --name feldblick-testdb -e POSTGRES_USER=feldblick \
		-e POSTGRES_PASSWORD=feldblick -e POSTGRES_DB=feldblick_test \
		-p 127.0.0.1:5432:5432 feldblick-db:16

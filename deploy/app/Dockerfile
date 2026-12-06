# Anwendung von Feldblick: Schnittstelle mit gebauter Oberfläche und App-Worker.
#
#   docker build -f deploy/app/Dockerfile -t feldblick-app .
#
# Beim Start prüft `feldblick start` die Konfiguration, führt die Migrationen aus und startet
# den Server. Der App-Worker läuft aus demselben Abbild mit `python -m feldblick.worker`.
# Das Abbild bringt Dokumentation, Konfigurationen der Validierung und den Reifegrad mit,
# weil die Oberfläche sie anzeigt, dazu die Kandidatenliste und das Manifest der Demo.
#
# Hinter einem Proxy mit eigener Zertifizierungsstelle wird deren Zertifikat als
# Build-Geheimnis übergeben: --secret id=ca_bundle,src=/pfad/zur/ca.crt
ARG PYTHON=python:3.12-slim-trixie
ARG NODE=node:22-trixie-slim

FROM ${NODE} AS oberflaeche
WORKDIR /src
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca_bundle; fi && \
    corepack enable && corepack prepare pnpm@10.28.0 --activate
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY web/package.json web/package.json
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca_bundle; fi && \
    pnpm install --frozen-lockfile --filter web
COPY web web
# Vite kopiert web/public mit den Modi des Klons. Leserechte für alle, auch bei `umask 077`.
RUN pnpm --filter web exec vite build && chmod -R a+rX /src/web/dist

FROM ${PYTHON} AS bau
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY app/pyproject.toml app/pyproject.toml
COPY protokoll/pyproject.toml protokoll/pyproject.toml
COPY analyse/pyproject.toml analyse/pyproject.toml
COPY tools/analyse-simulator/pyproject.toml tools/analyse-simulator/pyproject.toml
COPY tools/dienst-attrappen/pyproject.toml tools/dienst-attrappen/pyproject.toml
COPY tools/llm-simulator/pyproject.toml tools/llm-simulator/pyproject.toml
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export SSL_CERT_FILE=/run/secrets/ca_bundle; fi && \
    uv sync --frozen --no-dev --package feldblick --no-install-workspace
COPY protokoll/src protokoll/src
COPY app/src app/src
# Ein Quellstand, der unter `umask 077` ausgecheckt wurde, hat Dateien ohne Leserecht für andere.
# Die Anwendung läuft als Nutzer 10001 und muss den Code lesen können, unabhängig vom Klon.
RUN chmod -R a+rX /app/app /app/protokoll
# uv vermerkt bei jedem Bau einen Zeitstempel in uv_cache.json. Ohne ihn ist .venv bei gleichen
# Abhängigkeiten gleich, und Abbilder verschiedener Versionen teilen diese große Schicht.
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export SSL_CERT_FILE=/run/secrets/ca_bundle; fi && \
    uv sync --frozen --no-dev --package feldblick && \
    find .venv -name uv_cache.json -delete && \
    find .venv -path '*.dist-info/RECORD' -exec sed -i '/uv_cache\.json/d' {} +

# Dateien, die das Abbild unverändert aus dem Quellstand übernimmt, mit Leserecht für alle.
FROM ${PYTHON} AS dateien
WORKDIR /app
COPY config config
COPY docs docs
COPY daten/validierung daten/validierung
COPY daten/geodaten daten/geodaten
COPY daten/demo daten/demo
COPY daten/kandidaten daten/kandidaten
RUN chmod -R a+rX /app

FROM ${PYTHON}
# Ein neues Volume übernimmt Eigentümer und Rechte dieser Ordner. /geheim ist nur für den
# Eigentümer und seine Gruppe lesbar.
RUN useradd --create-home --uid 10001 feldblick \
    && mkdir -p /daten /geheim /demo \
    && chown feldblick:feldblick /daten /geheim /demo \
    && chmod 0750 /geheim
WORKDIR /app
COPY --from=bau /app/.venv .venv
COPY --from=bau /app/protokoll protokoll
COPY --from=oberflaeche /src/web/dist web/dist
COPY --from=dateien /app/config config
COPY --from=dateien /app/docs docs
COPY --from=dateien /app/daten daten
# Der Code ändert sich von Version zu Version am häufigsten und kommt deshalb zuletzt, Version
# und Commit danach. So teilen Abbilder verschiedener Versionen alle Schichten davor.
COPY --from=bau /app/app app
ARG VERSION=0.1.0
ARG COMMIT=unbekannt
LABEL org.opencontainers.image.title="feldblick-app" \
      org.opencontainers.image.description="Feldblick, Auswertung von Fotos aus Biodiversitätserhebungen" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${COMMIT}"
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/daten \
    FELDBLICK_VERSION=${VERSION} \
    FELDBLICK_COMMIT=${COMMIT}
USER feldblick
VOLUME /daten
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=4)"]
ENTRYPOINT ["feldblick"]
CMD ["start", "--host", "0.0.0.0", "--port", "8000"]
